import subprocess

from helpers import KitCase
from geon_kit import gate, state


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
        code, out, _ = self.cli("unit", "add", item, "--title", "U2 충돌 해결",
                                "--note-file", str(note))
        self.assertEqual((code, out.strip()), (0, "unit: U3"))
        self.assertIn("next: U3 start", self.cli("resume-info", item)[1])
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
