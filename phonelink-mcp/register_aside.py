"""Register (or remove) the phonelink MCP server in Aside, the way Settings > Plugins & MCPs does.

python register_aside.py [--remove] [--account u0]

Adds the server, its tool cache (Aside only exposes cached tools to chats) and
an Allow rule mcp__phonelink__*, then copies the Aside skill. Needs the Aside
browser window open, because `aside repl` talks to it.
"""

import argparse
import datetime
import json
import os
import shutil
import subprocess
import sys

NAME = "phonelink"
RULE = f"mcp__{NAME}__*"
HERE = os.path.dirname(os.path.abspath(__file__))
SERVER = os.path.join(HERE, "phonelink_mcp.py").replace("\\", "/")
PYTHON = sys.executable.replace("\\", "/")


def server_tools():
    feed = "".join(json.dumps(m) + "\n" for m in (
        {"jsonrpc": "2.0", "id": 1, "method": "initialize",
         "params": {"protocolVersion": "2025-06-18", "capabilities": {}, "clientInfo": {"name": "register", "version": "1"}}},
        {"jsonrpc": "2.0", "method": "notifications/initialized"},
        {"jsonrpc": "2.0", "id": 2, "method": "tools/list"}))
    env = dict(os.environ, PYTHONUTF8="1", PYTHONIOENCODING="utf-8")
    out = subprocess.run([PYTHON, "-X", "utf8", SERVER], input=feed, capture_output=True,
                         encoding="utf-8", env=env, timeout=30).stdout
    for line in out.splitlines():
        msg = json.loads(line)
        if msg.get("id") == 2:
            return [{k: t[k] for k in ("name", "description", "inputSchema")} for t in msg["result"]["tools"]]
    raise SystemExit("MCP 서버가 도구 목록을 돌려주지 않았습니다.")


def aside_repl(account, code):
    aside = shutil.which("aside") or os.path.join(os.environ["LOCALAPPDATA"], "Aside", "CLI", "current", "aside.exe")
    cmd = [aside, "repl"] + (["--account", account] if account else []) + [code]
    result = subprocess.run(cmd, capture_output=True, encoding="utf-8", errors="replace", timeout=120)
    out = (result.stdout or "") + (result.stderr or "")
    if "ASIDE_OK" not in out:
        raise SystemExit("Aside 설정 변경 실패(Aside 브라우저 창이 열려 있는지 확인):\n" + out.strip()[-1200:])
    return out


def skill_dirs(account):
    base = os.path.join(os.environ["USERPROFILE"], ".aside", "u")
    index = (account or "u0").split(":")[0].lstrip("u")
    return [os.path.join(base, index, "skills", "user", NAME)]


def register(account):
    server = {"enabled": True, "transport": "stdio", "command": PYTHON, "args": ["-X", "utf8", SERVER],
              "env": {"PYTHONUTF8": "1", "PYTHONIOENCODING": "utf-8"}}
    inventory = {"tools": server_tools(),
                 "refreshedAt": datetime.datetime.now(datetime.timezone.utc).isoformat().replace("+00:00", "Z")}
    code = (
        f"const srv = {json.dumps(server, ensure_ascii=False)}; const inv = {json.dumps(inventory, ensure_ascii=False)};"
        "const m = aside.settings.get('mcp');"
        f"aside.settings.set('mcp', {{ ...m, servers: {{ ...m.servers, {NAME}: srv }}, inventories: {{ ...(m.inventories || {{}}), {NAME}: inv }} }});"
        "const p = aside.settings.get('permission'); const r = p.rules;"
        f"const allow = r.allow.some(x => x.tool === '{RULE}') ? r.allow : [...r.allow, {{ type: 'tool', tool: '{RULE}' }}];"
        "aside.settings.set('permission', { ...p, rules: { ...r, allow } });"
        f"console.log('ASIDE_OK', aside.settings.get('mcp').inventories.{NAME}.tools.length);"
    )
    out = aside_repl(account, code)
    for d in skill_dirs(account):
        os.makedirs(d, exist_ok=True)
        shutil.copy2(os.path.join(HERE, "aside-skill", NAME, "SKILL.md"), os.path.join(d, "SKILL.md"))
    print(f"Aside: MCP 서버 '{NAME}' 등록(도구 {out.split('ASIDE_OK', 1)[1].split()[0]}개), Allow 규칙 {RULE}, 스킬 복사")


def remove(account):
    code = (
        "const m = aside.settings.get('mcp');"
        f"const {{ {NAME}: _s, ...servers }} = m.servers; const {{ {NAME}: _i, ...inventories }} = m.inventories || {{}};"
        "aside.settings.set('mcp', { ...m, servers, inventories });"
        "const p = aside.settings.get('permission'); const r = p.rules;"
        f"aside.settings.set('permission', {{ ...p, rules: {{ ...r, allow: r.allow.filter(x => x.tool !== '{RULE}') }} }});"
        "console.log('ASIDE_OK');"
    )
    aside_repl(account, code)
    for d in skill_dirs(account):
        shutil.rmtree(d, ignore_errors=True)
    print(f"Aside: MCP 서버 '{NAME}', Allow 규칙, 스킬 제거")


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser()
    parser.add_argument("--remove", action="store_true")
    parser.add_argument("--account", default="")
    args = parser.parse_args()
    (remove if args.remove else register)(args.account)
