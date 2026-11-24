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
