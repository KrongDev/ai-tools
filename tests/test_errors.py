from helpers import KitCase
from geon_kit import errors, state


class ErrorsTest(KitCase):
    def new_error(self, item, unit="U1", **over):
        args = {"--stage": "implement", "--title": "없는 API 호출", "--symptom": "컴파일 실패",
                "--cause": "존재하지 않는 메서드를 가정", "--fix": "실제 시그니처 확인 후 수정",
                "--guard": "외부 API를 쓰기 전에 정의를 Grep으로 찾아 시그니처를 확인한다",
                "--scope": "global", "--keywords": "api,시그니처"}
        args.update(over)
        flat = [x for pair in args.items() for x in pair]
        return self.cli("error", "new", "--item", item, "--unit", unit, *flat)

    def test_signature_ignores_paths_and_numbers(self):
        a = errors.signature("src/app/Foo.kt:42:7 error: unresolved reference: bar")
        b = errors.signature("/Users/x/proj/src/app/Foo.kt:99:1 error: unresolved reference: bar")
        self.assertEqual(a, b)
        self.assertNotEqual(a, errors.signature("Foo.kt:1 error: type mismatch"))
        self.assertIsNone(errors.signature("  \n"))

    def test_new_writes_index_and_views(self):
        item = self.ready_item()
        code, out, _ = self.new_error(item)
        self.assertEqual(code, 0)
        self.assertIn("error: E-001", out)
        self.assertIn("guard: G-001", out)
        log = (self.home / "errorlog.md").read_text(encoding="utf-8")
        self.assertIn("## E-001 — 없는 API 호출", log)
        self.assertIn("- 재발 방지 규칙: G-001", log)
        self.assertIn("G-001", (self.home / "guards.md").read_text(encoding="utf-8"))
        self.assertEqual(state.load(self.item_dir())["guards_added"], 1)

    def test_vague_guard_and_cap(self):
        item = self.ready_item(units=("U1", "U2"))
        code, _, err = self.new_error(item, **{"--guard": "앞으로 더 조심해서 구현한다"})
        self.assertEqual(code, 1)
        self.assertIn("guard is not checkable", err)
        for _ in range(5):
            self.assertEqual(self.new_error(item)[0], 0)
        # R29: past the cap the mistake is still recorded, only without a guard
        code, out, err = self.new_error(item, **{"--title": "여섯째 실수", "--keywords": "k6"})
        self.assertEqual(code, 0, err)
        self.assertEqual(out.splitlines(), ["error: E-006", "guard: none (cap reached for W001)"])
        self.assertEqual(state.load(self.item_dir())["guards_added"], 5)
        log = (self.home / "errorlog.md").read_text(encoding="utf-8")
        self.assertIn("## E-006 — 여섯째 실수", log)
        self.assertIn("- 재발 방지 규칙: (없음)", log)
        self.assertNotIn("G-006", (self.home / "guards.md").read_text(encoding="utf-8"))
        self.assertEqual(len(errors.guards_for(self.home, "repo 한글")), 5)
        found = self.cli("error", "find", "--keywords", "k6")[1].splitlines()
        self.assertEqual(found, ["E-006  score=1  여섯째 실수  [guard: none]"])
        # a guard can be attached when the mistake recurs
        code, out, _ = self.cli("error", "recur", "E-006", "--item", item, "--unit", "U2",
                                "--why", "같은 실수", "--guard",
                                "파일을 만들기 전에 같은 이름이 있는지 ls로 확인한다")
        self.assertEqual((code, out.strip()), (0, "count: 2"))
        self.assertIn("## G-006 — [global]", (self.home / "guards.md").read_text(encoding="utf-8"))
        self.assertIn("- 재발 방지 규칙: G-006", (self.home / "errorlog.md").read_text(encoding="utf-8"))
        self.assertEqual(len(errors.guards_for(self.home, "repo 한글")), 6)

    def test_recurrence_counts_other_units_and_escalates_at_three(self):
        item = self.ready_item(units=("U1", "U2", "U3"))
        self.new_error(item, unit="U1")
        code, _, err = self.cli("error", "recur", "E-001", "--item", item, "--unit", "U1",
                                "--why", "같은 단위")
        self.assertEqual(code, 1)
        self.assertIn("same unit: not a recurrence", err)
        code, out, _ = self.cli("error", "recur", "E-001", "--item", item, "--unit", "U2",
                                "--why", "brief에 규칙이 있었는데 건너뜀",
                                "--guard", "외부 API 호출 줄마다 정의 위치를 impl.md에 적는다")
        self.assertEqual((code, out.strip()), (0, "count: 2"))
        self.assertIn("### 재발 (2026-11-24)",
                      (self.home / "errorlog.md").read_text(encoding="utf-8"))
        self.assertIn("정의 위치를 impl.md에 적는다",
                      (self.home / "guards.md").read_text(encoding="utf-8"))
        code, out, _ = self.cli("error", "recur", "E-001", "--item", item, "--unit", "U3",
                                "--why", "또")
        self.assertEqual(code, 3)
        self.assertIn("escalate: E-001 recurred 3 times", out)

    def test_find_and_guard_list_respect_scope_and_relevance(self):
        item = self.ready_item()
        self.assertEqual(self.cli("error", "find", "--keywords", "flyway")[1].strip(),
                         "(후보 없음)")
        self.new_error(item, **{"--scope": "project", "--title": "마이그레이션 번호 충돌",
                                "--keywords": "migration,flyway",
                                "--guard": "마이그레이션 파일을 만들기 전에 최신 번호를 ls로 확인한다"})
        self.new_error(item)
        out = self.cli("error", "find", "--keywords", "flyway")[1]
        self.assertTrue(out.splitlines()[0].startswith("E-001"))
        out = self.cli("guard", "list", "--project", "다른프로젝트")[1]
        self.assertNotIn("G-001", out)
        self.assertIn("G-002 [global]", out)
        out = self.cli("guard", "list", "--project", "repo 한글")[1]
        self.assertIn("G-001 [project:repo 한글]", out)
        self.assertEqual(len(errors.guards_for(self.home, "repo 한글")), 2)
        self.assertIn("G-002", errors.digest(self.home, "다른프로젝트", 2000))

    def test_find_by_signature_and_text_relevance(self):
        item = self.ready_item()
        log = self.write("err.txt", "x\nFoo.kt:42 error: unresolved reference: bar\n")
        self.new_error(item, **{"--error-text-file": str(log)})
        other = self.write("err2.txt", "/a/b/Foo.kt:7 error: unresolved reference: bar\n")
        out = self.cli("error", "find", "--error-text-file", str(other))[1]
        self.assertIn("E-001  score=100", out)
        txt = self.write("t.txt", "시그니처 문제 발생")
        self.assertIn("G-001", self.cli("guard", "list", "--text-file", str(txt))[1])
        self.assertEqual(self.cli("guard", "list", "--project", "x", "--limit", "1")[0], 0)
        self.assertEqual(errors.digest(self.tmp / "nohome", "x", 100), "")
