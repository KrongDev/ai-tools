from helpers import KitCase


class BriefTest(KitCase):
    def test_brief_holds_only_this_unit_plus_guards_and_checks(self):
        self.profile(check_test="python3 -m unittest")
        item = self.ready_item(units=("U1", "U2"))
        self.cli("error", "new", "--item", item, "--unit", "U1", "--stage", "implement",
                 "--title", "t", "--symptom", "s", "--cause", "c", "--fix", "f",
                 "--guard", "U1 이름을 바꾸기 전에 호출부를 Grep으로 모두 찾는다",
                 "--scope", "global", "--keywords", "U1,이름")
        code, out, _ = self.cli("unit", "brief", item, "U1")
        path = self.item_dir() / "units" / "U1" / "brief.md"
        self.assertEqual((code, out.strip()), (0, f"brief: {path}"))
        text = path.read_text(encoding="utf-8")
        self.assertTrue(text.startswith("# Brief — W001 U1 U1 이름\n"))
        self.assertIn("- AC-1: U1 기준", text)
        self.assertNotIn("U2 기준", text)
        self.assertIn("- 파일: src/U1.txt", text)
        self.assertIn("- 범위 밖: 없음", text)
        self.assertIn("- G-001 [global] U1 이름을 바꾸기 전에", text)
        self.assertIn("- check.test: python3 -m unittest", text)
        self.assertIn(str(path.parent / "impl.md"), text)
        headings = [line for line in text.splitlines() if line.startswith("## ")]
        self.assertEqual(headings, ["## Where to work", "## Scope", "## This unit",
                                    "## Plan for this unit", "## Answers", "## Guards",
                                    "## Checks", "## Records", "## Rules"])

    def test_brief_without_profile_or_guards(self):
        item = self.ready_item()
        self.assertEqual(self.cli("unit", "brief", item, "U1")[0], 0)
        text = (self.item_dir() / "units" / "U1" / "brief.md").read_text(encoding="utf-8")
        self.assertIn("## Guards\n\n(none)", text)
        self.assertIn("## Checks\n\n(profile missing)", text)
        self.assertIn("- Do not commit or push.", text)

    def test_where_to_work_and_records(self):
        self.profile(check_lint="ruff", check_integration="make it", conventions="docs/a.md")
        item = self.ready_item()
        text_before = self._brief(item)
        self.assertIn(f"- Directory: {self.repo}", text_before)
        self.assertIn("- Branch: work", text_before)
        self.assertIn("- check.lint: ruff\n- check.test: true\n- check.integration: make it\n"
                      "- conventions: docs/a.md", text_before)
        unit_dir = self.item_dir() / "units" / "U1"
        self.assertIn(f"- fix: {unit_dir / 'fix-<n>.md'}", text_before)
        self.assertIn(f"- evidence: {unit_dir / 'evidence'}/", text_before)
        self.assertIn(f"- baseline: {self.item_dir() / 'baseline'}/", text_before)
        self.assertIn(f"- waivers: {self.item_dir() / 'waivers.md'}", text_before)
        self.assertTrue((unit_dir / "evidence").is_dir())
        self.cli("unit", "start", item, "U1")
        self.assertIn(f"- Directory: {self.repo}", self._brief(item))

    def test_brief_refuses_before_approval_and_before_plan_check(self):
        from helpers import design_text
        self.cli("item", "new", "--title", "x")
        self.cli("item", "init", "W001", "--base-branch", "main")
        code, _, err = self.cli("unit", "brief", "W001", "U1")
        self.assertEqual((code, err.strip()), (1, "geon-kit: design is not approved"))
        self.write(".geon-kit/items/W001/design.md", design_text("W001", ["U1"]))
        self.cli("design", "check", "W001")
        self.cli("design", "approve", "W001")
        code, _, err = self.cli("unit", "brief", "W001", "U1")
        self.assertEqual((code, err.strip()), (1, "geon-kit: plan is not checked"))

    def test_unknown_unit_and_rewrite(self):
        item = self.ready_item()
        code, _, err = self.cli("unit", "brief", item, "U9")
        self.assertEqual((code, err.strip()), (1, "geon-kit: unknown unit: U9"))
        self._brief(item)
        path = self.item_dir() / "units" / "U1" / "brief.md"
        path.write_text("stale", encoding="utf-8")
        self._brief(item)
        self.assertTrue(path.read_text(encoding="utf-8").startswith("# Brief"))

    def _brief(self, item, unit="U1"):
        code, _, err = self.cli("unit", "brief", item, unit)
        self.assertEqual(code, 0, err)
        return (self.item_dir() / "units" / unit / "brief.md").read_text(encoding="utf-8")

    # R24 (BI5): the user's answers bind every agent of the unit
    def test_answers_are_recorded_and_reach_the_brief(self):
        item = self.ready_item(units=("U1", "U2"))
        self.assertIn("## Answers\n\n(none)\n", self._brief(item))
        code, out, err = self.cli("unit", "answer", item, "U1", "--question", "빈 입력이면?",
                                  "--answer", "오류 문구 `빈 입력`을 내고 1로 끝낸다")
        self.assertEqual((code, out.strip()), (0, "answers: 1"), err)
        answers = self.item_dir() / "units" / "U1" / "answers.md"
        self.assertEqual(answers.read_text(encoding="utf-8"),
                         "- Q: 빈 입력이면?\n  A: 오류 문구 `빈 입력`을 내고 1로 끝낸다\n")
        self.assertIn("- 2026-11-24T10:00:00 U1 answered: 빈 입력이면? — 오류 문구 `빈 입력`을 "
                      "내고 1로 끝낸다", (self.item_dir() / "ledger.md").read_text(encoding="utf-8"))
        code, out, _ = self.cli("unit", "answer", item, "U1", "--question", "둘째\n질문",
                                "--answer", "둘째 답")
        self.assertEqual((code, out.strip()), (0, "answers: 2"))
        section = self._brief(item).split("\n## Answers\n\n", 1)[1].split("\n\n## ", 1)[0]
        self.assertEqual(section, "- Q: 빈 입력이면?\n  A: 오류 문구 `빈 입력`을 내고 1로 끝낸다\n"
                                  "- Q: 둘째\n    질문\n  A: 둘째 답")
        self.assertIn("U1 answered: 둘째 질문 — 둘째 답",
                      (self.item_dir() / "ledger.md").read_text(encoding="utf-8"))
        self.assertIn("## Answers\n\n(none)\n", self._brief(item, "U2"))
        self.assert_refused(("unit", "answer", item, "U9", "--question", "q", "--answer", "a"), 1,
                            "unknown unit: U9")
        self.assert_refused(("unit", "answer", item, "U1", "--question", " ", "--answer", "a"), 2,
                            "--question and --answer must not be empty")

    # A-M2 / BM14
    def test_where_to_work_names_a_worktree_units_own_branch(self):
        item = self.ready_item(units=("U1", "U2"), batches=[["U1", "U2"]])
        self.assertEqual(self.cli("unit", "start", item, "U2", "--worktree")[0], 0)
        wt = self.repo / ".geon-kit" / "worktrees" / f"{item}-U2"
        self.assertIn(f"- Directory: {wt}\n- Branch: geon-kit/{item}-U2\n", self._brief(item, "U2"))
        self.assertEqual(self.cli("unit", "start", item, "U1")[0], 0)
        self.assertIn(f"- Directory: {self.repo}\n- Branch: work\n", self._brief(item))
