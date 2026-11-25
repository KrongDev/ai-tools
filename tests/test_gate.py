import json
import os
import shutil
import subprocess

from helpers import KitCase
from geon_kit import GeonKitError, gate, state

REWRITING_HOOK = ("#!/bin/sh\n"
                  "for f in $(git diff --cached --name-only --diff-filter=ACM | grep '\\.txt$'); do\n"
                  "  echo formatted >> \"$f\"; git add \"$f\"\n"
                  "done\n")
REPORT = ("# 보고 — W001 작업\n결과: 완료\n\n## 한 일\n\n## 해결한 문제\n\n## 검증 근거\n\n"
          "## 남은 이슈와 위험\n\n## 대응 방안\n\n## 진행 중 내린 결정\n\n## 다음\n")


class GateTest(KitCase):
    def test_commit_makes_exactly_one_commit_of_the_unit(self):
        item = self.ready_item()
        self.pass_unit(item, "U1")
        code, out, _ = self.cli("unit", "commit", item, "U1", "-m", "feat: 첫 단위")
        self.assertEqual(code, 0)
        self.assertEqual(self.git("rev-list", "--count", "HEAD"), "2")
        self.assertEqual(self.git("log", "-1", "--format=%s"), "feat: 첫 단위")
        self.assertEqual(self.git("show", "--name-only", "--format=", "HEAD"), "src/a.txt")
        unit = state.load(self.item_dir())["units"]["U1"]
        self.assertEqual((unit["status"], unit["commit"]),
                         ("COMMITTED", self.git("rev-parse", "HEAD")))
        self.assertIn(f"commit: {unit['commit']}", out)

    def test_commit_refused_before_pass_and_after_change(self):
        item = self.ready_item()
        self.to_in_qa(item, "U1")
        code, _, err = self.cli("unit", "commit", item, "U1", "-m", "x")
        self.assertEqual(code, 1)
        self.assertIn("U1 is IN_QA, not PASSED", err)
        self.verdict(item, "U1", "PASS")
        self.write("src/a.txt", "PASS 뒤에 바뀜\n")
        code, _, err = self.cli("unit", "commit", item, "U1", "-m", "x")
        self.assertEqual(code, 1)
        self.assertIn("content changed after PASS", err)
        self.assertEqual(self.git("rev-list", "--count", "HEAD"), "1")

    def test_blocking_unit_per_work_tree_and_parking(self):
        item = self.ready_item()
        self.assertIsNone(gate.blocking_unit(self.repo))
        self.to_in_qa(item, "U1")
        self.assertEqual(gate.blocking_unit(self.repo), (item, "U1", "IN_QA"))
        other = self.tmp / "wt 다른"
        self.git("worktree", "add", "-q", "-b", "other", str(other))
        self.assertIsNone(gate.blocking_unit(other))
        self.assertIsNone(gate.blocking_unit(self.home))
        self.cli("unit", "block", item, "U1", "--reason", "r")
        self.assertEqual(gate.blocking_unit(self.repo), (item, "U1", "BLOCKED"))
        self.assertEqual(self.cli("unit", "park", item, "U1")[0], 0)
        self.assertEqual(self.git("status", "--porcelain"), "")
        self.assertIsNone(gate.blocking_unit(self.repo))
        self.assertEqual(self.cli("unit", "unpark", item, "U1")[0], 0)
        self.assertEqual((self.repo / "src" / "a.txt").read_text(), "one\n")
        self.assertEqual(self.git("stash", "list"), "")

    def test_session_in_linked_worktree_gates_only_that_tree(self):
        wt = self.tmp / "hide wt"
        self.git("worktree", "add", "-q", "-b", "feature/x", str(wt))
        item = self.ready_item(repo=wt)
        self.assertEqual(self.cli("unit", "start", item, "U1", repo=wt)[0], 0)
        self.assertEqual(state.load(self.item_dir())["units"]["U1"]["location"], str(wt))
        self.assertEqual(gate.blocking_unit(wt), (item, "U1", "IMPLEMENTING"))
        self.assertIsNone(gate.blocking_unit(self.repo))

    def test_worktree_unit_starts_from_work_branch_and_integrates(self):
        item = self.ready_item(units=("U1", "U2"), batches=[["U1", "U2"]])
        code, out, _ = self.cli("unit", "start", item, "U2", "--worktree")
        wt = self.repo / ".geon-kit" / "worktrees" / f"{item}-U2"
        self.assertEqual(code, 0)
        self.assertIn(f"location: {wt}", out)
        self.assertEqual(self.git("rev-parse", "HEAD", cwd=wt), self.git("rev-parse", "work"))
        self.assertEqual(self.git("branch", "--show-current", cwd=wt), f"geon-kit/{item}-U2")
        self.write("src/b.txt", "two\n", cwd=wt)
        self.write(f".geon-kit/items/{item}/units/U2/impl.md", "# 구현 보고\n")
        self.assertEqual(self.cli("unit", "submit", item, "U2")[0], 0)
        self.assertEqual(self.verdict(item, "U2", "PASS")[0], 0)
        self.assertEqual(self.cli("unit", "commit", item, "U2", "-m", "feat: 둘째")[0], 0)
        self.assertEqual(self.cli("unit", "integrate", item, "U2")[0], 0)
        self.assertEqual(self.git("log", "-1", "--format=%s"), "feat: 둘째")
        self.assertEqual((self.repo / "src" / "b.txt").read_text(), "two\n")
        self.assertFalse(wt.exists())
        self.assertEqual(self.git("branch", "--list", f"geon-kit/{item}-U2"), "")
        self.assertEqual(state.load(self.item_dir())["units"]["U2"]["integrated"],
                         self.git("rev-parse", "HEAD"))

    def test_integrate_refuses_dirty_work_tree(self):
        item = self.ready_item()
        self.cli("unit", "start", item, "U1", "--worktree")
        wt = self.repo / ".geon-kit" / "worktrees" / f"{item}-U1"
        self.write("src/b.txt", "two\n", cwd=wt)
        self.write(f".geon-kit/items/{item}/units/U1/impl.md", "# 구현 보고\n")
        self.cli("unit", "submit", item, "U1")
        self.verdict(item, "U1", "PASS")
        self.cli("unit", "commit", item, "U1", "-m", "feat: x")
        self.write("stray.txt", "x")
        code, _, err = self.cli("unit", "integrate", item, "U1")
        self.assertEqual(code, 3)
        self.assertIn("work branch tree is dirty", err)

    def test_integrate_superseded_by_another_unit(self):
        item = self.ready_item(units=("U1", "U2"), batches=[["U1", "U2"]])
        self.cli("unit", "start", item, "U1", "--worktree")
        wt = self.repo / ".geon-kit" / "worktrees" / f"{item}-U1"
        self.write("src/b.txt", "two\n", cwd=wt)
        self.write(f".geon-kit/items/{item}/units/U1/impl.md", "# 구현 보고\n")
        self.cli("unit", "submit", item, "U1")
        self.verdict(item, "U1", "PASS")
        self.cli("unit", "commit", item, "U1", "-m", "feat: 하나")
        code, _, err = self.cli("unit", "integrate", item, "U1", "--superseded-by", "U2")
        self.assertEqual(code, 1)
        self.assertIn("U2 is not committed", err)
        self.pass_unit(item, "U2")
        self.cli("unit", "commit", item, "U2", "-m", "feat: 둘")
        self.assertEqual(self.cli("unit", "integrate", item, "U1",
                                  "--superseded-by", "U2")[0], 0)
        units = state.load(self.item_dir())["units"]
        self.assertEqual(units["U1"]["integrated"], units["U2"]["commit"])
        self.assertFalse(wt.exists())

    def test_discard_needs_yes_and_resets_unit(self):
        item = self.ready_item()
        self.to_in_qa(item, "U1")
        self.cli("unit", "block", item, "U1", "--reason", "r")
        code, _, err = self.cli("unit", "discard", item, "U1")
        self.assertEqual(code, 1)
        self.assertIn("pass --yes after the user agrees", err)
        self.assertEqual(self.cli("unit", "discard", item, "U1", "--yes")[0], 0)
        self.assertEqual(self.git("status", "--porcelain"), "")
        unit = state.load(self.item_dir())["units"]["U1"]
        self.assertEqual((unit["status"], unit["fix_rounds"], unit["qa_attempts"]),
                         ("TODO", 0, 0))

    def test_worktree_start_refuses_existing_path_and_branch(self):
        item = self.ready_item(units=("U1", "U2"), batches=[["U1", "U2"]])
        wt = self.repo / ".geon-kit" / "worktrees" / f"{item}-U1"
        wt.mkdir(parents=True)
        code, _, err = self.cli("unit", "start", item, "U1", "--worktree")
        self.assertEqual(code, 1)
        self.assertIn(f"worktree already exists: {wt}", err)
        wt.rmdir()
        self.git("branch", f"geon-kit/{item}-U1")
        code, _, err = self.cli("unit", "start", item, "U1", "--worktree")
        self.assertEqual(code, 1)
        self.assertIn(f"branch already exists: geon-kit/{item}-U1", err)
        self.assertEqual(state.load(self.item_dir())["units"]["U1"]["status"], "TODO")

    def test_park_with_nothing_refuses(self):
        item = self.ready_item()
        self.to_in_qa(item, "U1", change=("README.md", "# practice\n"))
        self.cli("unit", "block", item, "U1", "--reason", "r")
        code, _, err = self.cli("unit", "park", item, "U1")
        self.assertEqual(code, 1)
        self.assertIn("nothing to park", err)

    def test_discard_refuses_foreign_location(self):
        item = self.ready_item()
        self.to_in_qa(item, "U1")
        self.cli("unit", "block", item, "U1", "--reason", "r")
        foreign = self.tmp / "other repo"
        foreign.mkdir()
        self.git("init", "-q", cwd=foreign)
        self.write("keep.txt", "x", cwd=foreign)
        data = state.load(self.item_dir())
        data["units"]["U1"]["location"] = str(foreign)
        state.save(self.item_dir(), data)
        code, _, err = self.cli("unit", "discard", item, "U1", "--yes")
        self.assertEqual(code, 1)
        self.assertTrue((foreign / "keep.txt").exists())
        self.assertTrue((self.repo / "src" / "a.txt").exists())
        self.assertEqual(state.load(self.item_dir())["units"]["U1"]["status"], "BLOCKED")

    def test_discard_worktree_unit_removes_only_its_own(self):
        item = self.ready_item()
        self.cli("unit", "start", item, "U1", "--worktree")
        wt = self.repo / ".geon-kit" / "worktrees" / f"{item}-U1"
        self.write("src/b.txt", "two\n", cwd=wt)
        self.write(f".geon-kit/items/{item}/units/U1/impl.md", "# 구현 보고\n")
        self.cli("unit", "submit", item, "U1")
        self.cli("unit", "block", item, "U1", "--reason", "r")
        self.assertEqual(self.cli("unit", "discard", item, "U1", "--yes")[0], 0)
        self.assertFalse(wt.exists())
        self.assertEqual(self.git("branch", "--list", f"geon-kit/{item}-U1"), "")
        self.assertEqual(state.load(self.item_dir())["units"]["U1"]["status"], "TODO")


    def _committed_worktree_unit(self, item, unit):
        self.cli("unit", "start", item, unit, "--worktree")
        wt = self.repo / ".geon-kit" / "worktrees" / f"{item}-{unit}"
        self.write("src/b.txt", "two\n", cwd=wt)
        self.write(f".geon-kit/items/{item}/units/{unit}/impl.md", "# 구현 보고\n")
        self.cli("unit", "submit", item, unit)
        self.verdict(item, unit, "PASS")
        self.cli("unit", "commit", item, unit, "-m", "feat: x")
        return wt

    def test_superseded_by_itself_refused(self):
        item = self.ready_item()
        wt = self._committed_worktree_unit(item, "U1")
        code, _, err = self.cli("unit", "integrate", item, "U1", "--superseded-by", "U1")
        self.assertEqual(code, 1)
        self.assertIn("U1 cannot supersede itself", err)
        self.assertTrue(wt.exists())
        self.assertNotEqual(self.git("branch", "--list", f"geon-kit/{item}-U1"), "")
        self.assertIsNone(state.load(self.item_dir())["units"]["U1"]["integrated"])

    def test_superseded_by_unintegrated_worktree_unit_refused(self):
        item = self.ready_item(units=("U1", "U2"), batches=[["U1", "U2"]])
        wt = self._committed_worktree_unit(item, "U1")
        self.cli("unit", "start", item, "U2", "--worktree")
        wt2 = self.repo / ".geon-kit" / "worktrees" / f"{item}-U2"
        self.write("src/c.txt", "three\n", cwd=wt2)
        self.write(f".geon-kit/items/{item}/units/U2/impl.md", "# 구현 보고\n")
        self.cli("unit", "submit", item, "U2")
        self.verdict(item, "U2", "PASS")
        self.cli("unit", "commit", item, "U2", "-m", "feat: y")
        code, _, err = self.cli("unit", "integrate", item, "U1", "--superseded-by", "U2")
        self.assertEqual(code, 1)
        self.assertIn("U2's commit is not on the work branch", err)
        self.assertTrue(wt.exists() and wt2.exists())
        self.assertNotEqual(self.git("branch", "--list", f"geon-kit/{item}-U1"), "")
        self.assertIsNone(state.load(self.item_dir())["units"]["U1"]["integrated"])

    def test_commit_failure_leaves_unit_passed(self):
        item = self.ready_item()
        self.pass_unit(item, "U1")
        hook = self.repo / ".git" / "hooks" / "pre-commit"
        hook.write_text("#!/bin/sh\necho hook says no >&2\nexit 1\n")
        hook.chmod(0o755)
        code, _, err = self.cli("unit", "commit", item, "U1", "-m", "x")
        self.assertEqual(code, 1)
        self.assertIn("hook says no", err)
        self.assertEqual(state.load(self.item_dir())["units"]["U1"]["status"], "PASSED")
        self.assertEqual(self.git("rev-list", "--count", "HEAD"), "1")

    def test_conflicted_unit_is_carried_by_an_extra_unit(self):
        item = self.ready_item(units=("U1", "U2"), batches=[["U1", "U2"]])
        trees = {}
        for unit, text in (("U1", "하나\n"), ("U2", "둘\n")):
            self.cli("unit", "start", item, unit, "--worktree")
            trees[unit] = self.repo / ".geon-kit" / "worktrees" / f"{item}-{unit}"
            self.write("src/a.txt", text, cwd=trees[unit])
            self.write(f".geon-kit/items/{item}/units/{unit}/impl.md", "# 구현 보고\n")
            self.cli("unit", "submit", item, unit)
            self.verdict(item, unit, "PASS")
            self.cli("unit", "commit", item, unit, "-m", f"feat: {unit}")
        self.assertEqual(self.cli("unit", "integrate", item, "U1")[0], 0)
        code, _, err = self.cli("unit", "integrate", item, "U2")
        self.assertEqual(code, 3)
        self.assertIn("cherry-pick conflict for U2", err)
        note = self.write("conflict-U2.md", "U2 충돌\n", cwd=self.tmp)
        self.assert_refused(("unit", "add", item, "--title", "x", "--note-file", str(note),
                             "--resolves", "U1"), 1, "U1 is not a committed worktree unit")
        self.assert_refused(("unit", "add", item, "--title", "x", "--note-file", str(note),
                             "--resolves", "U9"), 1, "unknown unit: U9")
        code, out, _ = self.cli("unit", "add", item, "--title", "U2 충돌 해결",
                                "--note-file", str(note), "--resolves", "U2")
        self.assertEqual((code, out.strip()), (0, "unit: U3"))
        self.assertEqual(state.load(self.item_dir())["units"]["U3"]["resolves"], "U2")
        self.assertIn("U3 added (integration fix, resolves U2)",
                      (self.item_dir() / "ledger.md").read_text(encoding="utf-8"))
        out = self.cli("resume-info", item)[1]
        self.assertIn("next: U2 integrate\n", out)
        self.assertIn("next: U3 start", out)
        code, _, err = self.cli("unit", "start", item, "U3")
        self.assertEqual(code, 0, err)
        self.assertEqual(state.load(self.item_dir())["units"]["U3"]["status"], "FIXING")
        u2_commit = state.load(self.item_dir())["units"]["U2"]["commit"]
        picked = subprocess.run(["git", "cherry-pick", "-n", u2_commit], cwd=str(self.repo),
                                capture_output=True, text=True)
        self.assertNotEqual(picked.returncode, 0)
        self.assertIn("<<<<<<<", (self.repo / "src" / "a.txt").read_text(encoding="utf-8"))
        self.write("src/a.txt", "하나\n둘\n")
        self.write(f".geon-kit/items/{item}/units/U3/fix-1.md", "# 조치\n")
        self.assertEqual(self.cli("unit", "fixed", item, "U3")[0], 0)
        self.assertEqual(self.verdict(item, "U3", "PASS")[0], 0)
        code, _, err = self.cli("unit", "commit", item, "U3", "-m", "feat: U2")
        self.assertEqual(code, 0, err)
        self.assertEqual(self.git("status", "--porcelain"), "")
        # R33: a resumed session is told to integrate U2 through U3, never by a new pick
        self.assertEqual(self.cli("resume-info", item)[1].strip(),
                         "next: U2 integrate --superseded-by U3")
        self.assert_refused(("unit", "integrate", item, "U2"), 1,
                            "U2 was resolved by U3; pass --superseded-by U3")
        self.assertTrue(trees["U2"].exists())
        code, _, err = self.cli("unit", "integrate", item, "U2", "--superseded-by", "U3")
        self.assertEqual(code, 0, err)
        units = state.load(self.item_dir())["units"]
        self.assertEqual(units["U2"]["integrated"], units["U3"]["commit"])
        self.assertFalse(trees["U2"].exists())
        self.assertEqual((self.repo / "src" / "a.txt").read_text(encoding="utf-8"),
                         "하나\n둘\n")

    def test_discard_moves_old_records_aside(self):
        item = self.ready_item()
        unit_dir = self.item_dir() / "units" / "U1"

        def fail_and_discard():
            self.to_in_qa(item, "U1")
            self.assertEqual(self.verdict(item, "U1", "FAIL")[0], 0)
            (unit_dir / "fix-1.md").write_text("# 조치\n", encoding="utf-8")
            (unit_dir / "evidence").mkdir(exist_ok=True)
            (unit_dir / "evidence" / "qa-1-test.txt").write_text("x\n", encoding="utf-8")
            self.cli("unit", "block", item, "U1", "--reason", "r")
            self.assertEqual(self.cli("unit", "discard", item, "U1", "--yes")[0], 0)

        fail_and_discard()
        aside = unit_dir / "discarded-1"
        for name in ("impl.md", "qa.md", "fix-1.md", "evidence"):
            self.assertFalse((unit_dir / name).exists(), name)
            self.assertTrue((aside / name).exists(), name)
        unit = state.load(self.item_dir())["units"]["U1"]
        self.assertEqual((unit["status"], unit["fix_rounds"], unit["qa_attempts"]),
                         ("TODO", 0, 0))
        self.assertIn("discarded-1", (self.item_dir() / "ledger.md").read_text(encoding="utf-8"))
        self.assertEqual(self.cli("unit", "start", item, "U1")[0], 0)
        self.write("src/a.txt", "one\n")
        code, _, err = self.cli("unit", "submit", item, "U1")
        self.assertEqual(code, 1)
        self.assertIn("missing impl.md", err)
        self.write(f".geon-kit/items/{item}/units/U1/impl.md", "# 구현 보고\n")
        self.assertEqual(self.cli("unit", "submit", item, "U1")[0], 0)
        self.cli("unit", "block", item, "U1", "--reason", "r")
        self.assertEqual(self.cli("unit", "discard", item, "U1", "--yes")[0], 0)
        self.assertTrue((unit_dir / "discarded-2" / "impl.md").is_file())
        self.assertTrue((aside / "fix-1.md").is_file())

    # ---- fix wave Part 1b ----

    def _blocked_in_main_tree(self, item, change=("src/a.txt", "one\n")):
        self.to_in_qa(item, "U1", change)
        self.assertEqual(self.cli("unit", "block", item, "U1", "--reason", "r")[0], 0)

    def _blocked_worktree_unit(self, item, unit="U2"):
        code, _, err = self.cli("unit", "start", item, unit, "--worktree")
        self.assertEqual(code, 0, err)
        wt = self.repo / ".geon-kit" / "worktrees" / f"{item}-{unit}"
        self.write("src/b.txt", "two\n", cwd=wt)
        self.write(f".geon-kit/items/{item}/units/{unit}/impl.md", "# 구현 보고\n")
        self.assertEqual(self.cli("unit", "submit", item, unit)[0], 0)
        self.assertEqual(self.cli("unit", "block", item, unit, "--reason", "r")[0], 0)
        return wt

    # R25 (C2): discarding a parked unit drops its stash and leaves the tree alone
    def test_discard_of_a_parked_unit_drops_its_stash_and_keeps_the_tree(self):
        item = self.ready_item()
        self.write("theirs.txt", "the user's own stash\n")
        self.git("stash", "push", "-q", "--include-untracked", "-m", "user stash")
        user_stash = self.git("rev-parse", "stash@{0}")
        self._blocked_in_main_tree(item)
        code, out, err = self.cli("unit", "park", item, "U1")
        self.assertEqual(code, 0, err)
        parked = out.split()[-1]
        self.write("README.md", "# mine\n")
        self.write("mine.txt", "mine\n")
        code, _, err = self.cli("unit", "discard", item, "U1", "--yes")
        self.assertEqual(code, 0, err)
        self.assertEqual((self.repo / "README.md").read_text(encoding="utf-8"), "# mine\n")
        self.assertEqual((self.repo / "mine.txt").read_text(encoding="utf-8"), "mine\n")
        self.assertFalse((self.repo / "src" / "a.txt").exists())
        self.assertEqual(self.git("stash", "list", "--format=%H").split(), [user_stash])
        unit = state.load(self.item_dir())["units"]["U1"]
        self.assertEqual((unit["status"], unit["parked"], unit["location"]), ("TODO", None, None))
        ledger = (self.item_dir() / "ledger.md").read_text(encoding="utf-8")
        self.assertIn("parked change %s dropped" % parked[:12], ledger)

    # R25 (C2, BI6, A-I7a)
    def test_parked_unit_comes_back_only_blocked_and_into_a_clean_tree(self):
        item = self.ready_item()
        self._blocked_in_main_tree(item)
        self.assertEqual(self.cli("unit", "park", item, "U1")[0], 0)
        self.assert_refused(("unit", "unblock", item, "U1", "--to", "IMPLEMENTING"), 1,
                            "U1 is parked; unpark it first")
        self.write("README.md", "# mine\n")
        self.write("mine.txt", "mine\n")
        self.assert_refused(("unit", "unpark", item, "U1"), 3,
                            "working tree has uncommitted changes: M README.md, ?? mine.txt")
        self.assertFalse((self.repo / "src" / "a.txt").exists())
        self.assertEqual(len(self.git("stash", "list").splitlines()), 1)
        (self.repo / "mine.txt").unlink()
        self.git("checkout", "-q", "--", "README.md")
        data = state.load(self.item_dir())
        data["units"]["U1"]["status"] = "COMMITTED"
        state.save(self.item_dir(), data)
        self.assert_refused(("unit", "unpark", item, "U1"), 1, "U1 is COMMITTED, not BLOCKED")
        data["units"]["U1"]["status"] = "BLOCKED"
        state.save(self.item_dir(), data)
        code, _, err = self.cli("unit", "unpark", item, "U1")
        self.assertEqual(code, 0, err)
        self.assertEqual((self.repo / "src" / "a.txt").read_text(encoding="utf-8"), "one\n")
        self.assertEqual(self.git("stash", "list"), "")
        self.assertEqual(self.cli("unit", "unblock", item, "U1", "--to", "IMPLEMENTING")[0], 0)

    # R30 (A-I1, BM13): the commit lands on the unit's own branch or not at all
    def test_commit_refuses_a_tree_moved_off_its_branch(self):
        item = self.ready_item(units=("U1", "U2"), batches=[["U1", "U2"]])
        self.pass_unit(item, "U1")
        self.git("checkout", "-q", "main")
        self.assert_refused(("unit", "commit", item, "U1", "-m", "feat: x"), 3,
                            "U1 work tree is not on branch work")
        self.assertEqual(self.git("rev-list", "--count", "main"), "1")
        self.git("checkout", "-q", "work")
        self.assertEqual(self.cli("unit", "commit", item, "U1", "-m", "feat: x")[0], 0)
        self.cli("unit", "start", item, "U2", "--worktree")
        wt = self.repo / ".geon-kit" / "worktrees" / f"{item}-U2"
        self.write("src/b.txt", "two\n", cwd=wt)
        self.write(f".geon-kit/items/{item}/units/U2/impl.md", "# 구현 보고\n")
        self.cli("unit", "submit", item, "U2")
        self.assertEqual(self.verdict(item, "U2", "PASS")[0], 0)
        self.git("checkout", "-q", "-b", "elsewhere", cwd=wt)
        self.assert_refused(("unit", "commit", item, "U2", "-m", "feat: y"), 3,
                            "U2 work tree is not the unit's own")
        self.assertEqual(self.git("rev-list", "--count", "elsewhere"), "2")

    # A-M6
    def test_commit_rechecks_the_design_approval(self):
        item = self.ready_item()
        self.pass_unit(item, "U1")
        path = self.item_dir() / "design.md"
        path.write_text(path.read_text(encoding="utf-8") + "\n몰래 추가\n", encoding="utf-8")
        self.assert_refused(("unit", "commit", item, "U1", "-m", "feat: x"), 3,
                            "design.md changed after approval")
        self.assertEqual(self.git("rev-list", "--count", "HEAD"), "1")

    # R36 (A-I3)
    def test_commit_hook_that_rewrites_content_stops_after_the_commit(self):
        item = self.ready_item()
        self.pass_unit(item, "U1")
        hook = self.repo / ".git" / "hooks" / "pre-commit"
        hook.write_text(REWRITING_HOOK, encoding="utf-8")
        hook.chmod(0o755)
        code, out, err = self.cli("unit", "commit", item, "U1", "-m", "feat: x")
        self.assertEqual(code, 3, err)
        self.assertIn("commit hooks changed the content after PASS: src/a.txt", err)
        head = self.git("rev-parse", "HEAD")
        self.assertIn(f"commit: {head}", out)
        self.assertIn("changed: src/a.txt", out)
        self.assertEqual(self.git("show", "HEAD:src/a.txt"), "one\nformatted")
        unit = state.load(self.item_dir())["units"]["U1"]
        self.assertEqual((unit["status"], unit["commit"]), ("COMMITTED", head))
        ledger = (self.item_dir() / "ledger.md").read_text(encoding="utf-8")
        self.assertIn("U1 PASSED -> COMMITTED: commit hooks changed the content after PASS: "
                      "src/a.txt", ledger)

    def test_commit_tree_is_the_tree_qa_passed(self):
        self.write("keep.txt", "keep\n")
        self.write("gone.txt", "gone\n")
        self.git("add", "-A")
        self.git("commit", "-q", "-m", "more")
        item = self.ready_item()
        self.cli("unit", "start", item, "U1")
        self.write("src/new/a.txt", "one\n")
        (self.repo / "gone.txt").unlink()
        os.chmod(str(self.repo / "keep.txt"), 0o755)
        self.write(f".geon-kit/items/{item}/units/U1/impl.md", "# 구현 보고\n")
        self.cli("unit", "submit", item, "U1")
        self.assertEqual(self.verdict(item, "U1", "PASS")[0], 0)
        code, out, err = self.cli("unit", "commit", item, "U1", "-m", "feat: x")
        self.assertEqual(code, 0, err)
        self.assertEqual(self.git("rev-parse", "HEAD^{tree}"),
                         state.load(self.item_dir())["units"]["U1"]["qa_fp"])
        self.assertNotIn("changed:", out)

    # R38 (A-I8): an integration fix that needs no change can still finish
    def test_extra_unit_that_needs_no_change_is_closed_without_a_commit(self):
        item = self.ready_item()
        self.cli("item", "status", item, "IN_PROGRESS")
        self.pass_unit(item, "U1")
        self.assertEqual(self.cli("unit", "commit", item, "U1", "-m", "feat: x")[0], 0)
        note = self.write("note.md", "통합 테스트 test_total 한 번 실패\n", cwd=self.tmp)
        self.cli("unit", "add", item, "--title", "통합 수정", "--note-file", str(note))
        self.assertEqual(self.cli("unit", "start", item, "U2")[0], 0)
        self.write(f".geon-kit/items/{item}/units/U2/fix-1.md", "# 조치 — NOT_REPRODUCED\n")
        self.cli("unit", "block", item, "U2", "--reason", "NEEDS_USER: 재현 안 됨")
        self.cli("waiver", "add", item, "--target", "check.test", "--reason", "불안정한 테스트",
                 "--unit", "U2")
        self.assertEqual(self.cli("unit", "unblock", item, "U2", "--to", "FIXING")[0], 0)
        self.assertEqual(self.cli("unit", "fixed", item, "U2")[0], 0)
        self.assertEqual(self.verdict(item, "U2", "PASS")[0], 0)
        head = self.git("rev-parse", "HEAD")
        code, out, err = self.cli("unit", "commit", item, "U2", "-m", "fix: 합계")
        self.assertEqual((code, out.strip()), (0, "commit: -"), err)
        self.assertEqual(self.git("rev-parse", "HEAD"), head)
        unit = state.load(self.item_dir())["units"]["U2"]
        self.assertEqual((unit["status"], unit["commit"]), ("COMMITTED", None))
        self.assertIn("U2 PASSED -> COMMITTED: no change needed",
                      (self.item_dir() / "ledger.md").read_text(encoding="utf-8"))
        self.assertEqual(self.cli("resume-info", item)[1].strip(), "next: report")
        self.assertIn("U2 COMMITTED - fix_rounds=1", self.cli("item", "summary", item)[1])
        self.write(f".geon-kit/items/{item}/report.md", REPORT)
        self.assertEqual(self.cli("resume-info", item)[1].strip(), "next: close")
        code, _, err = self.cli("item", "status", item, "DONE")
        self.assertEqual(code, 0, err)

    def test_planned_unit_with_nothing_to_commit_is_still_refused(self):
        item = self.ready_item()
        self.cli("unit", "start", item, "U1")
        self.write(f".geon-kit/items/{item}/units/U1/impl.md", "# 구현 보고\n")
        self.cli("unit", "submit", item, "U1")
        self.assertEqual(self.verdict(item, "U1", "PASS")[0], 0)
        self.assert_refused(("unit", "commit", item, "U1", "-m", "x"), 1, "nothing to commit")

    # R41
    def test_discard_of_a_worktree_unit_whose_folder_is_gone(self):
        item = self.ready_item(units=("U1", "U2"), batches=[["U1", "U2"]])
        wt = self._blocked_worktree_unit(item)
        shutil.rmtree(str(wt))
        code, _, err = self.cli("unit", "discard", item, "U2", "--yes")
        self.assertEqual(code, 0, err)
        self.assertEqual(self.git("branch", "--list", f"geon-kit/{item}-U2"), "")
        self.assertNotIn(str(wt), self.git("worktree", "list"))
        unit = state.load(self.item_dir())["units"]["U2"]
        self.assertEqual((unit["status"], unit["location"], unit["worktree"], unit["branch"]),
                         ("TODO", None, False, None))
        code, _, err = self.cli("unit", "start", item, "U2", "--worktree")
        self.assertEqual(code, 0, err)

    # R43 (A-M3)
    def test_integrate_refuses_a_unit_branch_that_moved(self):
        item = self.ready_item()
        wt = self._committed_worktree_unit(item, "U1")
        self.write("src/b.txt", "late tweak\n", cwd=wt)
        self.git("commit", "-q", "-a", "--amend", "-m", "feat: 고침", cwd=wt)
        work = self.git("rev-parse", "work")
        self.assert_refused(("unit", "integrate", item, "U1"), 3,
                            f"branch geon-kit/{item}-U1 has moved from what U1 recorded")
        self.assertTrue(wt.exists())
        self.assertNotEqual(self.git("branch", "--list", f"geon-kit/{item}-U1"), "")
        self.assertEqual(self.git("rev-parse", "work"), work)

    def test_discard_refuses_a_unit_branch_that_moved(self):
        item = self.ready_item(units=("U1", "U2"), batches=[["U1", "U2"]])
        wt = self._blocked_worktree_unit(item)
        self.git("add", "-A", cwd=wt)
        self.git("commit", "-q", "-m", "hand-made", cwd=wt)
        message = f"branch geon-kit/{item}-U2 has moved from what U2 recorded"
        self.assert_refused(("unit", "discard", item, "U2", "--yes"), 3, message)
        self.assertTrue((wt / "src" / "b.txt").exists())
        shutil.rmtree(str(wt))
        self.assert_refused(("unit", "discard", item, "U2", "--yes"), 3, message)
        self.assertNotEqual(self.git("branch", "--list", f"geon-kit/{item}-U2"), "")

    # A-I6, gate side
    def test_blocking_unit_for_every_in_flight_status(self):
        item = self.ready_item()
        seen = []

        def blocks(status):
            self.assertEqual(gate.blocking_unit(self.repo), (item, "U1", status))
            seen.append(status)

        self.cli("unit", "start", item, "U1")
        blocks("IMPLEMENTING")
        self.write("src/a.txt", "one\n")
        self.write(f".geon-kit/items/{item}/units/U1/impl.md", "# 구현 보고\n")
        self.cli("unit", "submit", item, "U1")
        blocks("IN_QA")
        self.verdict(item, "U1", "FAIL")
        blocks("FIXING")
        self.write(f".geon-kit/items/{item}/units/U1/fix-1.md", "# 조치\n")
        self.cli("unit", "fixed", item, "U1")
        self.verdict(item, "U1", "PASS")
        blocks("PASSED")
        self.cli("unit", "commit", item, "U1", "-m", "feat: x")
        self.assertIsNone(gate.blocking_unit(self.repo))
        self.assertEqual(seen, ["IMPLEMENTING", "IN_QA", "FIXING", "PASSED"])

    def test_discard_restores_a_modified_tracked_file(self):
        item = self.ready_item()
        self._blocked_in_main_tree(item, change=("README.md", "# changed\n"))
        self.assertEqual(self.cli("unit", "discard", item, "U1", "--yes")[0], 0)
        self.assertEqual((self.repo / "README.md").read_text(encoding="utf-8"), "# practice\n")
        self.assertEqual(self.git("status", "--porcelain"), "")

    def test_discard_refuses_a_tree_moved_to_another_branch(self):
        item = self.ready_item()
        self._blocked_in_main_tree(item)
        self.git("checkout", "-q", "-b", "elsewhere")
        self.assert_refused(("unit", "discard", item, "U1", "--yes"), 1,
                            "U1 work tree is not on branch work")
        self.assertEqual((self.repo / "src" / "a.txt").read_text(encoding="utf-8"), "one\n")

    def test_superseded_by_a_commit_not_on_the_work_branch_is_refused(self):
        item = self.ready_item(units=("U1", "U2"), batches=[["U1", "U2"]])
        wt = self._committed_worktree_unit(item, "U1")
        self.pass_unit(item, "U2", change=("src/c.txt", "three\n"))
        self.assertEqual(self.cli("unit", "commit", item, "U2", "-m", "feat: 둘")[0], 0)
        self.git("reset", "-q", "--hard", "HEAD~1")
        self.assert_refused(("unit", "integrate", item, "U1", "--superseded-by", "U2"), 1,
                            "U2's commit is not on the work branch")
        self.assertTrue(wt.exists())

    # R46
    def test_unreadable_state_makes_the_gate_ask(self):
        item = self.ready_item()
        self.to_in_qa(item, "U1")
        state_file = self.item_dir() / "state.json"
        state_file.write_text("{ broken", encoding="utf-8")
        with self.assertRaises(GeonKitError) as caught:
            gate.blocking_unit(self.repo)
        self.assertIn(str(state_file), caught.exception.message)
        payload = json.dumps({"tool_name": "Bash", "tool_input": {"command": "git commit -am wip"},
                              "cwd": str(self.repo)})
        code, out, _ = self.cli("hook", "pre-bash", stdin=payload)
        decision = json.loads(out)["hookSpecificOutput"]
        self.assertEqual((code, decision["permissionDecision"]), (0, "ask"))
        self.assertIn("geon-kit 게이트 오류", decision["permissionDecisionReason"])
        state_file.write_text(json.dumps({"id": item, "units": {"U1": {}}}), encoding="utf-8")
        with self.assertRaises(GeonKitError):
            gate.blocking_unit(self.repo)
        self.assertIsNone(gate.blocking_unit(self.home))
        bare = self.tmp / "no space"
        bare.mkdir()
        self.git("init", "-q", cwd=bare)
        self.assertIsNone(gate.blocking_unit(bare))

    # R34 at a second entrance (A-I7): a parked unit does not come back into a shared
    # work tree while another unit is in flight there, even before that unit wrote anything
    def test_parked_unit_does_not_come_back_beside_a_unit_in_flight(self):
        item = self.ready_item()
        self._blocked_in_main_tree(item)
        self.assertEqual(self.cli("unit", "park", item, "U1")[0], 0)
        note = self.write("note.md", "통합 실패\n", cwd=self.tmp)
        self.cli("unit", "add", item, "--title", "통합 수정", "--note-file", str(note))
        self.assertEqual(self.cli("unit", "start", item, "U2")[0], 0)
        self.assert_refused(("unit", "unpark", item, "U1"), 3,
                            f"{item}-U2 (FIXING) is in flight in this work tree")
        self.assertEqual(len(self.git("stash", "list").splitlines()), 1)
        self.assertFalse((self.repo / "src" / "a.txt").exists())
        self.cli("unit", "block", item, "U2", "--reason", "r")
        self.assertEqual(self.cli("unit", "unpark", item, "U1")[0], 0)
        self.assertEqual((self.repo / "src" / "a.txt").read_text(encoding="utf-8"), "one\n")

    # R47: integration does not move the work branch under a unit in flight there
    def test_integrate_refuses_while_a_unit_is_in_flight_in_the_work_branch_tree(self):
        item = self.ready_item(units=("U1", "U2"), batches=[["U1", "U2"]])
        trees = {}
        for unit, name in (("U1", "src/b.txt"), ("U2", "src/c.txt")):
            self.assertEqual(self.cli("unit", "start", item, unit, "--worktree")[0], 0)
            trees[unit] = self.repo / ".geon-kit" / "worktrees" / f"{item}-{unit}"
            self.write(name, unit + "\n", cwd=trees[unit])
            self.write(f".geon-kit/items/{item}/units/{unit}/impl.md", "# 구현 보고\n")
            self.cli("unit", "submit", item, unit)
            self.assertEqual(self.verdict(item, unit, "PASS")[0], 0)
            self.assertEqual(self.cli("unit", "commit", item, unit, "-m", f"feat: {unit}")[0], 0)
        self.assertEqual(self.cli("unit", "integrate", item, "U1")[0], 0)
        note = self.write("note.md", "통합 테스트 실패\n", cwd=self.tmp)
        self.cli("unit", "add", item, "--title", "통합 수정", "--note-file", str(note))
        self.assertEqual(self.cli("unit", "start", item, "U3")[0], 0)
        work = self.git("rev-parse", "work")
        in_flight = f"{item}-U3 (FIXING) is in flight in this work tree"
        self.assert_refused(("unit", "integrate", item, "U2"), 3, in_flight)
        self.write("src/fix.txt", "fix\n")
        self.assert_refused(("unit", "integrate", item, "U2"), 3, in_flight)
        self.assertEqual(self.git("rev-parse", "work"), work)
        self.assertTrue(trees["U2"].exists())
        self.write(f".geon-kit/items/{item}/units/U3/fix-1.md", "# 조치\n")
        self.assertEqual(self.cli("unit", "fixed", item, "U3")[0], 0)
        self.assertEqual(self.verdict(item, "U3", "PASS")[0], 0)
        self.assertEqual(self.cli("unit", "commit", item, "U3", "-m", "fix: 통합")[0], 0)
        code, _, err = self.cli("unit", "integrate", item, "U2")
        self.assertEqual(code, 0, err)
