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
