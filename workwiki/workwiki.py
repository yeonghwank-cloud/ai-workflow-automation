#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""작업위키 CLI — 여러 AI 에이전트의 작업 대화를 옵시디언 볼트로 수집·정리한다.

명령
  collect   에이전트 대화 원본을 raw/sessions/ 에 마크다운으로 수집 (LLM 미사용)
  compile   아직 위키에 반영되지 않은 raw 세션을 헤드리스 Claude Code로 분류·위키화
  nightly   collect(Hermes 포함) → compile → lint  (작업 스케줄러가 매일 밤 실행)
  pending   위키 반영 대기 중인 raw 세션 목록
  mark      raw 세션을 '반영 완료'로 표시 (에이전트가 직접 위키에 반영했을 때)
  status    수집·정리 현황
  search    wiki/ (와 --raw 시 raw/) 키워드 검색
  lint      깨진 링크·고아 페이지·frontmatter 누락 점검

원칙: 에이전트 원본 저장소는 읽기만 한다. 쓰기는 이 볼트 안에서만 한다.
"""
from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import json
import os
import re
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import time
import urllib.parse
from pathlib import Path

for _s in (sys.stdout, sys.stderr):
    try:
        _s.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

SYS = Path(__file__).resolve().parent
VAULT = SYS.parent
RAW = VAULT / "raw" / "sessions"
WIKI = VAULT / "wiki"
STATE = SYS / "state"
STATE.mkdir(parents=True, exist_ok=True)
CFG = json.loads((SYS / "config.json").read_text(encoding="utf-8"))
TZ = dt.timezone(dt.timedelta(hours=CFG.get("timezone_offset_hours", 9)))
HOME = Path(os.environ.get("USERPROFILE") or str(Path.home()))
LIM = CFG["limits"]
NOW = dt.datetime.now(TZ)
AGENT_LABEL = {
    "claude": "Claude Code",
    "codex": "Codex",
    "antigravity": "Antigravity",
    "gemini": "Gemini CLI",
    "hermes": "Hermes Agent",
}
CREATE_NO_WINDOW = 0x08000000 if os.name == "nt" else 0


def expand(p: str) -> Path:
    return Path(os.path.expandvars(p))


def log(msg: str) -> None:
    line = f"[{dt.datetime.now(TZ):%Y-%m-%d %H:%M:%S}] {msg}"
    print(line)
    try:
        with open(STATE / "workwiki.log", "a", encoding="utf-8") as f:
            f.write(line + "\n")
    except Exception:
        pass


def load_json(name: str, default):
    p = STATE / name
    if p.exists():
        try:
            return json.loads(p.read_text(encoding="utf-8"))
        except Exception:
            shutil.copy2(p, p.with_suffix(p.suffix + f".corrupt-{int(time.time())}"))
    return default


def save_json(name: str, data) -> None:
    p = STATE / name
    tmp = p.with_suffix(p.suffix + ".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
    os.replace(tmp, p)


# ───────────────────────── 텍스트 처리 ─────────────────────────

SECRET_RES = [
    re.compile(r"sk-(?:ant-|proj-)?[A-Za-z0-9_\-]{20,}"),
    re.compile(r"gh[pousr]_[A-Za-z0-9]{30,}"),
    re.compile(r"github_pat_[A-Za-z0-9_]{30,}"),
    re.compile(r"AIza[0-9A-Za-z_\-]{30,}"),
    re.compile(r"xox[abprs]-[A-Za-z0-9\-]{10,}"),
    re.compile(r"eyJ[A-Za-z0-9_\-]{15,}\.[A-Za-z0-9_\-]{15,}\.[A-Za-z0-9_\-]{10,}"),
    re.compile(r"(?i)bearer\s+[A-Za-z0-9._\-]{20,}"),
    re.compile(r"(?i)((?:password|passwd|비밀번호|api[_-]?key|secret|access[_-]?token)\s*[:=]\s*)\S{6,}"),
]


def scrub(t: str) -> str:
    for i, rx in enumerate(SECRET_RES):
        if i == len(SECRET_RES) - 1:
            t = rx.sub(lambda m: m.group(1) + "[비밀값 가림]", t)
        else:
            t = rx.sub("[비밀값 가림]", t)
    return t


SYSREM_RE = re.compile(r"<system-reminder>.*?</system-reminder>", re.S)


def clip(t: str, n: int) -> str:
    t = t.strip()
    if len(t) <= n:
        return t
    head = int(n * 0.7)
    tail = n - head
    return t[:head].rstrip() + "\n…(중략)…\n" + t[-tail:].lstrip()


HEADING_RE = re.compile(r"^(#{1,6})\s+(.+)$", re.M)
TAG_RE = re.compile(r"(^|\s)#(?=[^\s#\d])")


def neutralize(t: str) -> str:
    """원문이 볼트 구조(제목·태그·위키링크)를 오염시키지 않도록 무력화."""
    t = HEADING_RE.sub(lambda m: f"**{m.group(2).strip()}**", t)
    t = TAG_RE.sub(lambda m: m.group(1) + "\\#", t)
    t = t.replace("[[", "[\\[").replace("![\\[", "!\\[\\[")
    if t.count("```") % 2 == 1:
        t += "\n```"
    return t


def quote(t: str) -> str:
    return "\n".join("> " + ln if ln.strip() else ">" for ln in t.splitlines())


def parse_ts(v) -> dt.datetime | None:
    if v is None or v == "":
        return None
    try:
        if isinstance(v, (int, float)):
            if v > 1e12:
                v = v / 1000
            return dt.datetime.fromtimestamp(v, TZ)
        s = str(v).strip().replace("Z", "+00:00")
        d = dt.datetime.fromisoformat(s)
        if d.tzinfo is None:
            d = d.replace(tzinfo=dt.timezone.utc)
        return d.astimezone(TZ)
    except Exception:
        return None


def safe_name(t: str, n: int = 40) -> str:
    t = re.sub(r"[\\/:*?\"<>|#^\[\]\r\n\t]", " ", t)
    t = re.sub(r"\s+", " ", t).strip().rstrip(".")
    return (t[:n].rstrip() or "제목 없음")


def first_line(t: str, n: int = 60) -> str:
    for ln in t.splitlines():
        ln = ln.strip()
        if ln:
            return ln[:n]
    return ""


def norm_path(p: str) -> str:
    return str(p or "").replace("/", "\\").rstrip("\\").lower()


# ───────────────────────── 세션 모델 ─────────────────────────


class Sess:
    def __init__(self, agent: str, sid: str):
        self.agent = agent
        self.sid = sid
        self.title = ""
        self.started: dt.datetime | None = None
        self.updated: dt.datetime | None = None
        self.cwd = ""
        self.turns: list[dict] = []
        self.files: list[str] = []
        self.source = ""
        self.extra_sections: list[tuple[str, str]] = []
        self.meta: dict = {}

    def touch(self, ts: dt.datetime | None):
        if ts:
            if not self.started or ts < self.started:
                self.started = ts
            if not self.updated or ts > self.updated:
                self.updated = ts

    def add_user(self, text: str, ts=None):
        text = text.strip()
        if not text:
            return
        self.turns.append({"ts": ts, "user": text, "assistant": ""})

    def add_assistant(self, text: str, ts=None):
        text = text.strip()
        if not text:
            return
        if not self.turns:
            self.turns.append({"ts": ts, "user": "", "assistant": ""})
        self.turns[-1]["assistant"] = text  # 한 턴의 마지막 답변만 남긴다

    def add_file(self, p: str):
        p = (p or "").strip()
        if p and p not in self.files:
            self.files.append(p)

    @property
    def user_turns(self):
        return [t for t in self.turns if t["user"]]


# ───────────────────────── 제외·민감 판정 ─────────────────────────


def excluded(s: Sess) -> str | None:
    ex = CFG.get("exclude", {})
    cwd = s.cwd or ""
    if norm_path(cwd) == norm_path(str(VAULT)) or norm_path(cwd).startswith(norm_path(str(VAULT)) + "\\"):
        return "작업위키 볼트 안의 세션"
    for pat in ex.get("cwd_contains", []):
        if pat.lower() in cwd.lower():
            return f"제외 경로({pat})"
    ut = s.user_turns
    if ut:
        for pre in ex.get("first_prompt_prefix", []):
            if ut[0]["user"].startswith(pre):
                return "작업위키 정리 실행 세션"
    overrides = CFG.get("session_overrides", {})
    if s.sid in overrides.get("exclude", []):
        return "설정에서 제외"
    return None


def sensitive_rule(s: Sess) -> dict | None:
    if s.sid in CFG.get("session_overrides", {}).get("include", []):
        return None
    user_blob = "\n".join([s.title] + [t["user"] for t in s.turns]).lower()
    asst_blob = "\n".join(t["assistant"] for t in s.turns).lower()
    for rule in CFG.get("sensitive", []):
        strong = [k.lower() for k in rule.get("strong_keywords", [])]
        weak_l = [k.lower() for k in rule.get("weak_keywords", [])]
        if any(k.lower() in (s.cwd or "").lower() for k in rule.get("cwd_contains", [])):
            # 민감 폴더에서 실행했더라도 관련 키워드가 한 번도 없으면 다른 업무로 본다
            if any(k in user_blob or k in asst_blob for k in strong + weak_l):
                return rule
        if any(k in user_blob for k in strong):
            return rule
        if sum(asst_blob.count(k) for k in strong) >= rule.get("assistant_strong_min_hits", 5):
            return rule
        weak = sum(user_blob.count(k.lower()) for k in rule.get("weak_keywords", []))
        if weak >= rule.get("weak_min_hits", 2):
            return rule
    return None


def text_sensitive(text: str) -> dict | None:
    low = (text or "").lower()
    for rule in CFG.get("sensitive", []):
        if any(k.lower() in low for k in rule.get("strong_keywords", []) + rule.get("job_name_keywords", [])):
            return rule
        if sum(low.count(k.lower()) for k in rule.get("weak_keywords", [])) >= 1:
            return rule
    return None


# ───────────────────────── 렌더링 ─────────────────────────


def fmt(d: dt.datetime | None, f="%Y-%m-%d %H:%M") -> str:
    return d.strftime(f) if d else ""


def yaml_str(v) -> str:
    return json.dumps(v, ensure_ascii=False)


def render(s: Sess, rule: dict | None) -> tuple[str, str]:
    """(마크다운, 표시 제목) 반환."""
    title = s.title.strip()
    if not title and s.user_turns:
        u = s.user_turns[0]["user"]
        stripped = re.sub(r'@"[^"]*"|@\S+', " ", u)
        title = first_line(stripped) or first_line(u)
    title = title or "제목 없음"
    title = scrub(re.sub(r"\s+", " ", title))[:120]
    turns = s.turns
    fm = {
        "type": "session",
        "agent": s.agent,
        "session_id": s.sid,
        "title": title,
        "started": fmt(s.started, "%Y-%m-%dT%H:%M"),
        "updated": fmt(s.updated, "%Y-%m-%dT%H:%M"),
        "turns": len(s.user_turns),
        "cwd": s.cwd,
        "sensitive": "",
    }
    if rule:
        fm.update({"title": f"{rule['name']} 관련 작업", "cwd": "", "sensitive": rule["name"]})
        lines = ["---"] + [f"{k}: {yaml_str(v)}" for k, v in fm.items()] + ["---", ""]
        lines += [
            f"# {rule['name']} 관련 작업 ({AGENT_LABEL.get(s.agent, s.agent)})",
            "",
            f"- 시작 {fmt(s.started)} · 마지막 {fmt(s.updated)} · 요청 {len(s.user_turns)}개",
            f"- 민감 영역 **{rule['name']}** 으로 판정되어 원문을 수집하지 않았습니다.",
            f"- 상세 기록: [{rule['name']} 볼트 열기]({rule.get('link', '')})",
            "",
        ]
        return "\n".join(lines), fm["title"]

    lines = ["---"] + [f"{k}: {yaml_str(v)}" for k, v in fm.items()] + ["---", ""]
    lines += [f"# {neutralize(title)}", ""]
    lines.append(
        f"- {AGENT_LABEL.get(s.agent, s.agent)} · 시작 {fmt(s.started)} · 마지막 {fmt(s.updated)} · 요청 {len(s.user_turns)}개"
    )
    if s.cwd:
        lines.append(f"- 작업 폴더: `{s.cwd}`")
    if s.source:
        lines.append(f"- 원본: `{s.source}`")
    lines += ["", "## 대화", ""]

    mt, ht = LIM["max_turns"], LIM["head_turns"]
    idx = list(range(len(turns)))
    omitted = 0
    if len(turns) > mt:
        keep = idx[:ht] + idx[-(mt - ht):]
        omitted = len(turns) - mt
    else:
        keep = idx
    for n, i in enumerate(keep):
        if omitted and n == ht:
            lines += [f"*…중간 {omitted}개 턴 생략…*", ""]
        t = turns[i]
        lines.append(f"### 턴 {i + 1}" + (f" — {fmt(t['ts'], '%m-%d %H:%M')}" if t.get("ts") else ""))
        if t["user"]:
            lines += ["**사용자**", quote(neutralize(scrub(clip(t["user"], LIM["user_chars"])))), ""]
        if t["assistant"]:
            lines += ["**결과**", neutralize(scrub(clip(t["assistant"], LIM["assistant_chars"]))), ""]
    if s.files:
        lines += ["## 다룬 파일", ""]
        for p in s.files[: LIM["max_files_listed"]]:
            lines.append(f"- `{scrub(p)}`")
        if len(s.files) > LIM["max_files_listed"]:
            lines.append(f"- …외 {len(s.files) - LIM['max_files_listed']}개")
        lines.append("")
    for head, body in s.extra_sections:
        lines += [f"## {head}", "", neutralize(scrub(body)), ""]
    return "\n".join(lines), title


# ───────────────────────── 파서: Claude Code ─────────────────────────

CMD_NAME_RE = re.compile(r"<command-name>(.*?)</command-name>", re.S)
CMD_ARGS_RE = re.compile(r"<command-args>(.*?)</command-args>", re.S)
SKIP_PREFIX = (
    "<local-command-stdout>",
    "<local-command-stderr>",
    "<local-command-caveat>",
    "Caveat:",
    "[Request interrupted",
    "<task-notification>",
    "<bash-stdout>",
    "<bash-stderr>",
)


def claude_user_text(c) -> str:
    if isinstance(c, list):
        parts = []
        for b in c:
            if not isinstance(b, dict):
                continue
            if b.get("type") == "tool_result":
                return ""
            if b.get("type") == "text":
                parts.append(b.get("text", ""))
            elif b.get("type") == "image":
                parts.append("[이미지 첨부]")
        c = "\n".join(parts)
    if not isinstance(c, str):
        return ""
    t = SYSREM_RE.sub("", c).strip()
    if t.startswith("<command-name>") or "<command-name>" in t[:200]:
        name = CMD_NAME_RE.search(t)
        args = CMD_ARGS_RE.search(t)
        return f"{name.group(1).strip() if name else ''} {args.group(1).strip() if args else ''}".strip()
    if t.startswith("<command-message>"):
        return ""
    if t.startswith(SKIP_PREFIX):
        return ""
    if t.startswith("<bash-input>"):
        return "! " + re.sub(r"</?bash-input>", "", t)
    return t


def parse_claude(path: Path) -> Sess:
    s = Sess("claude", path.stem)
    s.source = str(path)
    custom = ""
    for line in open(path, encoding="utf-8", errors="replace"):
        try:
            d = json.loads(line)
        except Exception:
            continue
        t = d.get("type")
        if t == "ai-title":
            s.title = d.get("aiTitle") or s.title
            continue
        if t == "custom-title":
            custom = d.get("customTitle") or custom
            continue
        if t == "summary" and not s.title:
            s.title = d.get("summary", "")
            continue
        if t not in ("user", "assistant") or d.get("isSidechain"):
            continue
        ts = parse_ts(d.get("timestamp"))
        s.touch(ts)
        if not s.cwd and d.get("cwd"):
            s.cwd = d["cwd"]
        c = (d.get("message") or {}).get("content")
        if t == "user":
            if d.get("isMeta"):
                continue
            s.add_user(claude_user_text(c), ts)
        elif isinstance(c, list):
            for b in c:
                if not isinstance(b, dict):
                    continue
                if b.get("type") == "text":
                    s.add_assistant(b.get("text", ""), ts)
                elif b.get("type") == "tool_use" and b.get("name") in ("Write", "Edit", "MultiEdit", "NotebookEdit"):
                    inp = b.get("input") or {}
                    s.add_file(inp.get("file_path") or inp.get("notebook_path") or "")
    if custom:
        s.title = custom
    return s


def iter_claude(cache: dict, cutoff: float, force: bool):
    root = HOME / ".claude" / "projects"
    for p in sorted(root.glob("*/*.jsonl")):
        try:
            stt = p.stat()
        except OSError:
            continue
        if stt.st_mtime < cutoff:
            continue
        key = f"claude|{p}"
        sig = [stt.st_mtime, stt.st_size]
        if not force and cache.get(key) == sig:
            continue
        yield parse_claude(p), key, sig


# ───────────────────────── 파서: Codex ─────────────────────────

PATCH_FILE_RE = re.compile(r"\*\*\* (?:Add|Update|Delete) File: (.+)")


def codex_thread_names() -> dict:
    names = {}
    p = HOME / ".codex" / "session_index.jsonl"
    if p.exists():
        for line in open(p, encoding="utf-8", errors="replace"):
            try:
                d = json.loads(line)
                if d.get("thread_name"):
                    names[d["id"]] = d["thread_name"]
            except Exception:
                pass
    return names


def codex_text(content) -> str:
    if isinstance(content, str):
        return content
    out = []
    for c in content or []:
        if isinstance(c, dict) and isinstance(c.get("text"), str):
            out.append(c["text"])
    return "\n".join(out)


def parse_codex(path: Path, names: dict) -> Sess | None:
    s = Sess("codex", "")
    s.source = str(path)
    ev, rs = [], []
    for line in open(path, encoding="utf-8", errors="replace"):
        try:
            d = json.loads(line)
        except Exception:
            continue
        typ = d.get("type")
        p = d.get("payload") or {}
        ts = parse_ts(d.get("timestamp"))
        if typ == "session_meta":
            if s.sid:
                continue
            s.sid = p.get("id") or p.get("session_id") or ""
            s.cwd = p.get("cwd") or ""
            s.touch(parse_ts(p.get("timestamp")))
            src = p.get("source")
            if isinstance(src, dict) and ("subagent" in src or "sub_agent" in src):
                s.meta["subagent"] = True
            continue
        if typ == "event_msg":
            pt = p.get("type")
            if pt == "user_message":
                ev.append((ts, "user", p.get("message") or ""))
            elif pt == "agent_message":
                ev.append((ts, "assistant", p.get("message") or ""))
        elif typ == "response_item":
            pt = p.get("type")
            if pt == "message" and p.get("role") in ("user", "assistant"):
                txt = codex_text(p.get("content"))
                if p["role"] == "user":
                    st = txt.lstrip()
                    if st.startswith("<") or st.startswith("# AGENTS.md"):
                        continue
                rs.append((ts, p["role"], txt))
            elif pt in ("custom_tool_call", "function_call"):
                blob = p.get("input") or p.get("arguments") or ""
                if not isinstance(blob, str):
                    blob = json.dumps(blob, ensure_ascii=False)
                if "*** " in blob:
                    for m in PATCH_FILE_RE.finditer(blob.replace("\\n", "\n")):
                        s.add_file(m.group(1).strip().strip('"'))
        if ts and typ in ("event_msg", "response_item"):
            s.touch(ts)
    if not s.sid:
        m = re.search(r"([0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12})", path.name)
        s.sid = m.group(1) if m else path.stem
    stream = ev if any(r == "user" for _, r, _ in ev) else rs
    for ts, role, txt in stream:
        if role == "user":
            s.add_user(SYSREM_RE.sub("", txt), ts)
        else:
            s.add_assistant(txt, ts)
    s.title = names.get(s.sid, "")
    return s


def iter_codex(cache: dict, cutoff: float, force: bool):
    names = codex_thread_names()
    roots = [HOME / ".codex" / "sessions", HOME / ".codex" / "archived_sessions"]
    for root in roots:
        if not root.exists():
            continue
        for p in sorted(root.rglob("*.jsonl")):
            try:
                stt = p.stat()
            except OSError:
                continue
            if stt.st_mtime < cutoff:
                continue
            key = f"codex|{p}"
            sig = [stt.st_mtime, stt.st_size]
            if not force and cache.get(key) == sig:
                continue
            s = parse_codex(p, names)
            if s and not s.meta.get("subagent"):
                yield s, key, sig


# ───────────────────────── 파서: Antigravity ─────────────────────────


def copy_sqlite(db: Path, tmpdir: Path) -> Path:
    dst = tmpdir / db.name
    shutil.copy2(db, dst)
    for suf in ("-wal", "-shm"):
        side = Path(str(db) + suf)
        if side.exists():
            try:
                shutil.copy2(side, Path(str(dst) + suf))
            except OSError:
                pass
    return dst


def split_steps(body: str, offsets_blob) -> list[tuple[int, str]]:
    if not body:
        return []
    try:
        raw = offsets_blob.decode() if isinstance(offsets_blob, (bytes, bytearray)) else str(offsets_blob or "")
        offs = json.loads(raw) if raw else []
    except Exception:
        offs = []
    if not offs:
        return [(0, body)]
    b = body.encode("utf-8")
    out = []
    for i, (step, off) in enumerate(offs):
        end = offs[i + 1][1] if i + 1 < len(offs) else len(b)
        out.append((int(step), b[off:end].decode("utf-8", errors="ignore")))
    return out


def iter_antigravity(cache: dict, cutoff: float, force: bool):
    base = HOME / ".gemini" / "antigravity"
    db = base / "conversation_summaries.db"
    if not db.exists():
        return
    stt = db.stat()
    wal = Path(str(db) + "-wal")
    sig = [stt.st_mtime, stt.st_size, wal.stat().st_mtime if wal.exists() else 0]
    key = f"antigravity|{db}"
    if not force and cache.get(key) == sig:
        return
    with tempfile.TemporaryDirectory(prefix="workwiki-agy-") as td:
        con = sqlite3.connect(copy_sqlite(db, Path(td)))
        con.row_factory = sqlite3.Row
        summ = {r["conversation_id"]: dict(r) for r in con.execute("select * from conversation_summaries")}
        chunks: dict[str, list] = {}
        for r in con.execute(
            "select conversation_id, chunk_index, user_step_byte_offsets, agent_step_byte_offsets, user_body, agent_body from conversations_fts"
        ):
            chunks.setdefault(r["conversation_id"], []).append(dict(r))
        con.close()
    out_sessions = []
    for cid, rows in chunks.items():
        sm = summ.get(cid, {})
        upd = parse_ts(sm.get("last_modified_time"))
        if upd and upd.timestamp() < cutoff:
            continue
        s = Sess("antigravity", cid)
        s.source = f"{db} (conversation {cid})"
        s.title = sm.get("title") or ""
        try:
            ws = json.loads(sm.get("workspace_uris") or "[]")
            if ws:
                s.cwd = urllib.parse.unquote(urllib.parse.urlparse(ws[0]).path).lstrip("/").replace("/", "\\")
        except Exception:
            pass
        started = None
        for cand in (base / "conversations" / f"{cid}.db", base / "conversations" / f"{cid}.pb", base / "brain" / cid):
            if cand.exists():
                st2 = cand.stat()
                bt = getattr(st2, "st_birthtime", None) or st2.st_ctime
                started = dt.datetime.fromtimestamp(bt, TZ)
                break
        s.touch(started)
        s.touch(upd)
        events = []
        for r in sorted(rows, key=lambda x: int(x["chunk_index"] or 0)):
            events += [(st_, "user", tx) for st_, tx in split_steps(r["user_body"], r["user_step_byte_offsets"])]
            events += [(st_, "assistant", tx) for st_, tx in split_steps(r["agent_body"], r["agent_step_byte_offsets"])]
        events.sort(key=lambda e: (e[0], 0 if e[1] == "user" else 1))
        cur_asst: list[str] = []
        for _, role, tx in events:
            if role == "user":
                if cur_asst:
                    # 한 턴에 진행 메시지가 여러 개 쌓이므로 마지막 2개(최종 답변)만 남긴다
                    s.add_assistant("\n".join(cur_asst[-2:]))
                    cur_asst = []
                s.add_user(tx)
            elif tx.strip():
                cur_asst.append(tx.strip())
        if cur_asst:
            s.add_assistant("\n".join(cur_asst[-2:]))
        brain = base / "brain" / cid
        for fn, head, n in (("walkthrough.md", "산출물 — walkthrough", 2500), ("task.md", "산출물 — task", 1200)):
            fp = brain / fn
            if fp.exists():
                try:
                    s.extra_sections.append((head, clip(fp.read_text(encoding="utf-8", errors="replace"), n)))
                except OSError:
                    pass
                if fn == "walkthrough.md":
                    break
        out_sessions.append(s)
    # DB 시그니처는 모든 세션을 넘긴 뒤 마지막에 한 번만 캐시에 기록한다
    for i, s in enumerate(out_sessions):
        last = i == len(out_sessions) - 1
        yield s, (key if last else None), (sig if last else None)
    if not out_sessions:
        yield None, key, sig


# ───────────────────────── 파서: Gemini CLI ─────────────────────────


def parse_gemini(path: Path, project_root: str) -> Sess | None:
    s = Sess("gemini", path.stem)
    s.source = str(path)
    s.cwd = project_root
    try:
        if path.suffix == ".json":
            d = json.loads(path.read_text(encoding="utf-8", errors="replace"))
            s.sid = d.get("sessionId", s.sid)
            s.touch(parse_ts(d.get("startTime")))
            s.touch(parse_ts(d.get("lastUpdated")))
            records = d.get("messages", [])
        else:
            records = []
            for i, line in enumerate(open(path, encoding="utf-8", errors="replace")):
                try:
                    d = json.loads(line)
                except Exception:
                    continue
                if i == 0 and "sessionId" in d and "type" not in d:
                    s.sid = d.get("sessionId", s.sid)
                    s.touch(parse_ts(d.get("startTime")))
                    s.touch(parse_ts(d.get("lastUpdated")))
                    continue
                records.append(d)
    except OSError:
        return None
    for d in records:
        if not isinstance(d, dict):
            continue
        typ = d.get("type")
        c = d.get("content")
        txt = c if isinstance(c, str) else "\n".join(x.get("text", "") for x in (c or []) if isinstance(x, dict))
        ts = parse_ts(d.get("timestamp"))
        s.touch(ts)
        if typ == "user":
            if txt.lstrip().startswith("<session_context>"):
                continue
            s.add_user(txt, ts)
        elif typ in ("gemini", "model", "assistant"):
            s.add_assistant(txt, ts)
    return s


def iter_gemini(cache: dict, cutoff: float, force: bool):
    root = HOME / ".gemini" / "tmp"
    if not root.exists():
        return
    pats = CFG.get("exclude", {}).get("gemini_project_contains", [])
    for proj in root.iterdir():
        if not proj.is_dir():
            continue
        pr = ""
        prf = proj / ".project_root"
        if prf.exists():
            try:
                pr = prf.read_text(encoding="utf-8", errors="replace").strip()
            except OSError:
                pass
        if any(x in proj.name or x in pr for x in pats):
            continue
        for p in list((proj / "chats").glob("*.jsonl")) + list((proj / "chats").glob("*.json")):
            stt = p.stat()
            if stt.st_mtime < cutoff:
                continue
            key = f"gemini|{p}"
            sig = [stt.st_mtime, stt.st_size]
            if not force and cache.get(key) == sig:
                continue
            s = parse_gemini(p, pr)
            if s:
                yield s, key, sig


# ───────────────────────── 파서: Hermes Agent ─────────────────────────


def iter_hermes(cache: dict, cutoff: float, force: bool):
    dirs = [expand(x) for x in CFG["agents"]["hermes"].get("data_dirs", [])]
    seen = set()
    for d in dirs:
        db = d / "state.db"
        if not db.exists():
            continue
        stt = db.stat()
        wal = Path(str(db) + "-wal")
        sig = [stt.st_mtime, stt.st_size, wal.stat().st_mtime if wal.exists() else 0]
        key = f"hermes|{db}"
        if not force and cache.get(key) == sig:
            continue
        sessions = []
        with tempfile.TemporaryDirectory(prefix="workwiki-hermes-") as td:
            con = sqlite3.connect(copy_sqlite(db, Path(td)))
            con.row_factory = sqlite3.Row
            rows = con.execute(
                "select id, source, started_at, ended_at, title from sessions where started_at >= ? order by started_at",
                (cutoff,),
            ).fetchall()
            cron_by_day: dict[str, Sess] = {}
            for r in rows:
                if r["id"] in seen:
                    continue
                seen.add(r["id"])
                msgs = con.execute(
                    "select role, content, timestamp from messages where session_id=? and role in ('user','assistant') order by timestamp, id",
                    (r["id"],),
                ).fetchall()
                started = parse_ts(r["started_at"])
                if r["source"] == "cron":
                    day = fmt(started, "%Y-%m-%d")
                    s = cron_by_day.get(day)
                    if not s:
                        s = Sess("hermes", f"cron-{day}")
                        s.title = f"Hermes 정기작업 {day}"
                        s.source = f"{db} (cron)"
                        cron_by_day[day] = s
                    s.touch(started)
                    s.touch(parse_ts(r["ended_at"]))
                    job = (r["title"] or "정기작업").split(" · ")[0]
                    last = next((m["content"] for m in reversed(msgs) if m["role"] == "assistant" and m["content"]), "")
                    rule = text_sensitive(job + "\n" + (last or "")[:3000])
                    if rule:
                        s.add_user("[정기작업] 민감 영역 작업 1건 — 원문 미수집", started)
                    else:
                        s.add_user(f"[정기작업] {job}", started)
                        s.add_assistant(last or "", started)
                    continue
                s = Sess("hermes", r["id"])
                s.title = r["title"] or ""
                s.source = f"{db} ({r['source']})"
                s.cwd = f"hermes:{r['source']}"
                s.touch(started)
                s.touch(parse_ts(r["ended_at"]))
                for m in msgs:
                    ts = parse_ts(m["timestamp"])
                    s.touch(ts)
                    if m["role"] == "user":
                        s.add_user(m["content"] or "", ts)
                    else:
                        s.add_assistant(m["content"] or "", ts)
                sessions.append(s)
            sessions += list(cron_by_day.values())
            con.close()
        for i, s in enumerate(sessions):
            yield s, (key if i == len(sessions) - 1 else None), (sig if i == len(sessions) - 1 else None)
        if not sessions:
            yield None, key, sig


ITERS = {
    "claude": iter_claude,
    "codex": iter_codex,
    "antigravity": iter_antigravity,
    "gemini": iter_gemini,
    "hermes": iter_hermes,
}


# ───────────────────────── collect ─────────────────────────


def raw_relpath(s: Sess, title: str) -> str:
    st = s.started or s.updated or NOW
    sid8 = "cron" if s.sid.startswith("cron-") else safe_name(s.sid, 8)
    name = f"{st:%Y-%m-%d %H%M} {safe_name(title)} ({sid8}).md"
    return f"raw/sessions/{s.agent}/{st:%Y-%m}/{name}"


def collect(agents: list[str] | None, nightly: bool, days: int | None, force: bool) -> dict:
    st = load_json("collect.json", {"sources": {}, "sessions": {}, "skipped": {}})
    cutoff = (NOW - dt.timedelta(days=days or CFG.get("backfill_days", 30))).timestamp()
    stats = {}
    for agent, conf in CFG["agents"].items():
        if not conf.get("enabled"):
            continue
        if agents and agent not in agents:
            continue
        if not agents and conf.get("schedule") == "nightly" and not nightly:
            continue
        c = {"new": 0, "updated": 0, "same": 0, "skipped": 0, "sensitive": 0, "errors": 0}
        try:
            for s, key, sig in ITERS[agent](st["sources"], cutoff, force):
                if s is not None and s.updated and s.updated.timestamp() < cutoff:
                    s = None  # 원본 파일만 최근에 건드려졌고 대화는 기간 밖
                if s is not None:
                    try:
                        r = write_session(s, st)
                        c[r] += 1
                    except Exception as e:  # 한 세션 실패가 전체를 막지 않도록
                        c["errors"] += 1
                        log(f"[{agent}] 세션 처리 실패 {getattr(s, 'sid', '?')}: {e!r}")
                if key:
                    st["sources"][key] = sig
        except Exception as e:
            c["errors"] += 1
            log(f"[{agent}] 수집 실패: {e!r}")
        stats[agent] = c
    st["last_collect"] = NOW.isoformat(timespec="seconds")
    save_json("collect.json", st)
    log("collect " + json.dumps(stats, ensure_ascii=False))
    return stats


def write_session(s: Sess, st: dict) -> str:
    k = f"{s.agent}:{s.sid}"
    why = excluded(s)
    if why or not s.user_turns:
        st["skipped"][k] = why or "사용자 요청 없음"
        return "skipped"
    rule = sensitive_rule(s)
    text, title = render(s, rule)
    h = hashlib.sha1(text.encode("utf-8")).hexdigest()
    ent = st["sessions"].get(k)
    if ent and ent.get("hash") == h and (VAULT / ent["path"]).exists():
        return "same"
    rel = ent["path"] if ent else raw_relpath(s, title)
    if ent and rule and not ent.get("sensitive"):
        # 민감 판정이 새로 생기면 이전 원문 파일명도 가린다
        old = VAULT / ent["path"]
        rel = raw_relpath(s, title)
        if old.exists() and old != VAULT / rel:
            old.unlink()
    p = VAULT / rel
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(text, encoding="utf-8")
    st["sessions"][k] = {
        "path": rel,
        "hash": h,
        "agent": s.agent,
        "started": fmt(s.started, "%Y-%m-%dT%H:%M"),
        "updated": fmt(s.updated, "%Y-%m-%dT%H:%M"),
        "sensitive": rule["name"] if rule else "",
    }
    st["skipped"].pop(k, None)
    if rule:
        return "sensitive"
    return "updated" if ent else "new"


# ───────────────────────── compile ─────────────────────────


def pending_list() -> list[dict]:
    st = load_json("collect.json", {"sessions": {}})
    cp = load_json("compile.json", {"compiled": {}})
    out = []
    for k, e in st.get("sessions", {}).items():
        if cp["compiled"].get(e["path"]) != e["hash"] and (VAULT / e["path"]).exists():
            out.append({"key": k, **e, "was_compiled": e["path"] in cp["compiled"]})
    out.sort(key=lambda e: e.get("started") or "")
    return out


def mark(paths: list[str]) -> int:
    st = load_json("collect.json", {"sessions": {}})
    cp = load_json("compile.json", {"compiled": {}})
    by_path = {e["path"]: e for e in st.get("sessions", {}).values()}
    n = 0
    for p in paths:
        rel = p.replace("\\", "/")
        if rel.lower().startswith(str(VAULT).replace("\\", "/").lower()):
            rel = rel[len(str(VAULT)) + 1:]
        e = by_path.get(rel)
        if e:
            cp["compiled"][rel] = e["hash"]
            n += 1
        else:
            print(f"모르는 raw 경로: {p}")
    save_json("compile.json", cp)
    return n


def acquire_lock() -> bool:
    lk = STATE / "compile.lock"
    if lk.exists():
        try:
            age = time.time() - lk.stat().st_mtime
        except OSError:
            age = 0
        if age < 3 * 3600:
            return False
    lk.write_text(f"{os.getpid()} {NOW.isoformat()}", encoding="utf-8")
    return True


def release_lock():
    try:
        (STATE / "compile.lock").unlink()
    except OSError:
        pass


def claude_env(conf: dict) -> dict:
    """헤드리스 Claude가 쓸 로그인(CLAUDE_CONFIG_DIR)을 정한다.

    "orca-selected": Orca가 지금 선택한 Claude 프로필(%APPDATA%\\orca\\claude-profiles\\selected-host)
    경로 문자열: 그 폴더 고정 / 빈 값: 실행 환경 그대로
    """
    env = os.environ.copy()
    mode = conf.get("claude_config_dir", "")
    target = ""
    if mode == "orca-selected":
        try:
            target = expand(r"%APPDATA%\orca\claude-profiles\selected-host").read_text(encoding="utf-8").strip()
        except OSError:
            target = ""
    elif mode:
        target = str(expand(mode))
    if target and Path(target).exists():
        env["CLAUDE_CONFIG_DIR"] = target
    return env


def run_claude(prompt: str, conf: dict) -> tuple[bool, str, dict]:
    exe = str(expand(conf.get("claude_exe", "claude")))
    if not Path(exe).exists():
        exe = shutil.which("claude") or exe
    mcp = SYS / "empty-mcp.json"
    if not mcp.exists():
        mcp.write_text('{"mcpServers": {}}', encoding="utf-8")
    cmd = [
        exe, "-p",
        "--model", conf.get("model", "sonnet"),
        "--permission-mode", "acceptEdits",
        "--allowedTools", "Read,Write,Edit,Glob,Grep",
        "--disallowedTools", "Bash,WebFetch,WebSearch,Task,Agent",
        "--strict-mcp-config", "--mcp-config", str(mcp),
        "--setting-sources", "project",
        "--no-session-persistence",
        "--output-format", "json",
    ]
    try:
        r = subprocess.run(
            cmd, input=prompt, cwd=str(VAULT), capture_output=True, text=True, encoding="utf-8",
            errors="replace", timeout=int(conf.get("timeout_minutes", 30)) * 60, creationflags=CREATE_NO_WINDOW,
            env=claude_env(conf),
        )
    except subprocess.TimeoutExpired:
        return False, "시간 초과", {}
    except OSError as e:
        return False, f"실행 실패: {e}", {}
    out = (r.stdout or "").strip()
    info = {}
    try:
        info = json.loads(out.splitlines()[-1]) if out else {}
    except Exception:
        info = {}
    ok = r.returncode == 0 and not info.get("is_error", False) and info.get("subtype", "success") == "success"
    msg = info.get("result") or (r.stderr or out)[-1500:]
    return ok, str(msg), info


def compile_wiki(batch_size=None, max_batches=None, dry=False, only: list[str] | None = None) -> int:
    conf = CFG["compile"]
    bs = batch_size or conf.get("batch_size", 8)
    mb = max_batches or conf.get("max_batches_per_run", 12)
    pend = pending_list()
    if only:
        want = {o.replace("\\", "/") for o in only}
        pend = [p for p in pend if p["path"] in want or p["key"].split(":", 1)[-1] in want]
    if not pend:
        log("compile: 반영할 세션 없음")
        return 0
    max_chars = conf.get("batch_max_chars", 90000)
    batches, cur, size = [], [], 0
    for e in pend:
        try:
            n = (VAULT / e["path"]).stat().st_size // 2  # 한글 위주라 대략 글자 수
        except OSError:
            n = 0
        if cur and (len(cur) >= bs or size + n > max_chars):
            batches.append(cur)
            cur, size = [], 0
        cur.append(e)
        size += n
    if cur:
        batches.append(cur)
    batches = batches[:mb]
    log(f"compile: 대기 {len(pend)}개 → 이번 실행 {sum(len(b) for b in batches)}개 ({len(batches)}배치)")
    if dry:
        for b in batches:
            for e in b:
                print(("  [갱신] " if e["was_compiled"] else "  ") + e["path"])
        return 0
    if not acquire_lock():
        log("compile: 다른 정리 작업이 실행 중이라 중단")
        return 1
    tpl = (SYS / "prompts" / "compile.md").read_text(encoding="utf-8")
    done = 0
    try:
        for bi, b in enumerate(batches, 1):
            listing = "\n".join(
                f"- {e['path']}" + ("  (이전에 반영한 세션이 이어진 것 — 기존 반영분과 중복 없이 갱신)" if e["was_compiled"] else "")
                + (f"  [민감:{e['sensitive']}]" if e.get("sensitive") else "")
                for e in b
            )
            prompt = (
                tpl.replace("{{TODAY}}", f"{NOW:%Y-%m-%d}")
                .replace("{{BATCH}}", f"{bi}/{len(batches)}")
                .replace("{{FILES}}", listing)
            )
            t0 = time.time()
            ok, msg, info = run_claude(prompt, conf)
            rec = {
                "at": dt.datetime.now(TZ).isoformat(timespec="seconds"),
                "batch": bi,
                "files": [e["path"] for e in b],
                "ok": ok,
                "secs": round(time.time() - t0),
                "cost_usd": info.get("total_cost_usd"),
                "turns": info.get("num_turns"),
                "result": msg[-2000:],
            }
            with open(STATE / "compile-history.jsonl", "a", encoding="utf-8") as f:
                f.write(json.dumps(rec, ensure_ascii=False) + "\n")
            if ok:
                cp = load_json("compile.json", {"compiled": {}})
                for e in b:
                    cp["compiled"][e["path"]] = e["hash"]
                cp["last_compile"] = rec["at"]
                save_json("compile.json", cp)
                done += len(b)
                log(f"compile 배치 {bi}/{len(batches)} 완료 ({len(b)}개, {rec['secs']}초)")
            else:
                log(f"compile 배치 {bi}/{len(batches)} 실패: {msg[:300]}")
                break
    finally:
        release_lock()
    log(f"compile: {done}개 반영, 남은 대기 {len(pending_list())}개")
    return 0 if done else 1


# ───────────────────────── lint / search / status ─────────────────────────

LINK_RE = re.compile(r"(?<!\\)\[\[([^\]\|#\^]+)(?:[#\^][^\]\|]*)?(?:\|[^\]]*)?\]\]")


def lint(write_report=True) -> str:
    names = {}
    for p in VAULT.rglob("*"):
        if p.is_file() and ".obsidian" not in p.parts and "_system" not in p.parts:
            rel = p.relative_to(VAULT).as_posix()
            names.setdefault(p.stem.lower(), rel)
            names.setdefault(p.name.lower(), rel)
            names.setdefault(rel.lower(), rel)
            names.setdefault(rel.rsplit(".", 1)[0].lower(), rel)
    broken, nofm, linked = [], [], set()
    pages = [p for p in WIKI.rglob("*.md")]
    for p in pages + [VAULT / "홈.md"]:
        if not p.exists():
            continue
        txt = p.read_text(encoding="utf-8", errors="replace")
        rel = p.relative_to(VAULT).as_posix()
        if p.parent != VAULT and not txt.startswith("---"):
            nofm.append(rel)
        scan = re.sub(r"```.*?```", "", txt, flags=re.S)  # 코드 안의 [[…]]는 링크가 아니다
        scan = re.sub(r"`[^`\n]*`", "", scan)
        for m in LINK_RE.finditer(scan):
            tgt = m.group(1).strip().lower()
            hit = names.get(tgt) or names.get(tgt + ".md")
            if hit:
                linked.add(hit)
            else:
                broken.append(f"{rel} → [[{m.group(1)}]]")
    orphans = [
        p.relative_to(VAULT).as_posix()
        for p in pages
        if p.relative_to(VAULT).as_posix() not in linked
        and p.name not in ("index.md", "log.md")
        and "일지" not in p.parts
    ]
    rep = [
        f"# 작업위키 점검 ({NOW:%Y-%m-%d %H:%M})",
        "",
        f"- 위키 페이지 {len(pages)}개 · 깨진 링크 {len(broken)}개 · 고아 페이지 {len(orphans)}개 · frontmatter 없음 {len(nofm)}개",
        f"- 반영 대기 raw 세션 {len(pending_list())}개",
        "",
        "## 깨진 링크",
        *(f"- {b}" for b in broken[:200]),
        "",
        "## 고아 페이지 (어디서도 링크되지 않음)",
        *(f"- {o}" for o in orphans[:200]),
        "",
        "## frontmatter 없음",
        *(f"- {n}" for n in nofm[:200]),
        "",
    ]
    out = "\n".join(rep)
    if write_report:
        (STATE / "lint.md").write_text(out, encoding="utf-8")
    return out


def search(terms: list[str], include_raw: bool, limit: int) -> None:
    terms_l = [t.lower() for t in terms]
    roots = [WIKI] + ([VAULT / "raw"] if include_raw else [])
    hits = []
    for root in roots:
        for p in root.rglob("*.md"):
            try:
                txt = p.read_text(encoding="utf-8", errors="replace")
            except OSError:
                continue
            low = txt.lower()
            if not all(t in low for t in terms_l):
                continue
            score = sum(low.count(t) for t in terms_l) + (50 if all(t in p.stem.lower() for t in terms_l) else 0)
            lines = [
                f"    {i + 1}: {ln.strip()[:160]}"
                for i, ln in enumerate(txt.splitlines())
                if any(t in ln.lower() for t in terms_l)
            ][:3]
            hits.append((score, p.relative_to(VAULT).as_posix(), lines))
    hits.sort(key=lambda h: -h[0])
    if not hits:
        print("결과 없음")
    for score, rel, lines in hits[:limit]:
        print(rel)
        print("\n".join(lines))


def status() -> None:
    st = load_json("collect.json", {"sessions": {}, "skipped": {}})
    cp = load_json("compile.json", {"compiled": {}})
    by = {}
    for e in st.get("sessions", {}).values():
        a = by.setdefault(e["agent"], {"수집": 0, "민감(링크만)": 0})
        a["수집"] += 1
        if e.get("sensitive"):
            a["민감(링크만)"] += 1
    pend = pending_list()
    print(f"볼트: {VAULT}")
    print(f"마지막 수집: {st.get('last_collect', '-')} · 마지막 정리: {cp.get('last_compile', '-')}")
    for a, v in sorted(by.items()):
        print(f"  {AGENT_LABEL.get(a, a):<13} 수집 {v['수집']:>4}  민감 {v['민감(링크만)']:>3}")
    print(f"  제외된 세션 {len(st.get('skipped', {}))}개 · 위키 반영 완료 {len(cp['compiled'])}개 · 반영 대기 {len(pend)}개")
    pages = list(WIKI.rglob("*.md"))
    print(f"  위키 페이지 {len(pages)}개")


def write_status_note() -> None:
    """볼트 루트의 `작업위키 상태.md`를 다시 쓴다 (옵시디언에서 실패를 바로 보도록)."""
    st = load_json("collect.json", {"sessions": {}, "skipped": {}})
    cp = load_json("compile.json", {"compiled": {}})
    last = {}
    hist = STATE / "compile-history.jsonl"
    if hist.exists():
        lines = hist.read_text(encoding="utf-8", errors="replace").strip().splitlines()
        if lines:
            try:
                last = json.loads(lines[-1])
            except Exception:
                last = {}
    pend = pending_list()
    by: dict[str, int] = {}
    for e in st.get("sessions", {}).values():
        by[e["agent"]] = by.get(e["agent"], 0) + 1
    ok = last.get("ok")
    if not last:
        verdict = "아직 정리 기록 없음"
    elif ok:
        verdict = f"✅ 정상 — {last.get('at', '')} 배치 {last.get('batch')} 완료"
    else:
        res = str(last.get("result", ""))
        hint = " → Orca에서 Claude 로그인 상태를 확인하세요" if "authenticate" in res.lower() or "login" in res.lower() else ""
        verdict = f"⚠️ 실패 — {last.get('at', '')}: {res[:200]}{hint}"
    lint_txt = (STATE / "lint.md").read_text(encoding="utf-8") if (STATE / "lint.md").exists() else ""
    lint_head = next((ln for ln in lint_txt.splitlines() if ln.startswith("- 위키 페이지")), "- (점검 기록 없음)")
    out = [
        "---", "type: status", f"updated: {dt.datetime.now(TZ):%Y-%m-%dT%H:%M}", "---",
        "# 작업위키 상태", "",
        "> 수집기(`workwiki`)가 자동으로 다시 쓰는 페이지. 직접 고치지 않는다.", "",
        f"- **마지막 정리**: {verdict}",
        f"- **마지막 수집**: {st.get('last_collect', '-')}",
        f"- **반영 대기**: {len(pend)}개 · 반영 완료 {len(cp.get('compiled', {}))}개",
        "- **수집 세션**: " + ", ".join(f"{AGENT_LABEL.get(a, a)} {n}" for a, n in sorted(by.items())),
        f"- **점검**: {lint_head.lstrip('- ')}",
        "",
        "명령: `workwiki status` · `workwiki compile` · `workwiki lint` — 자세한 기록은 `_system/state/`.",
        "",
    ]
    if lint_txt:
        broken = lint_txt.split("## 깨진 링크", 1)[-1].split("##", 1)[0].strip().splitlines()[:20]
        if broken:
            out += ["## 깨진 링크 (최대 20개)", "", *broken, ""]
    (VAULT / "작업위키 상태.md").write_text("\n".join(out), encoding="utf-8")


# ───────────────────────── main ─────────────────────────


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="workwiki", description="작업위키 수집·정리")
    sub = ap.add_subparsers(dest="cmd", required=True)
    c = sub.add_parser("collect", help="대화 원본 수집")
    c.add_argument("--agent", action="append", choices=list(ITERS), help="특정 에이전트만 (여러 번 가능)")
    c.add_argument("--days", type=int, help="최근 N일 (기본 config.backfill_days)")
    c.add_argument("--nightly", action="store_true", help="야간 전용 에이전트(Hermes)도 포함")
    c.add_argument("--force", action="store_true", help="원본이 바뀌지 않았어도 다시 렌더링")
    k = sub.add_parser("compile", help="위키 정리 (헤드리스 Claude)")
    k.add_argument("--batch", type=int)
    k.add_argument("--max-batches", type=int)
    k.add_argument("--only", nargs="+", help="raw 경로 또는 세션 id만")
    k.add_argument("--dry-run", action="store_true")
    sub.add_parser("nightly", help="collect → compile → lint")
    sub.add_parser("pending", help="반영 대기 목록")
    m = sub.add_parser("mark", help="반영 완료 표시")
    m.add_argument("paths", nargs="+")
    sub.add_parser("status")
    s = sub.add_parser("search")
    s.add_argument("terms", nargs="+")
    s.add_argument("--raw", action="store_true", help="raw 원본도 검색")
    s.add_argument("-n", type=int, default=15)
    sub.add_parser("lint")
    a = ap.parse_args(argv)

    if a.cmd == "collect":
        collect(a.agent, a.nightly, a.days, a.force)
    elif a.cmd == "compile":
        rc = compile_wiki(a.batch, a.max_batches, a.dry_run, a.only)
        if not a.dry_run:
            lint()
            write_status_note()
        return rc
    elif a.cmd == "nightly":
        collect(None, True, None, False)
        rc = compile_wiki()
        lint()
        write_status_note()
        return rc
    elif a.cmd == "pending":
        for e in pending_list():
            print(("[갱신] " if e["was_compiled"] else "") + e["path"])
    elif a.cmd == "mark":
        print(f"{mark(a.paths)}개 반영 완료로 표시")
    elif a.cmd == "status":
        status()
    elif a.cmd == "search":
        search(a.terms, a.raw, a.n)
    elif a.cmd == "lint":
        print(lint())
    return 0


if __name__ == "__main__":
    sys.exit(main())
