"""Register the existing Phone Link server and Codex skill without new dependencies."""

import argparse
import datetime
import json
import os
from pathlib import Path
import shutil
import sys
import tomllib


ROOT = Path(__file__).resolve().parent
BEGIN = "<!-- BEGIN CODEX PHONELINK -->"
END = "<!-- END CODEX PHONELINK -->"


def install(codex_dir, python_exe, source_dir=ROOT, dry_run=False):
    codex_dir, python_exe, source_dir = map(Path, (codex_dir, python_exe, source_dir))
    server_path = source_dir / "phonelink_mcp.py"
    skill_source = source_dir / "codex-skill" / "phonelink" / "SKILL.md"
    for required in (python_exe, server_path, skill_source):
        if not required.is_file():
            raise RuntimeError(f"Required file is missing: {required}")

    quoted = lambda value: json.dumps(str(value), ensure_ascii=False)
    block = f'''\n[mcp_servers.phonelink]
# Shared Claude/Aside Phone Link server; maintained by register_codex.py.
command = {quoted(python_exe)}
args = ["-X", "utf8", {quoted(server_path)}]
cwd = {quoted(source_dir)}
enabled = true
startup_timeout_sec = 20
tool_timeout_sec = 240
default_tools_approval_mode = "writes"

[mcp_servers.phonelink.env]
PYTHONUTF8 = "1"
PYTHONIOENCODING = "utf-8"

[mcp_servers.phonelink.tools.send_message]
approval_mode = "prompt"

[mcp_servers.phonelink.tools.delete_photo]
approval_mode = "prompt"
'''
    route = f'''{BEGIN}
### Phone Link / 휴대폰과 연결

For Android SMS/MMS/RCS, phone notifications, and phone photos through Windows
Phone Link (휴대폰과 연결), use the `phonelink` MCP server first and follow
`{(codex_dir / "skills" / "phonelink" / "SKILL.md").as_posix()}`.
Do not confuse this with Codex mobile remote/ADB, KakaoTalk, or browser QA.
Read tools use the locally synced database; send_message, fetch_photo, and
delete_photo operate the Phone Link window and must run serially, never while
another agent or the user is operating that window. Never send a test SMS or
delete a photo merely to verify installation. Sending needs an explicit user
request; deletion needs user confirmation of the identified photo list.
If the current session has no phonelink tools, reload MCP or start a new local
thread; never bypass tool approval by invoking write functions through a shell.
{END}'''

    config_path = codex_dir / "config.toml"
    agents_path = codex_dir / "AGENTS.md"
    skill_path = codex_dir / "skills" / "phonelink" / "SKILL.md"
    originals = {p: p.read_bytes() if p.exists() else None for p in (config_path, agents_path, skill_path)}
    config = originals[config_path] or b""
    try:
        parsed = tomllib.loads(config.decode("utf-8-sig"))
    except (tomllib.TOMLDecodeError, UnicodeError):
        raise RuntimeError("Invalid Codex config.toml; no changes made") from None
    desired = tomllib.loads(block)["mcp_servers"]["phonelink"]
    existing = parsed.get("mcp_servers", {}).get("phonelink")
    if existing is not None and existing != desired:
        raise RuntimeError("Existing phonelink MCP configuration differs; merge explicitly instead of overwriting")
    new_config = config if existing is not None else config + (b"\n" if config and not config.endswith(b"\n") else b"") + block.encode("utf-8")

    agents = (originals[agents_path] or b"").decode("utf-8-sig")
    if BEGIN in agents or END in agents:
        if agents.count(BEGIN) != 1 or agents.count(END) != 1 or agents.index(END) < agents.index(BEGIN):
            raise RuntimeError("Malformed existing phonelink AGENTS routing; no changes made")
        start, stop = agents.index(BEGIN), agents.index(END) + len(END)
        new_agents = agents[:start] + route + agents[stop:]
    else:
        new_agents = agents + ("\n\n" if agents else "") + route + "\n"
    new_agents_bytes = (b"\xef\xbb\xbf" if (originals[agents_path] or b"").startswith(b"\xef\xbb\xbf") else b"") + new_agents.encode("utf-8")
    changes = {config_path: new_config, agents_path: new_agents_bytes, skill_path: skill_source.read_bytes()}
    changes = {p: content for p, content in changes.items() if originals[p] != content}
    result = {"changed": [str(p) for p in changes], "backups": [], "dry_run": dry_run}
    if dry_run or not changes:
        return result

    # Refuse if another client edited a target after the read-only planning phase.
    for path in changes:
        current = path.read_bytes() if path.exists() else None
        if current != originals[path]:
            raise RuntimeError(f"Concurrent edit detected; no changes made: {path}")
    stamp = datetime.datetime.now().strftime("%Y%m%d-%H%M%S-%f")
    for path in changes:
        if originals[path] is not None:
            backup = path.with_name(path.name + ".bak-before-phonelink-" + stamp)
            shutil.copy2(path, backup)
            result["backups"].append(str(backup))
    for path, content in changes.items():
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(content)
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--codex-home", type=Path, default=Path(os.environ.get("CODEX_HOME") or Path.home() / ".codex"))
    parser.add_argument("--python", type=Path, default=Path(sys.executable))
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()
    try:
        result = install(args.codex_home.resolve(), args.python.resolve(), dry_run=args.dry_run)
    except (RuntimeError, OSError) as exc:
        print(str(exc), file=sys.stderr)
        return 1
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
