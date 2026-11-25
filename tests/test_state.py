import os
import shutil
import subprocess
import tempfile
import threading

from helpers import KitCase
from geon_kit import mdfront, state


class StateTest(KitCase):
    def test_init_creates_space_and_records_branch(self):
        self.cli("item", "new", "--title", "t")
        code, out, _ = self.cli("item", "init", "W001", "--base-branch", "main")
        self.assertEqual(code, 0)
        self.assertIn("branch: work", out)
        data = state.load(self.item_dir())
        self.assertEqual((data["branch"], data["base_branch"], data["base_sha"]),
                         ("work", "main", self.git("rev-parse", "HEAD")))
        meta, _ = mdfront.read(self.home / "items" / "W001.md")
        self.assertEqual((meta["project"], meta["branch"]), (str(self.repo), "work"))
        self.assertEqual(self.git("status", "--porcelain"), "")
        self.assertTrue((self.item_dir() / "ledger.md").read_text(encoding="utf-8")
                        .startswith("# 진행 기록 — W001"))

    def test_init_refusals(self):
        self.cli("item", "new", "--title", "t")
        self.write("dirty.txt", "x")
        code, _, err = self.cli("item", "init", "W001", "--base-branch", "main")
        self.assertEqual(code, 3)
        self.assertIn("working tree has uncommitted changes", err)
        (self.repo / "dirty.txt").unlink()
        self.git("switch", "-q", "main")
        code, _, err = self.cli("item", "init", "W001", "--base-branch", "main")
        self.assertEqual(code, 3)
        self.assertIn("on protected branch: main", err)

    def test_branch_owned_by_another_open_item(self):
        self.ready_item()
        self.cli("item", "new", "--title", "둘째")
        code, _, err = self.cli("item", "init", "W002", "--base-branch", "main")
        self.assertEqual(code, 3)
        self.assertIn("branch work belongs to W001", err)

    def test_init_twice_refused(self):
        item = self.ready_item()
        code, _, err = self.cli("item", "init", item, "--base-branch", "main")
        self.assertEqual(code, 1)
        self.assertIn("W001 is already initialized", err)

    def test_happy_path_to_passed(self):
        item = self.ready_item()
        self.to_in_qa(item, "U1")
        self.assertEqual(self.verdict(item, "U1", "PASS")[0], 0)
        unit = state.load(self.item_dir())["units"]["U1"]
        self.assertEqual((unit["status"], unit["qa_attempts"], unit["location"]),
                         ("PASSED", 1, str(self.repo)))
        ledger = (self.item_dir() / "ledger.md").read_text(encoding="utf-8")
        self.assertIn("- 2026-11-24T10:00:00 U1 TODO -> IMPLEMENTING", ledger)
        self.assertIn("U1 IN_QA -> PASSED", ledger)

    def test_fourth_fail_blocks_after_three_fix_rounds(self):
        item = self.ready_item()
        self.to_in_qa(item, "U1")
        for round_no in (1, 2, 3):
            code, out, _ = self.verdict(item, "U1", "FAIL")
            self.assertEqual(code, 0)
            self.assertIn(f"fix_round: {round_no}", out)
            self.write(f".geon-kit/items/{item}/units/U1/fix-{round_no}.md", "# 조치\n")
            self.assertEqual(self.cli("unit", "fixed", item, "U1")[0], 0)
        code, out, _ = self.verdict(item, "U1", "FAIL")
        self.assertEqual(code, 3)
        self.assertIn("status: BLOCKED", out)
        unit = state.load(self.item_dir())["units"]["U1"]
        self.assertEqual((unit["status"], unit["fix_rounds"], unit["qa_attempts"]),
                         ("BLOCKED", 3, 4))

    def test_pass_refused_when_content_changed_or_qa_edited(self):
        item = self.ready_item()
        self.to_in_qa(item, "U1")
        fp = self.cli("unit", "fingerprint", item, "U1")[1].split()[-1]
        self.write(f".geon-kit/items/{item}/units/U1/qa.md",
                   "## Attempt 1 — 2026-11-24 — PASS\n")
        self.write("src/a.txt", "QA가 고침\n")
        code, _, err = self.cli("unit", "verdict", item, "U1", "PASS", "--fingerprint", fp)
        self.assertEqual(code, 1)
        self.assertIn("content changed since QA", err)
        fp2 = self.cli("unit", "fingerprint", item, "U1")[1].split()[-1]
        code, _, err = self.cli("unit", "verdict", item, "U1", "PASS", "--fingerprint", fp2)
        self.assertEqual(code, 1)
        self.assertIn("work tree changed after submit", err)
        self.assertEqual(state.load(self.item_dir())["units"]["U1"]["qa_attempts"], 0)

    def test_missing_records_and_illegal_moves(self):
        item = self.ready_item()
        code, _, err = self.cli("unit", "submit", item, "U1")
        self.assertEqual(code, 1)
        self.assertIn("illegal transition for U1: TODO -> IN_QA", err)
        self.cli("unit", "start", item, "U1")
        code, _, err = self.cli("unit", "submit", item, "U1")
        self.assertEqual(code, 1)
        self.assertIn("missing impl.md", err)

    def test_start_requires_clean_tree(self):
        item = self.ready_item()
        self.write("left.txt", "x")
        code, _, err = self.cli("unit", "start", item, "U1")
        self.assertEqual(code, 3)
        self.assertIn("working tree has uncommitted changes", err)

    def test_block_and_unblock_with_reset(self):
        item = self.ready_item()
        self.to_in_qa(item, "U1")
        self.assertEqual(self.cli("unit", "block", item, "U1", "--reason", "설계 확인 필요")[0], 0)
        self.assertEqual(state.load(self.item_dir())["units"]["U1"]["block_reason"],
                         "설계 확인 필요")
        self.assertEqual(self.cli("unit", "unblock", item, "U1", "--to", "FIXING",
                                  "--reset-rounds")[0], 0)
        unit = state.load(self.item_dir())["units"]["U1"]
        self.assertEqual((unit["status"], unit["fix_rounds"]), ("FIXING", 0))

    def _exhaust_rounds(self, item):
        unit_dir = self.item_dir() / "units" / "U1"
        for round_no in (1, 2, 3):
            self.verdict(item, "U1", "FAIL")
            (unit_dir / f"fix-{round_no}.md").write_text(f"# 조치 {round_no}\n",
                                                        encoding="utf-8")
            self.assertEqual(self.cli("unit", "fixed", item, "U1")[0], 0)
        self.assertEqual(self.verdict(item, "U1", "FAIL")[0], 3)
        return unit_dir

    def test_reset_rounds_moves_earlier_fix_reports_aside(self):
        item = self.ready_item()
        self.to_in_qa(item, "U1")
        unit_dir = self._exhaust_rounds(item)
        self.assertEqual(self.cli("unit", "unblock", item, "U1", "--to", "FIXING",
                                  "--reset-rounds")[0], 0)
        self.assertEqual(sorted(p.name for p in unit_dir.glob("fix-*.md")), [])
        aside = unit_dir / "earlier-fixes-1"
        self.assertEqual(sorted(p.name for p in aside.iterdir()),
                         ["fix-1.md", "fix-2.md", "fix-3.md"])
        ledger = (self.item_dir() / "ledger.md").read_text(encoding="utf-8")
        self.assertIn("earlier-fixes-1", ledger)
        code, _, err = self.cli("unit", "fixed", item, "U1")
        self.assertEqual(code, 1)
        self.assertIn("missing fix-1.md", err)
        self.assertEqual(state.load(self.item_dir())["units"]["U1"]["status"], "FIXING")
        (unit_dir / "fix-1.md").write_text("# 새 조치\n", encoding="utf-8")
        self.assertEqual(self.cli("unit", "fixed", item, "U1")[0], 0)
        self._exhaust_rounds_after_first(item, unit_dir)
        self.assertEqual(self.cli("unit", "unblock", item, "U1", "--to", "FIXING",
                                  "--reset-rounds")[0], 0)
        self.assertTrue((unit_dir / "earlier-fixes-2" / "fix-3.md").is_file())
        self.assertEqual((aside / "fix-1.md").read_text(encoding="utf-8"), "# 조치 1\n")

    def _exhaust_rounds_after_first(self, item, unit_dir):
        for round_no in (2, 3):
            self.verdict(item, "U1", "FAIL")
            (unit_dir / f"fix-{round_no}.md").write_text("# 조치\n", encoding="utf-8")
            self.assertEqual(self.cli("unit", "fixed", item, "U1")[0], 0)
        self.assertEqual(self.verdict(item, "U1", "FAIL")[0], 3)

    def test_concurrent_transitions_keep_both(self):
        self.ready_item(units=("U1", "U2"))
        d = self.item_dir()
        threads = [threading.Thread(target=state.transition, args=(d, u, "IMPLEMENTING"))
                   for u in ("U1", "U2")]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        units = state.load(d)["units"]
        self.assertEqual([units["U1"]["status"], units["U2"]["status"]],
                         ["IMPLEMENTING", "IMPLEMENTING"])

    def test_unknown_unit_and_unstarted_fingerprint(self):
        item = self.ready_item()
        code, _, err = self.cli("unit", "start", item, "U9")
        self.assertEqual((code, "unknown unit: U9" in err), (1, True))
        code, _, err = self.cli("unit", "fingerprint", item, "U1")
        self.assertEqual((code, "U1 has not started" in err), (1, True))

    def test_fingerprint_sees_untracked_ignores_ignored(self):
        from geon_kit import gitutil
        self.write(".gitignore", "skip.txt\n")
        self.git("add", "-A")
        self.git("commit", "-q", "-m", "ignore")
        base = gitutil.fingerprint(self.repo)
        self.write("skip.txt", "x")
        self.assertEqual(gitutil.fingerprint(self.repo), base)
        self.write("new.txt", "x")
        self.assertNotEqual(gitutil.fingerprint(self.repo), base)
        self.assertEqual(self.git("status", "--porcelain"), "?? new.txt")

    # ---- fix wave Part 1b ----

    # R34 (A-C2): one unit in flight per shared work tree
    def test_second_unit_cannot_start_in_a_tree_with_a_unit_in_flight(self):
        item = self.ready_item(units=("U1", "U2"), batches=[["U1", "U2"]])
        self.assertEqual(self.cli("unit", "start", item, "U1")[0], 0)
        in_flight = f"{item}-U1 (IMPLEMENTING) is in flight in this work tree"
        self.assert_refused(("unit", "start", item, "U2"), 3, in_flight)
        self.write("src/u1.txt", "one\n")
        self.assert_refused(("unit", "start", item, "U2"), 3, in_flight)
        code, _, err = self.cli("unit", "start", item, "U2", "--worktree")
        self.assertEqual(code, 0, err)

    def test_extra_unit_cannot_start_beside_a_unit_in_flight(self):
        item = self.ready_item()
        self.assertEqual(self.cli("unit", "start", item, "U1")[0], 0)
        note = self.write("note.md", "통합 실패\n", cwd=self.tmp)
        self.cli("unit", "add", item, "--title", "통합 수정", "--note-file", str(note))
        self.assert_refused(("unit", "start", item, "U2"), 3,
                            f"{item}-U1 (IMPLEMENTING) is in flight in this work tree")

    def test_init_of_a_second_card_refused_in_a_tree_with_a_unit_in_flight(self):
        item = self.ready_item()
        self.assertEqual(self.cli("unit", "start", item, "U1")[0], 0)
        self.cli("item", "new", "--title", "둘째")
        self.git("switch", "-q", "-c", "work2")
        card = (self.home / "items" / "W002.md").read_bytes()
        self.assert_refused(("item", "init", "W002", "--base-branch", "main"), 3,
                            f"{item}-U1 (IMPLEMENTING) is in flight in this work tree")
        self.assertFalse(self.item_dir("W002").exists())
        self.assertEqual((self.home / "items" / "W002.md").read_bytes(), card)
        other = self.tmp / "wt 둘째"
        self.git("worktree", "add", "-q", "-b", "work3", str(other))
        code, _, err = self.cli("item", "init", "W002", "--base-branch", "main", repo=other)
        self.assertEqual(code, 0, err)

    # R30 (A-I1): a shared-tree unit runs on the work branch only
    def test_start_refuses_a_tree_off_the_work_branch(self):
        item = self.ready_item()
        self.git("switch", "-q", "main")
        self.assert_refused(("unit", "start", item, "U1"), 3,
                            "work tree is on main, not the work branch work")
        self.git("switch", "-q", "-c", "elsewhere")
        self.assert_refused(("unit", "start", item, "U1"), 3,
                            "work tree is on elsewhere, not the work branch work")
        self.git("checkout", "-q", "--detach", "work")
        self.assert_refused(("unit", "start", item, "U1"), 3,
                            "work tree is on HEAD, not the work branch work")
        self.git("switch", "-q", "work")
        self.assertEqual(self.cli("unit", "start", item, "U1")[0], 0)

    # R30 (Task 3 deferred line)
    def test_init_refuses_a_detached_head(self):
        self.cli("item", "new", "--title", "t")
        self.git("checkout", "-q", "--detach")
        card = (self.home / "items" / "W001.md").read_bytes()
        code, _, err = self.cli("item", "init", "W001", "--base-branch", "main")
        self.assertEqual(code, 3)
        self.assertIn("HEAD is detached", err)
        self.assertFalse(self.item_dir().exists())
        self.assertEqual((self.home / "items" / "W001.md").read_bytes(), card)

    # R22 (BI2)
    def test_init_refuses_a_card_of_another_repository_or_a_closed_card(self):
        item = self.ready_item()
        other = self.tmp / "other repo"
        other.mkdir()
        for args in (("init", "-q", "-b", "main"), ("config", "user.name", "t"),
                     ("config", "user.email", "t@example.com"),
                     ("commit", "-q", "--allow-empty", "-m", "init"),
                     ("switch", "-q", "-c", "feature")):
            self.git(*args, cwd=other)
        card = (self.home / "items" / f"{item}.md").read_bytes()
        self.assert_refused(("item", "init", item, "--base-branch", "main"), 3,
                            f"{item} belongs to {self.repo}", repo=other)
        self.assertEqual((self.home / "items" / f"{item}.md").read_bytes(), card)
        self.assertFalse((other / ".geon-kit").exists())
        self.cli("item", "new", "--title", "버림")
        self.cli("item", "status", "W002", "DROPPED")
        self.assert_refused(("item", "init", "W002", "--base-branch", "main"), 3,
                            "W002 is DROPPED", repo=other)
        self.cli("item", "new", "--title", "끝남")
        self.cli("item", "status", "W003", "IN_PROGRESS")
        self.cli("item", "status", "W003", "DONE")
        self.assert_refused(("item", "init", "W003", "--base-branch", "main"), 3,
                            "W003 is DONE", repo=other)
        self.assertFalse((other / ".geon-kit").exists())

    # R31 (BM16)
    def test_init_refuses_a_branch_recorded_on_any_other_card(self):
        item = self.ready_item()
        self.cli("item", "status", item, "IN_PROGRESS")
        self.pass_unit(item, "U1")
        self.cli("unit", "commit", item, "U1", "-m", "feat: a")
        self.write(f".geon-kit/items/{item}/report.md",
                   "# 보고 — W001 작업\n결과: 완료\n\n## 한 일\n\n## 해결한 문제\n\n## 검증 근거\n\n"
                   "## 남은 이슈와 위험\n\n## 대응 방안\n\n## 진행 중 내린 결정\n\n## 다음\n")
        self.assertEqual(self.cli("item", "status", item, "DONE")[0], 0)
        self.cli("item", "new", "--title", "다음 작업")
        self.assert_refused(("item", "init", "W002", "--base-branch", "main"), 3,
                            "branch work belongs to W001 (DONE)")
        self.assertFalse(self.item_dir("W002").exists())

    # R21 (BI1)
    def test_left_unit_is_skipped_until_the_user_runs_it_again(self):
        item = self.ready_item(units=("U1", "U2"))
        self.cli("item", "status", item, "IN_PROGRESS")
        self.to_in_qa(item, "U1")
        self.cli("unit", "block", item, "U1", "--reason", "r")
        code, _, err = self.cli("unit", "discard", item, "U1", "--yes", "--leave")
        self.assertEqual(code, 0, err)
        self.assertEqual(self.git("status", "--porcelain"), "")
        unit = state.load(self.item_dir())["units"]["U1"]
        self.assertEqual((unit["status"], unit["left"]), ("TODO", True))
        self.assertIn("U1 BLOCKED -> TODO: discarded; left by the user",
                      (self.item_dir() / "ledger.md").read_text(encoding="utf-8"))
        self.assertEqual(self.cli("resume-info", item)[1].strip(), "next: report")
        self.write(f".geon-kit/items/{item}/report.md", "# 보고 — W001 작업\n")
        self.assertEqual(self.cli("resume-info", item)[1].strip(), "next: close")
        self.assert_refused(("unit", "start", item, "U1"), 1,
                            "U1 was left by the user; pass --again to run it")
        self.assert_refused(("unit", "start", item, "U2"), 1, "U2 waits for batch 1 (U1 is TODO)")
        code, _, err = self.cli("item", "status", item, "DONE")
        self.assertEqual(code, 1)
        self.assertIn("U1 is TODO", err)
        code, _, err = self.cli("unit", "start", item, "U1", "--again")
        self.assertEqual(code, 0, err)
        unit = state.load(self.item_dir())["units"]["U1"]
        self.assertEqual((unit["status"], unit["left"]), ("IMPLEMENTING", False))
        self.assertEqual(self.cli("resume-info", item)[1].strip(), "next: U1 implement")

    # R32 (Task 12 deferred line)
    def test_verdict_must_match_the_attempt_heading(self):
        item = self.ready_item()
        self.to_in_qa(item, "U1")
        qa = self.item_dir() / "units" / "U1" / "qa.md"
        fp = self.cli("unit", "fingerprint", item, "U1")[1].split()[-1]
        qa.write_text("## Attempt 1 — 2026-11-24 — FAIL\n\n- BLOCKER: AC-1\n", encoding="utf-8")
        self.assert_refused(("unit", "verdict", item, "U1", "PASS", "--fingerprint", fp), 1,
                            "qa.md Attempt 1 says FAIL")
        qa.write_text("## Attempt 1 — 2026-11-24 — PASS\n", encoding="utf-8")
        self.assert_refused(("unit", "verdict", item, "U1", "FAIL"), 1, "qa.md Attempt 1 says PASS")
        for heading, word in (("## Attempt 1 — 2026-11-24\n", "neither PASS nor FAIL"),
                              ("## Attempt 1 — 2026-11-24 — PASS|FAIL\n", "both PASS and FAIL")):
            qa.write_text(heading, encoding="utf-8")
            self.assert_refused(("unit", "verdict", item, "U1", "PASS", "--fingerprint", fp), 1,
                                "qa.md Attempt 1 says " + word)
        qa.write_text("## Attempt 1 — 2026-11-24 — FAIL\n(끊김)\n## Attempt 1 — 2026-11-24 — PASS\n",
                      encoding="utf-8")
        self.assertEqual(self.cli("unit", "verdict", item, "U1", "PASS", "--fingerprint", fp)[0], 0)
        self.cli("unit", "submit", item, "U1")
        with qa.open("a", encoding="utf-8") as handle:
            handle.write("## Attempt 2 — 2026-11-24 — FAIL\n")
        self.assert_refused(("unit", "verdict", item, "U1", "PASS", "--fingerprint", fp), 1,
                            "qa.md Attempt 2 says FAIL")

    # A-M5
    def test_fix_round_limit_comes_from_limits(self):
        from unittest import mock
        from geon_kit import limits
        item = self.ready_item()
        self.to_in_qa(item, "U1")
        with mock.patch.object(limits, "MAX_FIX_ROUNDS", 1):
            self.assertEqual(self.verdict(item, "U1", "FAIL")[0], 0)
            self.write(f".geon-kit/items/{item}/units/U1/fix-1.md", "# 조치\n")
            self.assertEqual(self.cli("unit", "fixed", item, "U1")[0], 0)
            code, out, _ = self.verdict(item, "U1", "FAIL")
        self.assertEqual((code, out.strip()), (3, "status: BLOCKED"))
        self.assertEqual(state.load(self.item_dir())["units"]["U1"]["block_reason"],
                         "1 fix rounds exhausted")

    # R44 (A-M4)
    def test_fingerprint_seeded_from_the_index_matches_a_fresh_index(self):
        from geon_kit import gitutil

        def fresh(cwd):
            """The fingerprint as it was computed before R44: from `read-tree HEAD`."""
            scratch = tempfile.mkdtemp()
            self.addCleanup(shutil.rmtree, scratch, True)
            env = dict(os.environ, GIT_INDEX_FILE=os.path.join(scratch, "index"))
            for args in (["read-tree", "HEAD"], ["add", "-A"], ["write-tree"]):
                done = subprocess.run(["git", *args], cwd=str(cwd), env=env,
                                      capture_output=True, text=True, check=True)
            return done.stdout.strip()

        self.write("keep.txt", "keep\n")
        self.write("gone.txt", "gone\n")
        self.git("add", "-A")
        self.git("commit", "-q", "-m", "more")
        wt = self.tmp / "wt 둘째"
        self.git("worktree", "add", "-q", "-b", "other", str(wt))
        for tree in (self.repo, wt):
            self.write("src/new/a.txt", "one\n", cwd=tree)
            (tree / "gone.txt").unlink()
            os.chmod(str(tree / "keep.txt"), 0o755)
            self.write("README.md", "# staged\n", cwd=tree)
            self.git("add", "README.md", cwd=tree)
            self.write("README.md", "# staged, then edited\n", cwd=tree)
        index = self.repo / ".git" / "index"
        before = index.read_bytes()
        for tree in (self.repo, wt):
            self.assertEqual(gitutil.fingerprint(tree), fresh(tree))
        self.assertEqual(index.read_bytes(), before)
        self.git("add", "-A")
        self.assertEqual(gitutil.fingerprint(self.repo), self.git("write-tree"))
        # The index is the seed: a force-added ignored file is in the fingerprint, as it
        # is in the commit `unit commit` makes (`git add -A` on the real index).
        self.write(".gitignore", "*.log\n")
        self.write("keep.log", "kept\n")
        self.git("add", "-A")
        self.git("add", "-f", "keep.log")
        self.assertNotEqual(fresh(self.repo), self.git("write-tree"))
        self.assertEqual(gitutil.fingerprint(self.repo), self.git("write-tree"))

    # R47: a blocked unit does not resume in a shared work tree where another unit is in
    # flight, also when that unit's change makes the tree look like the blocked unit's own
    def test_unblock_refuses_while_another_unit_is_in_flight_in_its_tree(self):
        item = self.ready_item()
        self.cli("unit", "start", item, "U1")
        self.cli("unit", "block", item, "U1", "--reason", "질문")
        note = self.write("note.md", "통합 실패\n", cwd=self.tmp)
        self.cli("unit", "add", item, "--title", "통합 수정", "--note-file", str(note))
        self.assertEqual(self.cli("unit", "start", item, "U2")[0], 0)
        in_flight = f"{item}-U2 (FIXING) is in flight in this work tree"
        self.assert_refused(("unit", "unblock", item, "U1", "--to", "IMPLEMENTING"), 3, in_flight)
        self.write("src/fix.txt", "fix\n")
        self.assert_refused(("unit", "unblock", item, "U1", "--to", "IMPLEMENTING"), 3, in_flight)
        self.write(f".geon-kit/items/{item}/units/U2/fix-1.md", "# 조치\n")
        self.assertEqual(self.cli("unit", "fixed", item, "U2")[0], 0)
        self.assertEqual(self.verdict(item, "U2", "PASS")[0], 0)
        self.assertEqual(self.cli("unit", "commit", item, "U2", "-m", "fix: 통합")[0], 0)
        code, _, err = self.cli("unit", "unblock", item, "U1", "--to", "IMPLEMENTING")
        self.assertEqual(code, 0, err)
