"""Installation regression checks; only temporary files are changed."""

import importlib
import importlib.util
from pathlib import Path
import tempfile
import sys
import tomllib
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))


class CodexInstallTests(unittest.TestCase):
    def setUp(self):
        self.assertIsNotNone(
            importlib.util.find_spec("register_codex"),
            "Codex installer is not implemented",
        )
        self.installer = importlib.import_module("register_codex")
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        root = Path(self.temp.name)
        self.codex = root / "codex"
        self.codex.mkdir()
        self.source = root / "source"
        self.source.mkdir()
        (self.source / "phonelink_mcp.py").write_text("# existing server\n", encoding="utf-8")
        skill = self.source / "codex-skill" / "phonelink"
        skill.mkdir(parents=True)
        (skill / "SKILL.md").write_text("---\nname: phonelink\n---\n휴대폰\n", encoding="utf-8")
        self.python = Path(__import__("sys").executable)
        self.original = 'model_reasoning_effort = "max"\napproval_policy = "never"\n\n[mcp_servers.other]\ncommand = "other.exe"\n'
        (self.codex / "config.toml").write_text(self.original, encoding="utf-8")
        (self.codex / "AGENTS.md").write_text("# Existing instructions\n기존 지침\n", encoding="utf-8")

    def install(self, **kwargs):
        return self.installer.install(self.codex, self.python, self.source, **kwargs)

    def test_preserves_existing_configuration_and_routes(self):
        self.install()
        text = (self.codex / "config.toml").read_text(encoding="utf-8")
        self.assertTrue(text.startswith(self.original))
        data = tomllib.loads(text)
        self.assertEqual(data["mcp_servers"]["other"], {"command": "other.exe"})
        self.assertEqual(data["approval_policy"], "never")
        self.assertEqual(data["model_reasoning_effort"], "max")
        self.assertIn("기존 지침", (self.codex / "AGENTS.md").read_text(encoding="utf-8"))

    def test_registers_stdio_and_safe_write_policies(self):
        self.install()
        data = tomllib.loads((self.codex / "config.toml").read_text(encoding="utf-8"))
        server = data["mcp_servers"]["phonelink"]
        self.assertEqual(server["command"], str(self.python))
        self.assertEqual(server["args"], ["-X", "utf8", str(self.source / "phonelink_mcp.py")])
        self.assertEqual(server["env"]["PYTHONUTF8"], "1")
        self.assertGreaterEqual(server["tool_timeout_sec"], 180)
        self.assertEqual(server["default_tools_approval_mode"], "writes")
        for name in ("send_message", "delete_photo"):
            self.assertEqual(server["tools"][name]["approval_mode"], "prompt")

    def test_repeat_install_is_noop_and_does_not_duplicate_route(self):
        self.install()
        before = {p: p.read_bytes() for p in self.codex.rglob("*") if p.is_file()}
        result = self.install()
        after = {p: p.read_bytes() for p in self.codex.rglob("*") if p.is_file()}
        self.assertEqual(before, after)
        self.assertEqual(result["changed"], [])
        agents = (self.codex / "AGENTS.md").read_text(encoding="utf-8")
        self.assertEqual(agents.count("<!-- BEGIN CODEX PHONELINK -->"), 1)

    def test_backups_preserve_exact_original_bytes(self):
        originals = {"config.toml": (self.codex / "config.toml").read_bytes(),
                     "AGENTS.md": (self.codex / "AGENTS.md").read_bytes()}
        result = self.install()
        self.assertEqual(len(result["backups"]), 2)
        for backup in result["backups"]:
            path = Path(backup)
            name = "config.toml" if path.name.startswith("config.toml.") else "AGENTS.md"
            self.assertEqual(path.read_bytes(), originals[name])

    def test_conflicting_server_refuses_without_any_change(self):
        path = self.codex / "config.toml"
        path.write_text(self.original + '\n[mcp_servers.phonelink]\ncommand = "different.exe"\n', encoding="utf-8")
        before = {p: p.read_bytes() for p in self.codex.rglob("*") if p.is_file()}
        with self.assertRaisesRegex(RuntimeError, "phonelink"):
            self.install()
        after = {p: p.read_bytes() for p in self.codex.rglob("*") if p.is_file()}
        self.assertEqual(before, after)

    def test_dry_run_changes_nothing(self):
        before = {p: p.read_bytes() for p in self.codex.rglob("*") if p.is_file()}
        result = self.install(dry_run=True)
        after = {p: p.read_bytes() for p in self.codex.rglob("*") if p.is_file()}
        self.assertEqual(before, after)
        self.assertEqual(len(result["changed"]), 3)

    def test_copies_utf8_skill_exactly_and_never_changes_server(self):
        server = self.source / "phonelink_mcp.py"
        original_server = server.read_bytes()
        self.install()
        installed = self.codex / "skills" / "phonelink" / "SKILL.md"
        self.assertEqual(installed.read_bytes(), (self.source / "codex-skill" / "phonelink" / "SKILL.md").read_bytes())
        self.assertEqual(server.read_bytes(), original_server)


if __name__ == "__main__":
    unittest.main()
