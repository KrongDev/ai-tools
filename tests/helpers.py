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
