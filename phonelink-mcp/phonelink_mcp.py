"""Phone Link (휴대폰과 연결) MCP server (stdio, no third-party dependencies).

Reads what Windows Phone Link has already synced from the Android phone into
its local SQLite databases (opened read-only): text/MMS/RCS messages,
contacts, phone notifications and the recent-photo gallery. Actions that need
the phone itself (sending a text, opening a photo in high quality, deleting a
photo) drive the Phone Link window through UI Automation via phonelink_ui.ps1,
without using the mouse or keyboard.
"""

import base64
import csv
import ctypes
import ctypes.wintypes as wt
import datetime
import glob
import json
import os
import re
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import time

SERVER_NAME = "phonelink"
SERVER_VERSION = "1.1.0"
UI_SCRIPT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "phonelink_ui.ps1")
PROTOCOL_VERSIONS = ("2025-11-25", "2025-06-18", "2025-03-26", "2024-11-05")

PACKAGE_DIR = os.path.join(os.environ.get("LOCALAPPDATA", ""), "Packages", "Microsoft.YourPhone_8wekyb3d8bbwe")
DEFAULT_EXPORT_DIR = os.path.join(os.environ.get("USERPROFILE", ""), "Pictures", "휴대폰 사진 정리")
EPOCH_1601 = datetime.datetime(1601, 1, 1, tzinfo=datetime.timezone.utc)
SENT = 2  # Android message box: 1 = received, 2 = sent


class PhoneLinkError(Exception):
    """A failure to report back to the agent as a tool error."""


# --- Database access -----------------------------------------------------------


def _database_dir():
    """The synced device folder Phone Link wrote to most recently."""
    candidates = []
    for db in glob.glob(os.path.join(PACKAGE_DIR, "LocalCache", "Indexed", "*", "System", "Database", "phone.db")):
        stamps = [os.path.getmtime(p) for p in (db, db + "-wal") if os.path.exists(p)]
        candidates.append((max(stamps), os.path.dirname(db)))
    if not candidates:
        raise PhoneLinkError("휴대폰과 연결(Phone Link) 데이터가 없습니다. 휴대폰과 연결 앱에서 휴대폰을 연결해 두세요.")
    return max(candidates)[1]


class _Db:
    """Read-only connection; falls back to a private copy if the file is locked."""

    def __init__(self, name):
        self.path = os.path.join(_database_dir(), name)
        self.tmp = None
        try:
            self.conn = sqlite3.connect("file:" + self.path.replace("\\", "/") + "?mode=ro", uri=True, timeout=5)
            self.conn.execute("select count(*) from sqlite_master").fetchone()
        except sqlite3.Error:
            self.tmp = tempfile.mkdtemp(prefix="phonelink-")
            for suffix in ("", "-wal", "-shm"):
                if os.path.exists(self.path + suffix):
                    shutil.copy2(self.path + suffix, os.path.join(self.tmp, name + suffix))
            self.conn = sqlite3.connect(os.path.join(self.tmp, name))

    def __enter__(self):
        return self.conn

    def __exit__(self, *exc):
        self.conn.close()
        if self.tmp:
            shutil.rmtree(self.tmp, ignore_errors=True)


def _time(value):
    """Phone Link stores FILETIME (100 ns since 1601); notifications use epoch ms."""
    if not value:
        return None
    if value > 10 ** 16:
        moment = EPOCH_1601 + datetime.timedelta(microseconds=value // 10)
    elif value > 10 ** 11:
        moment = datetime.datetime.fromtimestamp(value / 1000, datetime.timezone.utc)
    else:
        moment = datetime.datetime.fromtimestamp(value, datetime.timezone.utc)
    return moment.astimezone()


def _filetime(moment):
    return int((moment - EPOCH_1601).total_seconds() * 10 ** 7)


def _since(days):
    if not days:
        return 0
    return _filetime(datetime.datetime.now(datetime.timezone.utc) - datetime.timedelta(days=float(days)))


def _fmt(moment):
    return moment.strftime("%Y-%m-%d %H:%M") if moment else "?"


def _norm(number):
    """Compare numbers as Korean domestic digits: +82 10-1234-5678 -> 01012345678."""
    digits = re.sub(r"\D", "", number or "")
    if digits.startswith("82") and len(digits) > 9:
        digits = "0" + digits[2:]
    return digits


def _contacts():
    names = {}
    with _Db("contacts.db") as conn:
        for name, raw, shown in conn.execute(
                "select c.display_name, p.phone_number, p.display_phone_number from phonenumber p "
                "join contact c on c.contact_id = p.contact_id"):
            for number in (raw, shown):
                if number and name:
                    names.setdefault(_norm(number), name)
    return names


def _who(number, names):
    key = _norm(number)
    return names.get(key) or number or "?"


_MOJIBAKE = re.compile(r"[À-ÿ][\u0080-¿Œ-™]")


def _fix_text(text):
    """Undo UTF-8 text that Phone Link stored as Latin-1/cp1252 (e.g. some MMS subjects)."""
    if not text or not _MOJIBAKE.search(text):
        return text or ""
    for codec in ("latin-1", "cp1252"):
        try:
            return text.encode(codec).decode("utf-8")
        except UnicodeError:
            continue
    return text


def _numbers(recipient_list):
    return [n for n in re.split(r"[\s;,]+", recipient_list or "") if n]


# --- Messages -----------------------------------------------------------------


def _threads(names):
    """Conversations keyed by participant numbers, merging SMS/MMS and RCS threads."""
    threads = {}
    with _Db("phone.db") as conn:
        rows = [("sms", *r) for r in conn.execute(
            "select thread_id, recipient_list, timestamp, msg_count, unread_count from conversation")]
        rows += [("rcs", *r) for r in conn.execute(
            "select thread_id, recipient_list, timestamp, msg_count, unread_count from rcs_conversation")]
    for kind, thread_id, recipients, stamp, count, unread in rows:
        numbers = _numbers(recipients)
        key = tuple(sorted(_norm(n) for n in numbers)) or (f"{kind}:{thread_id}",)
        entry = threads.setdefault(key, {"numbers": numbers, "ids": set(), "time": 0, "count": 0, "unread": 0})
        entry["ids"].add((kind, thread_id))
        entry["time"] = max(entry["time"], stamp or 0)
        entry["count"] += count or 0
        entry["unread"] += unread or 0
    for entry in threads.values():
        entry["name"] = ", ".join(_who(n, names) for n in entry["numbers"]) or "?"
    return threads


def _messages(where_sms="1=1", where_rcs="1=1", params=()):
    """All locally synced messages as dicts, oldest first."""
    out = []
    with _Db("phone.db") as conn:
        for mid, tid, kind, sender, body, stamp in conn.execute(
                f"select message_id, thread_id, type, from_address, body, timestamp from message where {where_sms}", params):
            out.append({"src": "sms", "thread": ("sms", tid), "sent": kind == SENT, "from": sender,
                        "text": _fix_text(body), "time": stamp, "images": []})
        parts = {}
        for part_id, mid, ctype, text in conn.execute(
                "select part_id, message_id, content_type, text from mms_part order by message_id, sequence_num"):
            parts.setdefault(mid, []).append((part_id, ctype or "", text))
        for mid, tid, kind, sender, subject, stamp in conn.execute(
                f"select message_id, thread_id, type, from_address, subject, timestamp from mms where {where_sms}", params):
            texts = [_fix_text(t) for _, c, t in parts.get(mid, []) if c.startswith("text/") and t]
            images = [p for p, c, _ in parts.get(mid, []) if c.startswith("image/")]
            subject = _fix_text(subject)
            out.append({"src": "mms", "thread": ("sms", tid), "sent": kind == SENT, "from": sender,
                        "text": "\n".join(([subject] if subject else []) + texts), "time": stamp, "images": images})
        for mid, tid, kind, sender, body, stamp in conn.execute(
                f"select message_id, thread_id, type, from_address, body, timestamp from rcs_chat where {where_rcs}", params):
            out.append({"src": "rcs", "thread": ("rcs", tid), "sent": kind == SENT, "from": sender,
                        "text": _fix_text(body), "time": stamp, "images": []})
    out.sort(key=lambda m: m["time"] or 0)
    return out


def _line(msg, names):
    who = "나" if msg["sent"] else _who(msg["from"], names)
    text = msg["text"].strip() or ("(사진)" if msg["images"] else "(내용 없음)")
    extra = "".join(f" [사진 첨부 part_id={p}]" for p in msg["images"])
    return f"[{_fmt(_time(msg['time']))}] {who}: {text}{extra}"


def _find_thread(target, threads):
    """Pick the conversation for a contact name or phone number; exact before partial."""
    key = _norm(target)
    by_number = [t for t in threads.values() if key and any(_norm(n) == key for n in t["numbers"])]
    if by_number:
        return by_number
    exact = [t for t in threads.values() if t["name"] == target.strip()]
    if exact:
        return exact
    partial = [t for t in threads.values() if target.strip() and target.strip() in t["name"]]
    if len({t["name"] for t in partial}) > 1:
        names = sorted({t["name"] for t in partial})[:15]
        raise PhoneLinkError(f"'{target}'에 해당하는 대화가 여러 개입니다: {', '.join(names)}. 정확한 이름이나 번호로 다시 지정하세요.")
    if not partial:
        raise PhoneLinkError(f"'{target}' 대화를 찾지 못했습니다. list_conversations로 이름을 확인하세요.")
    return partial


def phone_status():
    folder = _database_dir()
    with _Db("phone.db") as conn:
        threads = conn.execute("select count(*) from conversation").fetchone()[0] + \
            conn.execute("select count(*) from rcs_conversation").fetchone()[0]
        local = [conn.execute(f"select count(*), min(timestamp), max(timestamp) from {t}").fetchone()
                 for t in ("message", "mms", "rcs_chat")]
    with _Db("photos.db") as conn:
        photos, thumbs, full, newest = conn.execute(
            "select count(*), sum(thumbnail is not null), sum(media is not null), max(taken_time) from media").fetchone()
    with _Db("notifications.db") as conn:
        notes = conn.execute("select count(*) from notifications").fetchone()[0]
    stamps = [s for _, lo, hi in local for s in (lo, hi) if s]
    span = f"{_fmt(_time(min(stamps)))} ~ {_fmt(_time(max(stamps)))}" if stamps else "없음"
    return "\n".join([
        f"휴대폰과 연결 데이터: {folder}",
        f"대화 {threads}개 / PC에 내용이 있는 메시지 {sum(c for c, _, _ in local)}개 (문자 {local[0][0]}, MMS {local[1][0]}, 채팅+ {local[2][0]}) — 기간 {span}",
        f"사진 {photos}장 (최근 촬영 {_fmt(_time(newest))}) — PC에 썸네일 {thumbs or 0}장, 원본 {full or 0}장",
        f"휴대폰 알림 {notes}개",
        "메시지 내용은 휴대폰과 연결이 최근에 동기화한 범위(보통 약 30일)만 있습니다.",
    ])


def list_conversations(limit=30, unread_only=False, query=""):
    names = _contacts()
    threads = sorted(_threads(names).values(), key=lambda t: t["time"], reverse=True)
    if unread_only:
        threads = [t for t in threads if t["unread"]]
    if query:
        threads = [t for t in threads if query in t["name"] or (_norm(query) and any(_norm(query) in _norm(n) for n in t["numbers"]))]
    last = {}
    for msg in _messages():
        last[msg["thread"]] = msg
    lines = []
    for t in threads[:max(1, min(int(limit), 300))]:
        recent = [last[i] for i in t["ids"] if i in last]
        preview = ""
        if recent:
            msg = max(recent, key=lambda m: m["time"] or 0)
            preview = " — " + re.sub(r"\s+", " ", msg["text"] or "(사진)")[:60]
        unread = f" · 안읽음 {t['unread']}" if t["unread"] else ""
        lines.append(f"- {t['name']} [{_fmt(_time(t['time']))}]{unread}{preview}")
    if not lines:
        return "조건에 맞는 대화가 없습니다."
    return f"대화 {len(lines)}개 (최근 순):\n" + "\n".join(lines)


def read_conversation(target, limit=50, days=None):
    names = _contacts()
    matches = _find_thread(target, _threads(names))
    ids = set().union(*(t["ids"] for t in matches))
    cutoff = _since(days)
    msgs = [m for m in _messages() if m["thread"] in ids and (m["time"] or 0) >= cutoff]
    title = ", ".join(sorted({t["name"] for t in matches}))
    if not msgs:
        return f"'{title}' 대화에 PC에 동기화된 메시지가 없습니다(휴대폰과 연결은 최근 약 30일치만 보관)."
    shown = msgs[-max(1, min(int(limit), 500)):]
    return f"'{title}' 대화 {len(msgs)}개 중 최근 {len(shown)}개:\n" + "\n".join(_line(m, names) for m in shown)


def recent_messages(days=1, limit=200, include_sent=True):
    names = _contacts()
    threads = _threads(names)
    title_of = {i: t["name"] for t in threads.values() for i in t["ids"]}
    cutoff = _since(days)
    msgs = [m for m in _messages() if (m["time"] or 0) >= cutoff and (include_sent or not m["sent"])]
    if not msgs:
        return f"최근 {days}일 동안 PC에 동기화된 메시지가 없습니다."
    msgs = msgs[-max(1, min(int(limit), 1000)):]
    groups = {}
    for m in msgs:
        groups.setdefault(title_of.get(m["thread"], _who(m["from"], names)), []).append(m)
    out = [f"최근 {days}일 메시지 {len(msgs)}개, 대화 {len(groups)}개:"]
    for title, items in sorted(groups.items(), key=lambda kv: kv[1][-1]["time"] or 0, reverse=True):
        out.append(f"\n## {title} ({len(items)}개)")
        out += [_line(m, names) for m in items]
    return "\n".join(out)


def search_messages(query, days=None, limit=50):
    if not query.strip():
        raise PhoneLinkError("검색어가 비어 있습니다.")
    names = _contacts()
    threads = _threads(names)
    title_of = {i: t["name"] for t in threads.values() for i in t["ids"]}
    cutoff = _since(days)
    hits = [m for m in _messages() if (m["time"] or 0) >= cutoff and query.lower() in m["text"].lower()]
    if not hits:
        return f"'{query}'가 들어간 메시지가 없습니다."
    hits = hits[-max(1, min(int(limit), 300)):]
    return f"'{query}' 검색 결과 {len(hits)}개:\n" + "\n".join(
        f"({title_of.get(m['thread'], '?')}) {_line(m, names)}" for m in hits)


def list_notifications(limit=30):
    with _Db("notifications.db") as conn:
        rows = conn.execute("select json, post_time from notifications order by post_time desc limit ?",
                            (max(1, min(int(limit), 200)),)).fetchall()
    if not rows:
        return "PC에 동기화된 휴대폰 알림이 없습니다."
    out = []
    for raw, stamp in rows:
        try:
            note = json.loads(raw)
        except ValueError:
            continue
        app = note.get("appName") or note.get("packageName") or "?"
        body = re.sub(r"\s+", " ", " / ".join(x for x in (note.get("title"), note.get("text")) if x))
        out.append(f"- [{_fmt(_time(note.get('postTime') or stamp))}] {app}: {body[:200]}")
    return f"휴대폰 알림 {len(out)}개 (최근 순):\n" + "\n".join(out)


# --- Photos -------------------------------------------------------------------


def _photo_rows(days=None, date_from="", date_to="", ids=None, limit=2000, offset=0):
    where, params = ["1=1"], []
    if ids:
        where.append(f"id in ({','.join('?' * len(ids))})")
        params += [int(i) for i in ids]
    if days:
        where.append("taken_time >= ?")
        params.append(_since(days))
    for value, op, extra in ((date_from, ">=", 0), (date_to, "<", 1)):
        if value:
            day = datetime.datetime.strptime(value, "%Y-%m-%d").astimezone() + datetime.timedelta(days=extra)
            where.append(f"taken_time {op} ?")
            params.append(_filetime(day))
    with _Db("photos.db") as conn:
        return conn.execute(
            "select id, name, taken_time, width, height, size, mime_type, thumbnail is not null, media is not null "
            f"from media where {' and '.join(where)} order by taken_time desc limit ? offset ?",
            params + [max(1, min(int(limit), 2000)), max(0, int(offset))]).fetchall()


def list_photos(days=None, date_from="", date_to="", limit=50, offset=0):
    rows = _photo_rows(days, date_from, date_to, None, limit, offset)
    if not rows:
        return "조건에 맞는 사진이 없습니다(휴대폰과 연결은 최근 2,000장까지만 보관)."
    lines = []
    for pid, name, taken, w, h, size, _, thumb, full in rows:
        local = "고화질 사본" if full else ("미리보기" if thumb else "PC에 없음")
        lines.append(f"- id {pid} | {_fmt(_time(taken))} | {name} | {w}x{h} | {(size or 0) / 1048576:.1f}MB | {local}")
    return f"사진 {len(rows)}장 (최신순):\n" + "\n".join(lines)


def photo_summary(group_by="day", days=None):
    rows = _photo_rows(days=days)
    fmt = "%Y-%m" if group_by == "month" else "%Y-%m-%d"
    groups = {}
    for _, _, taken, _, _, size, _, thumb, full in rows:
        g = groups.setdefault(_time(taken).strftime(fmt), [0, 0, 0])
        g[0] += 1
        g[1] += size or 0
        g[2] += 1 if (thumb or full) else 0
    if not groups:
        return "사진이 없습니다."
    lines = [f"- {k}: {v[0]}장, {v[1] / 1048576:.0f}MB (PC에 이미지가 있는 것 {v[2]}장)" for k, v in sorted(groups.items(), reverse=True)]
    return f"촬영 {'월' if group_by == 'month' else '일'}별 사진 {len(rows)}장:\n" + "\n".join(lines)


def _photo_blob(pid):
    with _Db("photos.db") as conn:
        row = conn.execute("select name, taken_time, width, height, media, thumbnail, mime_type from media where id = ?",
                           (int(pid),)).fetchone()
    if not row:
        raise PhoneLinkError(f"사진 id {pid}가 없습니다.")
    return row


def get_photo(photo_id):
    name, taken, w, h, media, thumb, mime = _photo_blob(photo_id)
    data, kind = (media, "원본") if media else ((thumb, "미리보기 384x512") if thumb else (None, None))
    meta = f"id {photo_id} | {name} | 촬영 {_fmt(_time(taken))} | 원본 {w}x{h}"
    if not data:
        return [{"type": "text", "text": meta + "\nPC에 이 사진의 이미지가 없습니다. fetch_photo로 휴대폰에서 고화질 사본을 받아 보세요."}]
    return [{"type": "text", "text": f"{meta} ({kind})"},
            {"type": "image", "data": base64.b64encode(data).decode("ascii"), "mimeType": mime or "image/jpeg"}]


def get_attachment(part_id):
    with _Db("phone.db") as conn:
        row = conn.execute("select content_type, blob, name from mms_part where part_id = ?", (int(part_id),)).fetchone()
    if not row or not row[1] or not (row[0] or "").startswith("image/"):
        raise PhoneLinkError(f"part_id {part_id}에 해당하는 사진 첨부가 없습니다.")
    return [{"type": "text", "text": f"MMS 사진 첨부 part_id {part_id} {row[2] or ''}".strip()},
            {"type": "image", "data": base64.b64encode(row[1]).decode("ascii"), "mimeType": row[0].split(";")[0]}]


def export_photos(folder="", days=None, date_from="", date_to="", ids=None, group_by="month"):
    rows = _photo_rows(days, date_from, date_to, ids)
    if not rows:
        raise PhoneLinkError("내보낼 사진이 없습니다. 기간이나 id를 확인하세요.")
    root = os.path.abspath(os.path.expandvars(os.path.expanduser(folder or DEFAULT_EXPORT_DIR)))
    os.makedirs(root, exist_ok=True)
    saved_full = saved_thumb = 0
    index = []
    for pid, name, taken, w, h, size, _, thumb, full in rows:
        moment = _time(taken)
        sub = {"month": moment.strftime("%Y-%m"), "day": moment.strftime("%Y-%m-%d")}.get(group_by, "")
        target_dir = os.path.join(root, sub)
        saved = ""
        if full or thumb:
            _, _, _, _, media, thumbnail, _ = _photo_blob(pid)
            stem, ext = os.path.splitext(name or f"photo_{pid}.jpg")
            filename = f"{stem}_고화질.jpg" if media else f"{stem}_미리보기.jpg"
            os.makedirs(target_dir, exist_ok=True)
            saved = os.path.join(target_dir, filename)
            with open(saved, "wb") as f:
                f.write(media or thumbnail)
            stamp = moment.timestamp()
            os.utime(saved, (stamp, stamp))
            if media:
                saved_full += 1
            else:
                saved_thumb += 1
        index.append([pid, name, _fmt(moment), w, h, f"{(size or 0) / 1048576:.1f}",
                      "고화질 사본" if full else ("미리보기" if thumb else "PC에 없음"), saved])
    csv_path = os.path.join(root, "사진목록.csv")
    with open(csv_path, "w", encoding="utf-8-sig", newline="") as f:
        writer = csv.writer(f)
        writer.writerow(["id", "파일명", "촬영일시", "가로", "세로", "원본MB", "PC 보관", "저장 위치"])
        writer.writerows(index)
    missing = len(rows) - saved_full - saved_thumb
    return (f"{root} 에 정리했습니다: 사진 {len(rows)}장 중 고화질 사본 {saved_full}장, 미리보기 {saved_thumb}장 저장"
            f"{f', {missing}장은 PC에 이미지가 없어 목록에만 기록' if missing else ''}.\n목록: {csv_path}")


# --- Phone Link window actions (UI Automation) --------------------------------

user32 = ctypes.WinDLL("user32", use_last_error=True)
WNDENUMPROC = ctypes.WINFUNCTYPE(wt.BOOL, wt.HWND, wt.LPARAM)
user32.EnumWindows.argtypes = [WNDENUMPROC, wt.LPARAM]
user32.GetClassNameW.argtypes = [wt.HWND, wt.LPWSTR, ctypes.c_int]
user32.GetWindowTextW.argtypes = [wt.HWND, wt.LPWSTR, ctypes.c_int]
user32.IsIconic.argtypes = [wt.HWND]
user32.ShowWindow.argtypes = [wt.HWND, ctypes.c_int]
SW_SHOWNOACTIVATE, SW_SHOWMINNOACTIVE = 4, 7


def _phonelink_window():
    found = []

    @WNDENUMPROC
    def collect(hwnd, _):
        cls, title = ctypes.create_unicode_buffer(256), ctypes.create_unicode_buffer(256)
        user32.GetClassNameW(hwnd, cls, 256)
        user32.GetWindowTextW(hwnd, title, 256)
        if cls.value == "WinUIDesktopWin32WindowClass" and title.value in ("휴대폰과 연결", "Phone Link"):
            found.append(hwnd)
        return True

    user32.EnumWindows(collect, 0)
    return found[0] if found else None


def _ensure_window():
    hwnd = _phonelink_window()
    if hwnd:
        return hwnd
    subprocess.Popen(["explorer.exe", r"shell:AppsFolder\Microsoft.YourPhone_8wekyb3d8bbwe!App"])
    for _ in range(40):
        time.sleep(0.5)
        hwnd = _phonelink_window()
        if hwnd:
            time.sleep(2)  # let the first page finish loading
            return hwnd
    raise PhoneLinkError("휴대폰과 연결 앱 창을 열지 못했습니다. 앱을 직접 실행해 두세요.")


def _run_ui(action, **params):
    """Run one phonelink_ui.ps1 action; the window is shown without focus and re-minimized after."""
    hwnd = _ensure_window()
    minimized = bool(user32.IsIconic(hwnd))
    if minimized:
        user32.ShowWindow(hwnd, SW_SHOWNOACTIVATE)
        time.sleep(1.0)
    fd, result = tempfile.mkstemp(suffix=".json", prefix="phonelink-ui-")
    os.close(fd)
    args = ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", UI_SCRIPT,
            "-Hwnd", str(hwnd), "-Action", action, "-ResultFile", result]
    for key, value in params.items():
        args += [f"-{key}", str(value)]
    try:
        proc = subprocess.run(args, capture_output=True, timeout=180,
                              creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        try:
            with open(result, encoding="utf-8-sig") as f:
                outcome = json.loads(f.read() or "{}")
        except (OSError, ValueError):
            outcome = {}
        if "ok" not in outcome:
            err = (proc.stderr or proc.stdout or b"").decode("utf-8", "replace")[-800:]
            raise PhoneLinkError(f"휴대폰과 연결 화면 조작에 실패했습니다: {err.strip() or '결과 없음'}")
        if not outcome["ok"]:
            raise PhoneLinkError(outcome.get("message", "휴대폰과 연결 화면 조작에 실패했습니다."))
        return outcome
    finally:
        os.remove(result)
        if minimized:
            # Phone Link can restore itself after a dialog closes, so check and minimize again.
            for _ in range(3):
                user32.ShowWindow(hwnd, SW_SHOWMINNOACTIVE)
                time.sleep(0.5)
                if user32.IsIconic(hwnd):
                    break


def _recipient_number(to):
    """A phone number as typed, or the single number saved for that exact contact name."""
    if re.fullmatch(r"[+\d][\d\s\-()]{6,}", to.strip()):
        return _norm(to)
    numbers = set()
    with _Db("contacts.db") as conn:
        for raw, shown in conn.execute(
                "select p.phone_number, p.display_phone_number from phonenumber p join contact c "
                "on c.contact_id = p.contact_id where c.display_name = ?", (to.strip(),)):
            numbers.add(_norm(raw or shown))
    if not numbers:
        raise PhoneLinkError(f"연락처에 '{to}' 이름이 없습니다. 전화번호로 지정하세요.")
    if len(numbers) > 1:
        raise PhoneLinkError(f"'{to}' 연락처에 번호가 여러 개입니다: {', '.join(sorted(numbers))}. 번호로 지정하세요.")
    return numbers.pop()


def send_message(to, text):
    if not text or not text.strip():
        raise PhoneLinkError("보낼 메시지가 비어 있습니다.")
    number = _recipient_number(to)
    fd, path = tempfile.mkstemp(suffix=".txt", prefix="phonelink-msg-")
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        f.write(text.strip())
    try:
        outcome = _run_ui("Send", Number=number, TextFile=path)
    finally:
        os.remove(path)
    return outcome["message"] + " (휴대폰과 연결 목록에는 동기화 후 몇 초~몇 분 뒤 나타납니다)"


def fetch_photo(photo_id):
    """Open the photo in Phone Link's viewer, which caches a ~2000px copy, and return it."""
    name, taken, w, h, media, thumb, mime = _photo_blob(photo_id)
    if not media:
        _run_ui("Open", Name=name)
        try:
            for _ in range(60):
                media, thumb = _photo_blob(photo_id)[4:6]
                if media:
                    break
                time.sleep(0.5)
        finally:
            try:
                _run_ui("Back")
            except PhoneLinkError:
                pass
    meta = f"id {photo_id} | {name} | 촬영 {_fmt(_time(taken))} | 원본 {w}x{h}"
    if media:
        return [{"type": "text", "text": meta + " (고화질 사본, 원본 해상도 아님)"},
                {"type": "image", "data": base64.b64encode(media).decode("ascii"), "mimeType": mime or "image/jpeg"}]
    # Phone Link shows "사용자 장치에서 동기화 중" until the phone sends the copy; a sleeping phone can stall it.
    note = "휴대폰이 30초 안에 고화질본을 보내지 않았습니다(휴대폰 화면을 켜 두면 빨라짐)."
    if not thumb:
        raise PhoneLinkError(f"'{name}': {note} 잠시 뒤 다시 시도하세요.")
    return [{"type": "text", "text": f"{meta} (미리보기 384x512) — {note} 잠시 뒤 다시 받으면 고화질로 바뀝니다."},
            {"type": "image", "data": base64.b64encode(thumb).decode("ascii"), "mimeType": "image/jpeg"}]


def delete_photo(photo_id, confirm=False):
    if confirm is not True:
        raise PhoneLinkError("사진 삭제는 휴대폰에서 지워집니다. 사용자가 이 사진 삭제를 확인했을 때만 confirm=true 로 다시 호출하세요.")
    name, taken = _photo_blob(photo_id)[:2]
    _run_ui("Delete", Name=name)
    for _ in range(40):
        with _Db("photos.db") as conn:
            if not conn.execute("select 1 from media where id = ?", (int(photo_id),)).fetchone():
                return f"'{name}'(촬영 {_fmt(_time(taken))}) 을 휴대폰에서 삭제했습니다."
        time.sleep(0.5)
    return f"'{name}' 삭제를 요청했지만 PC 목록에서는 아직 사라지지 않았습니다. 휴대폰과 연결 사진 탭에서 확인하세요."


# --- MCP plumbing ---------------------------------------------------------------

DAYS = {"type": "number", "description": "최근 며칠(예: 1 = 최근 24시간). 생략하면 전체."}
LIMIT = {"type": "integer", "minimum": 1, "description": "최대 개수."}
DATE = {"type": "string", "description": "YYYY-MM-DD (촬영일, 이 PC 시간대 기준)."}
READ_ONLY = {"readOnlyHint": True, "openWorldHint": False}

TOOLS = [
    {"name": "phone_status", "description": "휴대폰과 연결(Phone Link) 동기화 상태: 대화·메시지·사진·알림 개수와 메시지 보관 기간.",
     "inputSchema": {"type": "object", "properties": {}}, "annotations": {"title": "동기화 상태", **READ_ONLY}},
    {"name": "list_conversations", "description": "문자(SMS/MMS/채팅+) 대화 목록을 최근 순으로 연락처 이름, 마지막 시각, 안 읽은 수, 마지막 메시지 미리보기와 함께 보여 줍니다.",
     "inputSchema": {"type": "object", "properties": {"limit": {**LIMIT, "default": 30}, "unread_only": {"type": "boolean", "default": False},
                                                       "query": {"type": "string", "description": "이름이나 번호 일부로 거르기."}}},
     "annotations": {"title": "대화 목록", **READ_ONLY}},
    {"name": "read_conversation", "description": "한 상대(연락처 이름 또는 전화번호)와 주고받은 문자를 시간순으로 읽습니다. 사진 첨부는 part_id로 표시되며 get_attachment로 볼 수 있습니다.",
     "inputSchema": {"type": "object", "properties": {"target": {"type": "string", "description": "연락처 이름 또는 전화번호."},
                                                       "limit": {**LIMIT, "default": 50}, "days": DAYS}, "required": ["target"]},
     "annotations": {"title": "대화 읽기", **READ_ONLY}},
    {"name": "recent_messages", "description": "최근 N일 동안 받은/보낸 모든 문자를 대화별로 묶어 보여 줍니다. 문자 정리·분류·요약에 씁니다.",
     "inputSchema": {"type": "object", "properties": {"days": {**DAYS, "default": 1}, "limit": {**LIMIT, "default": 200},
                                                       "include_sent": {"type": "boolean", "default": True}}},
     "annotations": {"title": "최근 문자", **READ_ONLY}},
    {"name": "search_messages", "description": "문자 내용에서 단어를 찾습니다(대소문자 무시).",
     "inputSchema": {"type": "object", "properties": {"query": {"type": "string"}, "days": DAYS, "limit": {**LIMIT, "default": 50}},
                     "required": ["query"]}, "annotations": {"title": "문자 검색", **READ_ONLY}},
    {"name": "list_notifications", "description": "휴대폰 앱 알림(카톡·쇼핑·금융 등)을 최근 순으로 보여 줍니다.",
     "inputSchema": {"type": "object", "properties": {"limit": {**LIMIT, "default": 30}}}, "annotations": {"title": "휴대폰 알림", **READ_ONLY}},
    {"name": "list_photos", "description": "휴대폰 최근 사진(최대 2,000장)의 id·촬영 시각·파일명·해상도·크기와 PC 보관 상태(원본/미리보기/없음)를 최신순으로 보여 줍니다.",
     "inputSchema": {"type": "object", "properties": {"days": DAYS, "date_from": DATE, "date_to": DATE, "limit": {**LIMIT, "default": 50},
                                                       "offset": {"type": "integer", "minimum": 0, "default": 0}}},
     "annotations": {"title": "사진 목록", **READ_ONLY}},
    {"name": "photo_summary", "description": "사진을 촬영 일별 또는 월별 장수·용량으로 요약합니다. 사진 정리 계획을 세울 때 씁니다.",
     "inputSchema": {"type": "object", "properties": {"group_by": {"type": "string", "enum": ["day", "month"], "default": "day"}, "days": DAYS}},
     "annotations": {"title": "사진 요약", **READ_ONLY}},
    {"name": "get_photo", "description": "사진 한 장을 이미지로 돌려줍니다(원본이 없으면 PC에 저장된 384x512 미리보기). 내용 확인·분류에 씁니다.",
     "inputSchema": {"type": "object", "properties": {"photo_id": {"type": "integer"}}, "required": ["photo_id"]},
     "annotations": {"title": "사진 보기", **READ_ONLY}},
    {"name": "get_attachment", "description": "문자(MMS)에 첨부된 사진을 이미지로 돌려줍니다. part_id는 read_conversation 결과에 나옵니다.",
     "inputSchema": {"type": "object", "properties": {"part_id": {"type": "integer"}}, "required": ["part_id"]},
     "annotations": {"title": "문자 첨부 사진", **READ_ONLY}},
    {"name": "export_photos", "description": "사진을 PC 폴더에 촬영 월/일별 하위 폴더로 정리해 저장하고 사진목록.csv(전체 목록, 엑셀용)를 만듭니다. PC에 있는 이미지(원본 또는 미리보기)만 파일로 저장되고 나머지는 목록에만 기록됩니다.",
     "inputSchema": {"type": "object", "properties": {
         "folder": {"type": "string", "description": "저장 폴더. 생략하면 사진\\휴대폰 사진 정리."},
         "days": DAYS, "date_from": DATE, "date_to": DATE,
         "ids": {"type": "array", "items": {"type": "integer"}, "description": "특정 사진 id만."},
         "group_by": {"type": "string", "enum": ["month", "day", "none"], "default": "month"}}},
     "annotations": {"title": "사진 정리 내보내기", "readOnlyHint": False, "destructiveHint": False, "openWorldHint": False}},
    {"name": "fetch_photo", "description": "휴대폰과 연결 앱에서 사진을 열어 약 2000px 고화질 사본을 받아 이미지로 돌려줍니다(이후 get_photo·export_photos도 이 사본을 씀). 원본 해상도는 아닙니다. 앱 창이 잠깐 표시됩니다.",
     "inputSchema": {"type": "object", "properties": {"photo_id": {"type": "integer"}}, "required": ["photo_id"]},
     "annotations": {"title": "고화질 사진 받기", "readOnlyHint": False, "destructiveHint": False, "openWorldHint": False}},
    {"name": "send_message", "description": "휴대폰과 연결로 문자(SMS)를 보냅니다. 받는 사람은 전화번호 또는 정확한 연락처 이름(번호가 하나일 때) 한 명. 사용자가 받는 사람과 내용을 지시했을 때만 쓰고, 보낸 뒤 문안을 그대로 보고하세요.",
     "inputSchema": {"type": "object", "properties": {"to": {"type": "string", "description": "전화번호 또는 연락처 이름."},
                                                       "text": {"type": "string", "description": "보낼 내용."}}, "required": ["to", "text"]},
     "annotations": {"title": "문자 보내기", "readOnlyHint": False, "destructiveHint": False, "openWorldHint": True}},
    {"name": "delete_photo", "description": "휴대폰에서 사진을 삭제합니다(되돌릴 수 없을 수 있음). 사용자가 그 사진(id·파일명)을 지우라고 확인한 경우에만 confirm=true로 호출하세요. 여러 장이면 한 장씩 호출합니다.",
     "inputSchema": {"type": "object", "properties": {"photo_id": {"type": "integer"},
                                                       "confirm": {"type": "boolean", "description": "사용자가 삭제를 확인했으면 true."}},
                     "required": ["photo_id", "confirm"]},
     "annotations": {"title": "사진 삭제", "readOnlyHint": False, "destructiveHint": True, "openWorldHint": True}},
]

INSTRUCTIONS = (
    "Windows '휴대폰과 연결'로 안드로이드 휴대폰의 문자·연락처·알림·사진을 다룹니다. 읽기는 PC에 동기화된 데이터에서, "
    "문자 보내기·고화질 사진 받기·사진 삭제는 휴대폰과 연결 앱 화면을 자동 조작해 처리합니다(앱 창이 잠깐 보일 수 있음). "
    "메시지 내용은 최근 약 30일치만 PC에 있고, 사진은 최근 2,000장까지입니다. 보내기·삭제는 사용자가 대상과 내용을 지시했을 때만 하고, "
    "인증번호·금융 정보 같은 민감한 내용은 사용자가 요청한 범위에서만 다루세요."
)


def _call_tool(name, args):
    if name in ("get_photo", "get_attachment", "fetch_photo"):
        if name == "get_photo":
            return get_photo(args["photo_id"])
        return get_attachment(args["part_id"]) if name == "get_attachment" else fetch_photo(args["photo_id"])
    handlers = {
        "phone_status": lambda: phone_status(),
        "list_conversations": lambda: list_conversations(args.get("limit", 30), args.get("unread_only", False), args.get("query", "")),
        "read_conversation": lambda: read_conversation(args["target"], args.get("limit", 50), args.get("days")),
        "recent_messages": lambda: recent_messages(args.get("days", 1), args.get("limit", 200), args.get("include_sent", True)),
        "search_messages": lambda: search_messages(args["query"], args.get("days"), args.get("limit", 50)),
        "list_notifications": lambda: list_notifications(args.get("limit", 30)),
        "list_photos": lambda: list_photos(args.get("days"), args.get("date_from", ""), args.get("date_to", ""), args.get("limit", 50), args.get("offset", 0)),
        "photo_summary": lambda: photo_summary(args.get("group_by", "day"), args.get("days")),
        "export_photos": lambda: export_photos(args.get("folder", ""), args.get("days"), args.get("date_from", ""),
                                               args.get("date_to", ""), args.get("ids"), args.get("group_by", "month")),
        "send_message": lambda: send_message(args["to"], args["text"]),
        "delete_photo": lambda: delete_photo(args["photo_id"], args.get("confirm") is True),
    }
    if name not in handlers:
        raise PhoneLinkError(f"알 수 없는 도구: {name}")
    return [{"type": "text", "text": handlers[name]()}]


def _handle(msg):
    method = msg.get("method")
    if method is None or "id" not in msg:
        return None  # responses and notifications need no reply
    req_id = msg["id"]
    params = msg.get("params") or {}
    if method == "initialize":
        asked = params.get("protocolVersion")
        result = {
            "protocolVersion": asked if asked in PROTOCOL_VERSIONS else PROTOCOL_VERSIONS[1],
            "capabilities": {"tools": {"listChanged": False}},
            "serverInfo": {"name": SERVER_NAME, "version": SERVER_VERSION},
            "instructions": INSTRUCTIONS,
        }
    elif method == "ping":
        result = {}
    elif method == "tools/list":
        result = {"tools": TOOLS}
    elif method == "tools/call":
        try:
            result = {"content": _call_tool(params.get("name"), params.get("arguments") or {}), "isError": False}
        except (PhoneLinkError, KeyError, ValueError) as e:
            text = str(e) if isinstance(e, PhoneLinkError) else f"잘못된 입력: {e!r}"
            result = {"content": [{"type": "text", "text": text}], "isError": True}
        except Exception as e:  # report instead of dropping the server
            result = {"content": [{"type": "text", "text": f"내부 오류: {e!r}"}], "isError": True}
    else:
        return {"jsonrpc": "2.0", "id": req_id, "error": {"code": -32601, "message": f"Method not found: {method}"}}
    return {"jsonrpc": "2.0", "id": req_id, "result": result}


def main():
    sys.stdin.reconfigure(encoding="utf-8")
    sys.stdout.reconfigure(encoding="utf-8", newline="\n")
    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue
        try:
            msg = json.loads(line)
        except json.JSONDecodeError:
            reply = {"jsonrpc": "2.0", "id": None, "error": {"code": -32700, "message": "Parse error"}}
        else:
            reply = _handle(msg) if isinstance(msg, dict) else None
        if reply is not None:
            sys.stdout.write(json.dumps(reply, ensure_ascii=False) + "\n")
            sys.stdout.flush()


if __name__ == "__main__":
    if "--check" in sys.argv[1:]:
        sys.stdout.reconfigure(encoding="utf-8")
        try:
            print(phone_status())
        except PhoneLinkError as e:
            print("문제:", e)
            sys.exit(1)
        sys.exit(0)
    main()
