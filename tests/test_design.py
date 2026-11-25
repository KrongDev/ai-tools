from helpers import KitCase, design_text, plan_text
from geon_kit import design, state


class DesignTest(KitCase):
    def initialized(self):
        self.cli("item", "new", "--title", "t")
        self.assertEqual(self.cli("item", "init", "W001", "--base-branch", "main")[0], 0)
        return "W001"

    def test_check_registers_units(self):
        item = self.initialized()
        self.write(".geon-kit/items/W001/design.md", design_text(item, ["U1", "U2"]))
        code, out, _ = self.cli("design", "check", item)
        self.assertEqual((code, out.strip()), (0, "units: U1,U2"))
        self.assertEqual(state.load(self.item_dir())["units"]["U2"]["title"], "U2 이름")

    def test_check_lists_every_problem(self):
        item = self.initialized()
        text = (design_text(item, ["U1"]).replace("- AC-1: U1 기준\n", "")
                .replace("## 위험과 대응\n\n없음.\n\n", ""))
        self.write(".geon-kit/items/W001/design.md", text)
        code, _, err = self.cli("design", "check", item)
        self.assertEqual(code, 1)
        self.assertIn("design.md: missing section '## 위험과 대응'", err)
        self.assertIn("design.md: U1 has no acceptance criterion (- AC-1: ...)", err)

    def test_unit_section_stops_at_next_unit(self):
        text = design_text("W001", ["U1", "U2"])
        section = design.unit_section(text, "U1")
        self.assertIn("- AC-1: U1 기준", section)
        self.assertNotIn("U2 기준", section)
        self.assertEqual(design.unit_section(text, "U9"), "")

    def test_plan_check_refuses_changed_design_and_big_batches(self):
        item = self.initialized()
        units = ["U1", "U2", "U3", "U4"]
        design_file = self.write(".geon-kit/items/W001/design.md", design_text(item, units))
        self.cli("design", "check", item)
        code, out, _ = self.cli("design", "approve", item)
        self.assertEqual(code, 0)
        self.assertRegex(out, r"approved: [0-9a-f]{12}")
        self.write(".geon-kit/items/W001/plan.md", plan_text(item, units, [units]))
        code, _, err = self.cli("plan", "check", item)
        self.assertEqual(code, 1)
        self.assertIn("plan.md: batch 1 has 4 units (max 3)", err)
        self.write(".geon-kit/items/W001/plan.md",
                   plan_text(item, units, [["U1"], ["U2", "U3"], ["U4"]]))
        code, out, _ = self.cli("plan", "check", item)
        self.assertEqual((code, out.strip()), (0, "batches: U1 | U2,U3 | U4"))
        design_file.write_text(design_file.read_text(encoding="utf-8") + "\n몰래 추가\n",
                               encoding="utf-8")
        code, _, err = self.cli("plan", "check", item)
        self.assertEqual(code, 1)
        self.assertIn("design.md changed after approval", err)

    def test_start_needs_approval_plan_and_earlier_batches(self):
        item = self.initialized()
        self.write(".geon-kit/items/W001/design.md", design_text(item, ["U1", "U2"]))
        self.cli("design", "check", item)
        code, _, err = self.cli("unit", "start", item, "U1")
        self.assertEqual(code, 1)
        self.assertIn("design is not approved", err)
        self.cli("design", "approve", item)
        code, _, err = self.cli("unit", "start", item, "U1")
        self.assertEqual(code, 1)
        self.assertIn("plan is not checked", err)
        self.write(".geon-kit/items/W001/plan.md", plan_text(item, ["U1", "U2"]))
        self.cli("plan", "check", item)
        code, _, err = self.cli("unit", "start", item, "U2")
        self.assertEqual(code, 1)
        self.assertIn("U2 waits for batch 1 (U1 is TODO)", err)
        self.assertEqual(self.cli("unit", "start", item, "U1")[0], 0)

    def test_start_refuses_after_design_change(self):
        item = self.ready_item(["U1"])
        path = self.item_dir() / "design.md"
        path.write_text(path.read_text(encoding="utf-8") + "\n수정\n", encoding="utf-8")
        code, _, err = self.cli("unit", "start", item, "U1")
        self.assertEqual(code, 1)
        self.assertIn("design.md changed after approval", err)

    def test_missing_files(self):
        item = self.initialized()
        code, _, err = self.cli("design", "check", item)
        self.assertEqual((code, "design.md: missing file" in err), (1, True))
        code, _, err = self.cli("plan", "check", item)
        self.assertEqual(code, 1)
        self.write(".geon-kit/items/W001/design.md", design_text(item, ["U1"]))
        self.cli("design", "check", item)
        self.cli("design", "approve", item)
        code, _, err = self.cli("plan", "check", item)
        self.assertEqual((code, "plan.md: missing file" in err), (1, True))

    def test_plan_problems(self):
        item = self.initialized()
        self.write(".geon-kit/items/W001/design.md", design_text(item, ["U1", "U2"]))
        self.cli("design", "check", item)
        self.cli("design", "approve", item)
        text = plan_text(item, ["U1", "U2"], [["U1", "U9"], ["U1"]])
        text = text.replace("### U2 — U2 이름\n\n- 파일: src/U2.txt\n\n", "")
        self.write(".geon-kit/items/W001/plan.md", text)
        code, _, err = self.cli("plan", "check", item)
        self.assertEqual(code, 1)
        for line in ("plan.md: U2 has no plan section", "plan.md: U2 is in no batch",
                     "plan.md: U1 is in more than one batch",
                     "plan.md: unknown unit U9 in batch 1"):
            self.assertIn(line, err)

    def test_recheck_keeps_records_and_drops_removed_todo(self):
        item = self.initialized()
        self.write(".geon-kit/items/W001/design.md", design_text(item, ["U1", "U2"]))
        self.cli("design", "check", item)
        data = state.load(self.item_dir())
        data["units"]["U1"]["status"] = "IN_QA"
        data["units"]["U2"]["status"] = "IN_QA"
        state.save(self.item_dir(), data)
        self.write(".geon-kit/items/W001/design.md", design_text(item, ["U1"]))
        code, _, err = self.cli("design", "check", item)
        self.assertEqual(code, 1)
        self.assertIn("design.md: U2 is IN_QA and cannot be removed", err)
        data["units"]["U2"]["status"] = "TODO"
        state.save(self.item_dir(), data)
        self.assertEqual(self.cli("design", "check", item)[0], 0)
        data = state.load(self.item_dir())
        self.assertEqual(data["units"]["U1"]["status"], "IN_QA")
        self.assertNotIn("U2", data["units"])

    def test_extra_units_are_left_alone(self):
        item = self.ready_item(["U1"])
        data = state.load(self.item_dir())
        data["units"]["X1"] = dict(state._UNIT, title="추가", extra=True)
        data["batches"].append(["X1"])
        state.save(self.item_dir(), data)
        self.assertEqual(self.cli("design", "check", item)[0], 0)
        code, out, _ = self.cli("plan", "check", item)
        self.assertEqual(code, 0)
        data = state.load(self.item_dir())
        self.assertIn("X1", data["units"])
        self.assertIn(["X1"], data["batches"])

    def test_dash_heading_and_hash_over_bytes(self):
        item = self.initialized()
        text = design_text(item, ["U1"]).replace("### U1 — U1 이름", "### U1 - 이름")
        self.write(".geon-kit/items/W001/design.md", text)
        self.assertEqual(self.cli("design", "check", item)[0], 0)
        self.assertEqual(state.load(self.item_dir())["units"]["U1"]["title"], "이름")
        import hashlib
        code, out, _ = self.cli("design", "approve", item)
        want = hashlib.sha256(text.encode("utf-8")).hexdigest()
        self.assertEqual(out.strip(), "approved: " + want[:12])
        self.assertEqual(state.load(self.item_dir())["design"]["sha256"], want)

    def test_start_refuses_unit_added_after_plan_check(self):
        item = self.ready_item(["U1", "U2"])
        self.write(".geon-kit/items/W001/design.md", design_text(item, ["U1", "U2", "U3"]))
        self.assertEqual(self.cli("design", "check", item)[0], 0)
        self.assertEqual(self.cli("design", "approve", item)[0], 0)
        code, _, err = self.cli("unit", "start", item, "U3")
        self.assertEqual(code, 1)
        self.assertIn("plan is not checked", err)

    def test_deeper_headings_stay_inside_unit_section(self):
        item = self.initialized()
        text = design_text(item, ["U1", "U2"]).replace(
            "- AC-1: U1 기준\n", "#### 세부\n\n- AC-1: U1 기준\n")
        section = design.unit_section(text, "U1")
        self.assertIn("- AC-1: U1 기준", section)
        self.assertIn("- 테스트: 단위", section)
        self.assertNotIn("U2 기준", section)
        self.write(".geon-kit/items/W001/design.md", text)
        self.assertEqual(self.cli("design", "check", item)[0], 0)

    def _add_extra(self, item):
        note = self.write("note.md", "통합 실패\n", cwd=self.tmp)
        code, out, err = self.cli("unit", "add", item, "--title", "통합 수정",
                                  "--note-file", str(note))
        assert code == 0, err
        return out.split()[-1]

    def test_extra_unit_starts_while_a_planned_batch_is_todo(self):
        item = self.ready_item(["U1", "U2"])
        self.pass_unit(item, "U1")
        self.cli("unit", "commit", item, "U1", "-m", "feat: x")
        extra = self._add_extra(item)
        code, _, err = self.cli("unit", "start", item, extra)
        self.assertEqual(code, 0, err)
        units = state.load(self.item_dir())["units"]
        self.assertEqual((units["U2"]["status"], units[extra]["status"]), ("TODO", "FIXING"))

    def test_normal_unit_still_waits_beside_an_extra_unit(self):
        item = self.ready_item(["U1", "U2"])
        self._add_extra(item)
        code, _, err = self.cli("unit", "start", item, "U2")
        self.assertEqual(code, 1)
        self.assertIn("U2 waits for batch 1 (U1 is TODO)", err)

    # R40 (Task 4 deferred line, A's triage line 18)
    def test_fenced_blocks_are_not_headings(self):
        item = self.initialized()
        fenced = ("- AC-1: U1 기준\n- 예시 출력:\n\n```markdown\n# 보고\n### 요약\n"
                  "## 위험과 대응\n```\n\n- AC-2: 입력이 비면 `빈 입력`을 내고 1로 끝난다\n")
        text = design_text(item, ["U1", "U2"]).replace("- AC-1: U1 기준\n", fenced)
        section = design.unit_section(text, "U1")
        self.assertIn("### 요약", section)
        self.assertIn("- AC-2: 입력이 비면", section)
        self.assertNotIn("U2 기준", section)
        found = design.sections(text)
        self.assertEqual(list(found), ["배경과 목적", "범위", "현재 코드", "변경 방식", "기능 단위",
                                       "위험과 대응", "열린 질문"])
        self.assertIn("### U2 — U2 이름", found["기능 단위"])
        self.assertEqual(found["위험과 대응"], "없음.")
        self.write(".geon-kit/items/W001/design.md", text)
        self.write(".geon-kit/items/W001/plan.md", plan_text(item, ["U1", "U2"]))
        code, out, err = self.cli("design", "check", item)
        self.assertEqual((code, out.strip()), (0, "units: U1,U2"), err)
        self.cli("design", "approve", item)
        self.assertEqual(self.cli("plan", "check", item)[0], 0)
        self.assertEqual(self.cli("unit", "brief", item, "U1")[0], 0)
        brief = (self.item_dir() / "units" / "U1" / "brief.md").read_text(encoding="utf-8")
        self.assertIn("- AC-2: 입력이 비면 `빈 입력`을 내고 1로 끝난다", brief)
        tilde = design_text(item, ["U1"]).replace(
            "- 테스트: 단위\n", "- 테스트: 단위\n\n~~~\n### U2 — 가짜\n- AC-1: x\n- 테스트: y\n~~~\n")
        self.assertEqual(design._units(tilde, design.UNITS_SECTION), [("U1", "U1 이름")])
        only_fenced = design_text(item, ["U1"]).replace("- AC-1: U1 기준\n",
                                                        "```\n- AC-1: U1 기준\n```\n")
        self.assertIn("design.md: U1 has no acceptance criterion (- AC-1: ...)",
                      design.design_problems(only_fenced))
