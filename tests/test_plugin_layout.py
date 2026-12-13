import json
import subprocess
import sys
import unittest

from helpers import PLUGIN, ROOT
import geon_kit


class LayoutTest(unittest.TestCase):
    def test_manifests(self):
        market = json.loads((ROOT / ".claude-plugin" / "marketplace.json").read_text())
        self.assertEqual(market["name"], "geon-tools")
        self.assertEqual(market["plugins"][0]["name"], "geon-kit")
        self.assertEqual(market["plugins"][0]["source"], "./plugins/geon-kit")
        plugin = json.loads((PLUGIN / ".claude-plugin" / "plugin.json").read_text())
        self.assertEqual(plugin["name"], "geon-kit")
        self.assertEqual(plugin["version"], geon_kit.__version__)

    def test_launcher_prints_version(self):
        done = subprocess.run([sys.executable, str(PLUGIN / "bin" / "geon-kit"), "--version"],
                              capture_output=True, text=True)
        self.assertEqual(done.stdout.strip(), "geon-kit 0.3.0")

    def test_hooks_manifest(self):
        hooks = json.loads((PLUGIN / "hooks" / "hooks.json").read_text())["hooks"]
        self.assertEqual(hooks["SessionStart"][0]["matcher"], "startup|resume|clear|compact")
        self.assertEqual(hooks["PreToolUse"][0]["matcher"], "Bash")
        writes = [entry for entry in hooks["PreToolUse"]
                  if entry["matcher"] == "Write|Edit|MultiEdit|NotebookEdit"]
        self.assertEqual(len(writes), 1)
        self.assertIn("${CLAUDE_PLUGIN_ROOT}/hooks/pre-write", json.dumps(writes))
        powershell = [entry for entry in hooks["PreToolUse"] if entry["matcher"] == "PowerShell"]
        self.assertEqual(len(powershell), 1)
        self.assertIn("${CLAUDE_PLUGIN_ROOT}/hooks/pre-powershell", json.dumps(powershell))
        commands = json.dumps(hooks)
        self.assertIn("${CLAUDE_PLUGIN_ROOT}/hooks/run", commands)
        self.assertIn("${CLAUDE_PLUGIN_ROOT}/hooks/pre-bash", commands)
        self.assertIn("${CLAUDE_PLUGIN_ROOT}/hooks/pre-write", commands)

    def test_text_files_are_lf_in_every_checkout(self):
        """The hooks are sh scripts: a CRLF checkout (Git for Windows) would break them."""
        self.assertIn("* text=auto eol=lf", (ROOT / ".gitattributes").read_text(encoding="utf-8"))
        for name in ("run", "pre-bash", "pre-write", "pre-powershell"):
            self.assertNotIn(b"\r\n", (PLUGIN / "hooks" / name).read_bytes(), name)

    def test_every_skill_follows_the_form(self):
        from geon_kit import mdfront
        skills = sorted((PLUGIN / "skills").glob("*/SKILL.md"))
        self.assertTrue(skills)
        for skill in skills:
            meta, _ = mdfront.read(skill)
            self.assertEqual(meta["name"], skill.parent.name)
            self.assertTrue(meta["description"].startswith("Use when"), skill)
            self.assertLess(skill.stat().st_size, 20000, skill)

    def test_order_skill_covers_the_command_contract(self):
        order = PLUGIN / "skills" / "order"
        skill = (order / "SKILL.md").read_text(encoding="utf-8")
        names = ["prepare", "design", "execute", "parallel", "blocked", "report"]
        texts = [skill]
        for name in names:
            self.assertIn(f"references/{name}.md", skill)
            texts.append((order / "references" / f"{name}.md").read_text(encoding="utf-8"))
        everything = "\n".join(texts)
        for command in ["profile check", "item init", "baseline run", "design check",
                        "design approve", "plan check", "unit start", "unit brief",
                        "unit submit", "unit verdict", "unit fixed", "unit commit",
                        "unit integrate", "unit add", "unit unblock", "unit park",
                        "unit discard", "error find", "error new", "error recur",
                        "waiver add", "item summary", "item report-check", "resume-info",
                        "geon-kit:implementer", "geon-kit:qa", "geon-kit:fixer"]:
            self.assertIn(command, everything, command)
        self.assertIn("${CLAUDE_PLUGIN_ROOT}/bin/geon-kit", skill)
        self.assertIn("--worktree", everything)

    def test_tasks_and_resume_skills(self):
        tasks = (PLUGIN / "skills" / "tasks" / "SKILL.md").read_text(encoding="utf-8")
        for needle in ["item list", "item new", "item show", "item status",
                       "${CLAUDE_PLUGIN_ROOT}/bin/geon-kit"]:
            self.assertIn(needle, tasks, needle)
        resume = (PLUGIN / "skills" / "resume" / "SKILL.md").read_text(encoding="utf-8")
        for needle in ["resume-info", "ledger.md", "next:", "git log"]:
            self.assertIn(needle, resume, needle)

    def test_readme_explains_install_and_old_hooks(self):
        text = (ROOT / "README.md").read_text(encoding="utf-8")
        for needle in ["geon-kit@geon-tools", "/geon-kit:order", "/geon-kit:tasks",
                       "/geon-kit:resume", "GEON_KIT_HOME", "git_commit.sh"]:
            self.assertIn(needle, text, needle)
