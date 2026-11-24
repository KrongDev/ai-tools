import io
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PLUGIN = ROOT / "plugins" / "geon-kit"
sys.path.insert(0, str(PLUGIN / "lib"))


class KitCase(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="geon-kit-test-")).resolve()
        self.addCleanup(shutil.rmtree, str(self.tmp), True)
        self.home = self.tmp / "home"
        self.home.mkdir()
        self.repo = self.tmp / "repo 한글"
        self.repo.mkdir()
        os.environ["GEON_KIT_NOW"] = "2026-11-24T10:00:00"
        self.addCleanup(os.environ.pop, "GEON_KIT_NOW", None)
        self.git("init", "-q", "-b", "main")
        self.git("config", "user.name", "tester")
        self.git("config", "user.email", "tester@example.com")
        self.git("config", "commit.gpgsign", "false")
        self.write("README.md", "# practice\n")
        self.git("add", "-A")
        self.git("commit", "-q", "-m", "init")
        self.git("switch", "-q", "-c", "work")

    def git(self, *args, cwd=None):
        done = subprocess.run(["git", *args], cwd=str(cwd or self.repo), check=True,
                              capture_output=True, text=True)
        return done.stdout.strip()

    def write(self, rel, text, cwd=None):
        path = Path(cwd or self.repo) / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
        return path

    def cli(self, *args, repo=None, stdin=None):
        from geon_kit.cli import main
        out, err = io.StringIO(), io.StringIO()
        old_stdin = sys.stdin
        if stdin is not None:
            sys.stdin = io.StringIO(stdin)
        try:
            with redirect_stdout(out), redirect_stderr(err):
                code = main(["--home", str(self.home), "--repo", str(repo or self.repo), *args])
        finally:
            sys.stdin = old_stdin
        return code, out.getvalue(), err.getvalue()

    def item_dir(self, item_id="W001"):
        return self.repo / ".geon-kit" / "items" / item_id

    def ready_item(self, units=("U1",), title="작업"):
        """Card + project space + registered units, ready for `unit start`."""
        from geon_kit import state
        item_id = self.cli("item", "new", "--title", title)[1].split()[-1]
        code, _, err = self.cli("item", "init", item_id, "--base-branch", "main")
        assert code == 0, err
        state.register_units(self.item_dir(item_id), [(u, f"{u} 이름") for u in units])
        return item_id

    def to_in_qa(self, item_id, unit, change=("src/a.txt", "one\n")):
        code, _, err = self.cli("unit", "start", item_id, unit)
        assert code == 0, err
        self.write(*change)
        self.write(f".geon-kit/items/{item_id}/units/{unit}/impl.md", "# 구현 보고\n")
        code, _, err = self.cli("unit", "submit", item_id, unit)
        assert code == 0, err

    def verdict(self, item_id, unit, result):
        from geon_kit import state
        attempt = state.load(self.item_dir(item_id))["units"][unit]["qa_attempts"] + 1
        qa = self.item_dir(item_id) / "units" / unit / "qa.md"
        qa.parent.mkdir(parents=True, exist_ok=True)
        with qa.open("a", encoding="utf-8") as handle:
            handle.write(f"## Attempt {attempt} — 2026-11-24 — {result}\n")
        fp = self.cli("unit", "fingerprint", item_id, unit)[1].split()[-1]
        return self.cli("unit", "verdict", item_id, unit, result, "--fingerprint", fp)

    def pass_unit(self, item_id, unit, change=("src/a.txt", "one\n")):
        self.to_in_qa(item_id, unit, change)
        code, _, err = self.verdict(item_id, unit, "PASS")
        assert code == 0, err
