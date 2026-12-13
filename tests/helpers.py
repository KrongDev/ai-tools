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

DESIGN_HEAD = ("# 설계 — {id}\n\n## 배경과 목적\n\n요청.\n\n## 범위\n\n- 포함: 기능\n"
               "- 범위 밖: 없음\n\n## 현재 코드\n\n없음.\n\n## 변경 방식\n\n추가.\n\n"
               "## 기능 단위\n\n")


def design_text(item_id, units):
    body = "".join(f"### {u} — {u} 이름\n\n- 동작: {u} 동작\n- AC-1: {u} 기준\n"
                   f"- 테스트: 단위\n\n" for u in units)
    return (DESIGN_HEAD.format(id=item_id) + body
            + "## 위험과 대응\n\n없음.\n\n## 열린 질문\n\n없음.\n")


def plan_text(item_id, units, batches=None):
    batches = batches or [[u] for u in units]
    lines = "".join(f"- {i}: {', '.join(b)}\n" for i, b in enumerate(batches, 1))
    sections = "".join(f"### {u} — {u} 이름\n\n- 파일: src/{u}.txt\n\n" for u in units)
    return (f"# 구현 계획 — {item_id}\n\n## 실행 배치\n\n{lines}\n"
            f"## 단위별 계획\n\n{sections}")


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
                              capture_output=True, text=True, encoding="utf-8")
        return done.stdout.strip()

    def write(self, rel, text, cwd=None):
        path = Path(cwd or self.repo) / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        with open(str(path), "w", encoding="utf-8", newline="\n") as handle:
            handle.write(text)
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

    def record_bytes(self, item_id="W001"):
        """state.json and ledger.md of an item as bytes (None for a missing file)."""
        folder = self.item_dir(item_id)
        return tuple((folder / name).read_bytes() if (folder / name).is_file() else None
                     for name in ("state.json", "ledger.md"))

    def assert_refused(self, args, code, text, item_id="W001", repo=None):
        """The command exits `code` with `text` on stderr and leaves the item's
        state.json and ledger.md byte-identical."""
        before = self.record_bytes(item_id)
        got, out, err = self.cli(*args, repo=repo)
        self.assertEqual(got, code, "%s: %s" % (" ".join(args), err))
        self.assertIn(text, err)
        self.assertEqual(self.record_bytes(item_id), before, " ".join(args))
        return out, err

    def ready_item(self, units=("U1",), batches=None, title="작업", repo=None):
        """Card + project space + approved design + checked plan."""
        item_id = self.cli("item", "new", "--title", title)[1].split()[-1]
        code, _, err = self.cli("item", "init", item_id, "--base-branch", "main", repo=repo)
        assert code == 0, err
        base = f".geon-kit/items/{item_id}"
        self.write(f"{base}/design.md", design_text(item_id, list(units)))
        self.write(f"{base}/plan.md", plan_text(item_id, list(units), batches))
        for args in (("design", "check", item_id), ("design", "approve", item_id),
                     ("plan", "check", item_id)):
            code, _, err = self.cli(*args, repo=repo)
            assert code == 0, err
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

    def profile(self, **over):
        from geon_kit import mdfront, paths
        meta = {"name": "practice", "base_branch": "main", "protected_branches": "main,master",
                "branch_pattern": "feature/{slug}",
                "commit_convention": "Conventional Commits, 한국어 설명",
                "check.format": "", "check.lint": "", "check.build": "", "check.test": "true",
                "check.integration": "", "conventions": ""}
        for key, value in over.items():
            meta[key.replace("check_", "check.") if key.startswith("check_") else key] = value
        space = paths.project_space(self.repo, create=True)
        mdfront.write(space / "profile.md", meta, "# 프로젝트 프로필\n")
