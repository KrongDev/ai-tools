from helpers import KitCase
from geon_kit import state

REPORT = ("# 보고 — W001 작업\n결과: 완료\n\n## 한 일\n\n## 해결한 문제\n\n## 검증 근거\n\n"
          "## 남은 이슈와 위험\n\n## 대응 방안\n\n## 진행 중 내린 결정\n\n## 다음\n")


class ReportTest(KitCase):
    def test_report_check_names_missing_parts(self):
        item = self.ready_item()
        code, _, err = self.cli("item", "report-check", item)
        self.assertEqual(code, 1)
        self.assertIn("report.md: missing file", err)
        bad = REPORT.replace("## 대응 방안\n\n", "").replace("결과: 완료", "결과: 잘됨")
        self.write(f".geon-kit/items/{item}/report.md", bad)
        code, _, err = self.cli("item", "report-check", item)
        self.assertEqual(code, 1)
        self.assertIn("report.md: missing '## 대응 방안'", err)
        self.assertIn("report.md: result line must be '결과: 완료|일부 완료|중단'", err)
        self.write(f".geon-kit/items/{item}/report.md", REPORT.replace("# 보고 — W001", "# 보고"))
        self.assertIn("report.md: first line must start with '# 보고 — W001'",
                      self.cli("item", "report-check", item)[2])
        self.write(f".geon-kit/items/{item}/report.md", REPORT)
        self.assertEqual(self.cli("item", "report-check", item)[0], 0)

    def test_done_requires_committed_units_and_report(self):
        item = self.ready_item()
        self.cli("item", "status", item, "IN_PROGRESS")
        code, _, err = self.cli("item", "status", item, "DONE")
        self.assertEqual(code, 1)
        self.assertIn("U1 is TODO", err)
        self.pass_unit(item, "U1")
        self.cli("unit", "commit", item, "U1", "-m", "feat: x")
        self.assertIn("next: report", self.cli("resume-info", item)[1])
        code, _, err = self.cli("item", "status", item, "DONE")
        self.assertEqual(code, 1)
        self.assertIn("report.md: missing file", err)
        self.write(f".geon-kit/items/{item}/report.md", REPORT)
        self.assertIn("next: close", self.cli("resume-info", item)[1])
        self.assertEqual(self.cli("item", "status", item, "DONE")[0], 0)

    def test_summary_and_resume_info_follow_state(self):
        self.assertEqual(self.cli("resume-info")[1].strip(), "(진행 중인 작업 없음)")
        item = self.ready_item(units=("U1", "U2"))
        self.cli("item", "status", item, "IN_PROGRESS")
        self.assertIn(f"{item} IN_PROGRESS 작업", self.cli("resume-info")[1])
        self.assertIn("next: U1 start", self.cli("resume-info", item)[1])
        self.to_in_qa(item, "U1")
        self.assertIn("next: U1 qa (attempt 1)", self.cli("resume-info", item)[1])
        self.verdict(item, "U1", "FAIL")
        out = self.cli("resume-info", item)[1]
        self.assertIn("next: U1 fix (round 1)", out)
        self.assertNotIn("U2 start", out)
        out = self.cli("item", "summary", item)[1]
        self.assertIn("item: W001 작업", out)
        self.assertIn("U1 FIXING - fix_rounds=0 qa_attempts=1", out)
        self.assertIn("unpushed: 0", out)
        self.assertIn("baseline_failed: -", out)

    def test_summary_shows_the_sha_on_the_work_branch(self):
        item = self.ready_item(units=("U1", "U2"), batches=[["U1", "U2"]])
        self.cli("unit", "start", item, "U2", "--worktree")
        wt = self.repo / ".geon-kit" / "worktrees" / f"{item}-U2"
        self.write("src/b.txt", "two\n", cwd=wt)
        self.write(f".geon-kit/items/{item}/units/U2/impl.md", "# 구현 보고\n")
        self.cli("unit", "submit", item, "U2")
        self.verdict(item, "U2", "PASS")
        self.assertEqual(self.cli("unit", "commit", item, "U2", "-m", "feat: 둘째")[0], 0)
        self.write("src/other.txt", "moved on\n")
        self.git("add", "src/other.txt")
        self.git("commit", "-q", "-m", "chore: work branch moved")
        self.assertEqual(self.cli("unit", "integrate", item, "U2")[0], 0)
        record = state.load(self.item_dir())["units"]["U2"]
        self.assertNotEqual(record["commit"], record["integrated"])
        out = self.cli("item", "summary", item)[1]
        self.assertIn("U2 COMMITTED %s " % record["integrated"][:7], out)
        data = state.load(self.item_dir())
        log = self.git("log", "--format=%h", "--abbrev=7",
                       "%s..%s" % (data["base_sha"], data["branch"])).split()
        self.assertIn(record["integrated"][:7], log)
        self.assertNotIn(record["commit"][:7], log)

    def test_resume_info_outside_a_repository_does_not_raise(self):
        from geon_kit import report
        plain = self.tmp / "plain"
        plain.mkdir()
        self.assertEqual(report.resume_lines(plain, self.home, None), ["(진행 중인 작업 없음)"])

    def test_blocked_card_is_listed(self):
        item = self.ready_item()
        self.cli("item", "status", item, "IN_PROGRESS")
        self.cli("item", "status", item, "BLOCKED")
        self.assertIn(f"{item} BLOCKED 작업", self.cli("resume-info")[1])

    def test_bare_item_needs_design_first(self):
        self.cli("item", "new", "--title", "t")
        self.cli("item", "init", "W001", "--base-branch", "main")
        self.assertIn("next: design", self.cli("resume-info", "W001")[1])

    def test_extra_unit_needs_a_checked_plan(self):
        self.cli("item", "new", "--title", "t")
        self.cli("item", "init", "W001", "--base-branch", "main")
        note = self.write("note.md", "x\n", cwd=self.tmp)
        code, _, err = self.cli("unit", "add", "W001", "--title", "t", "--note-file", str(note))
        self.assertEqual(code, 1)
        self.assertIn("plan is not checked", err)

    def test_normal_unit_cannot_skip_to_fixing(self):
        item = self.ready_item()
        self.assertFalse(state.load(self.item_dir(item))["units"]["U1"]["extra"])
        with self.assertRaises(Exception):
            state.transition(self.item_dir(item), "U1", "FIXING")

    def test_extra_unit_runs_fix_then_qa(self):
        item = self.ready_item()
        self.pass_unit(item, "U1")
        self.cli("unit", "commit", item, "U1", "-m", "feat: x")
        note = self.write("note.md", "통합 테스트 실패: test_total\n", cwd=self.tmp)
        code, out, _ = self.cli("unit", "add", item, "--title", "통합 수정: 합계",
                                "--note-file", str(note))
        self.assertEqual((code, out.strip()), (0, "unit: U2"))
        self.assertEqual(self.cli("unit", "start", item, "U2")[0], 0)
        data = state.load(self.item_dir())
        self.assertEqual((data["units"]["U2"]["status"], data["units"]["U2"]["extra"],
                          data["batches"][-1]), ("FIXING", True, ["U2"]))
        self.assertEqual(self.cli("unit", "brief", item, "U2")[0], 0)
        brief = (self.item_dir() / "units" / "U2" / "brief.md").read_text(encoding="utf-8")
        self.assertIn("통합 테스트 실패: test_total", brief)
        self.assertIn("(integration fix: see This unit)", brief)
        self.write("src/a.txt", "fixed\n")
        self.write(f".geon-kit/items/{item}/units/U2/fix-1.md", "# 조치\n")
        self.assertEqual(self.cli("unit", "fixed", item, "U2")[0], 0)
        self.assertEqual(self.verdict(item, "U2", "PASS")[0], 0)
        self.assertEqual(self.cli("unit", "commit", item, "U2", "-m", "fix: 합계 수정")[0], 0)
        self.assertEqual(self.git("log", "-1", "--format=%s"), "fix: 합계 수정")

    def test_waivers_are_recorded_and_counted(self):
        item = self.ready_item()
        self.assertEqual(self.cli("waiver", "list", item)[1].strip(), "(예외 없음)")
        code, out, _ = self.cli("waiver", "add", item, "--target", "check.integration",
                                "--reason", "로컬에 결제 샌드박스 없음", "--unit", "U1")
        self.assertEqual((code, out.strip()), (0, "waiver: 1"))
        text = (self.item_dir() / "waivers.md").read_text(encoding="utf-8")
        self.assertIn("| 2026-11-24 | check.integration | U1 | 로컬에 결제 샌드박스 없음 |", text)
        self.assertIn("check.integration", self.cli("waiver", "list", item)[1])
        self.assertIn("waivers: 1", self.cli("item", "summary", item)[1])
        self.assertEqual(state.load(self.item_dir())["waivers"][0]["scope"], "U1")

    # R42 (Task 9 deferred line)
    def test_resume_info_sees_a_design_changed_after_approval(self):
        item = self.ready_item()
        self.assertEqual(self.cli("resume-info", item)[1].strip(), "next: U1 start")
        path = self.item_dir() / "design.md"
        approved = path.read_text(encoding="utf-8")
        path.write_text(approved + "\n수정\n", encoding="utf-8")
        self.assertEqual(self.cli("resume-info", item)[1].strip(),
                         "next: design (changed after approval)")
        path.unlink()
        self.assertEqual(self.cli("resume-info", item)[1].strip(),
                         "next: design (changed after approval)")
        path.write_text(approved, encoding="utf-8")
        self.assertEqual(self.cli("resume-info", item)[1].strip(), "next: U1 start")

    # R40 (Task 4 and Task 9 deferred lines)
    def test_report_check_skips_fenced_blocks(self):
        item = self.ready_item()
        path = f".geon-kit/items/{item}/report.md"
        self.write(path, REPORT.replace("## 대응 방안\n\n", "```markdown\n## 대응 방안\n```\n\n"))
        code, _, err = self.cli("item", "report-check", item)
        self.assertEqual(code, 1)
        self.assertIn("report.md: missing '## 대응 방안'", err)
        self.write(path, REPORT.replace("결과: 완료\n", "~~~\n결과: 완료\n~~~\n"))
        code, _, err = self.cli("item", "report-check", item)
        self.assertEqual(code, 1)
        self.assertIn("report.md: result line must be", err)
        self.write(path, REPORT.replace("## 한 일\n\n", "## 한 일\n\n````\n## 다음\n```\n````\n\n"))
        code, _, err = self.cli("item", "report-check", item)
        self.assertEqual(code, 0, err)
