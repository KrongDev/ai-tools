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
        self.assertEqual(done.stdout.strip(), "geon-kit 0.1.0")

    def test_hooks_manifest(self):
        hooks = json.loads((PLUGIN / "hooks" / "hooks.json").read_text())["hooks"]
        self.assertEqual(hooks["SessionStart"][0]["matcher"], "startup|resume|clear|compact")
        self.assertEqual(hooks["PreToolUse"][0]["matcher"], "Bash")
        commands = json.dumps(hooks)
        self.assertIn("${CLAUDE_PLUGIN_ROOT}/bin/geon-kit", commands)
        self.assertIn("${CLAUDE_PLUGIN_ROOT}/hooks/pre-bash", commands)

    def test_every_skill_follows_the_form(self):
        from geon_kit import mdfront
        skills = sorted((PLUGIN / "skills").glob("*/SKILL.md"))
        self.assertTrue(skills)
        for skill in skills:
            meta, _ = mdfront.read(skill)
            self.assertEqual(meta["name"], skill.parent.name)
            self.assertTrue(meta["description"].startswith("Use when"), skill)
            self.assertLess(skill.stat().st_size, 20000, skill)
