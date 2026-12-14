"""Read-only MCP smoke check. Never sends SMS, exports files, or touches phone UI."""

import argparse
import json
import os
from pathlib import Path
import queue
import subprocess
import sys
import threading
import time
import tomllib


class JsonLinesClient:
    def __init__(self, command, env=None, cwd=None):
        self.proc = subprocess.Popen(
            command, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
            text=True, encoding="utf-8", env=env, cwd=cwd,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        self.messages = queue.Queue()
        self.errors = []
        self.sequence = 0
        threading.Thread(target=self._read, daemon=True).start()
        threading.Thread(target=self._stderr, daemon=True).start()

    def _read(self):
        for line in self.proc.stdout:
            try:
                self.messages.put(json.loads(line))
            except ValueError:
                self.messages.put({"error": {"message": "Non-JSON stdout from server"}})
        self.messages.put(None)

    def _stderr(self):
        for line in self.proc.stderr:
            self.errors.append(line)
            self.errors = self.errors[-20:]

    def notify(self, method, params):
        self.proc.stdin.write(json.dumps({"jsonrpc": "2.0", "method": method, "params": params}) + "\n")
        self.proc.stdin.flush()

    def request(self, method, params, timeout=45):
        self.sequence += 1
        rid = self.sequence
        self.proc.stdin.write(json.dumps({"jsonrpc": "2.0", "id": rid, "method": method, "params": params}) + "\n")
        self.proc.stdin.flush()
        deadline = time.monotonic() + timeout
        while True:
            try:
                message = self.messages.get(timeout=max(0.01, deadline - time.monotonic()))
            except queue.Empty:
                raise RuntimeError(f"{method}: response timeout") from None
            if message is None:
                raise RuntimeError(f"{method}: server exited before response")
            if message.get("id") == rid:
                if "error" in message:
                    raise RuntimeError(f"{method}: JSON-RPC error (details suppressed for privacy)")
                return message["result"]
            if time.monotonic() >= deadline:
                raise RuntimeError(f"{method}: response timeout")

    def close(self):
        try:
            self.proc.stdin.close()
            self.proc.wait(timeout=10)
        except (OSError, subprocess.TimeoutExpired):
            self.proc.terminate()
            try:
                self.proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                self.proc.kill()
                self.proc.wait(timeout=5)
        finally:
            self.proc.stdout.close()
            self.proc.stderr.close()


def verify(codex_dir):
    data = tomllib.loads((Path(codex_dir) / "config.toml").read_text(encoding="utf-8-sig"))
    server = data.get("mcp_servers", {}).get("phonelink")
    if server is None:
        raise RuntimeError("phonelink is not registered in Codex")
    if not server.get("enabled", True):
        raise RuntimeError("phonelink is disabled")
    if server.get("default_tools_approval_mode") != "writes":
        raise RuntimeError("Expected write-tool approval policy is missing")
    for name in ("send_message", "delete_photo"):
        if server.get("tools", {}).get(name, {}).get("approval_mode") != "prompt":
            raise RuntimeError(f"Expected approval policy is missing for {name}")
    env = {**os.environ, **server.get("env", {})}
    client = JsonLinesClient([server["command"], *server.get("args", [])], env, server.get("cwd"))
    try:
        info = client.request("initialize", {
            "protocolVersion": "2025-06-18", "capabilities": {},
            "clientInfo": {"name": "codex-phonelink-readonly-check", "version": "1.0.0"},
        })
        client.notify("notifications/initialized", {})
        tools = client.request("tools/list", {})["tools"]
        names = {tool["name"] for tool in tools}
        expected = {"phone_status", "list_conversations", "read_conversation", "recent_messages",
                    "search_messages", "list_notifications", "photo_summary", "list_photos", "get_photo",
                    "get_attachment", "export_photos", "fetch_photo", "send_message", "delete_photo"}
        if names != expected:
            raise RuntimeError("Phone Link tool catalog differs from the expected 14 tools")
        readonly = {tool["name"] for tool in tools if tool.get("annotations", {}).get("readOnlyHint") is True}
        client.request("ping", {})
        checks = []
        # Results stay in memory; never print SMS text, contact names, photo names, or notification content.
        for name, arguments in (
            ("phone_status", {}), ("photo_summary", {"group_by": "month"}),
            ("list_photos", {"limit": 1}), ("list_conversations", {"limit": 1}),
            ("recent_messages", {"days": 1, "limit": 1}), ("list_notifications", {"limit": 1}),
        ):
            if name not in readonly:
                raise RuntimeError(f"Refusing non-read-only tool in smoke check: {name}")
            result = client.request("tools/call", {"name": name, "arguments": arguments})
            if result.get("isError") or not result.get("content"):
                raise RuntimeError(f"{name}: read-only tool check failed (private output suppressed)")
            checks.append({"tool": name, "ok": True})
        return {"server": info["serverInfo"], "protocol": info["protocolVersion"],
                "tool_count": len(tools), "readonly_checks": checks,
                "write_tools_executed": False, "private_content_printed": False}
    finally:
        client.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--codex-home", type=Path, default=Path(os.environ.get("CODEX_HOME") or Path.home() / ".codex"))
    args = parser.parse_args()
    try:
        print(json.dumps(verify(args.codex_home), ensure_ascii=False, indent=2))
    except (RuntimeError, OSError, ValueError, KeyError) as exc:
        print(str(exc), file=sys.stderr)
        sys.exit(1)
