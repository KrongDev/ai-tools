import os
from unittest import mock

from helpers import KitCase
from geon_kit import protect


class ClassifyTest(KitCase):
    """기록 파일 경로 판정: 흐름이 쓰는 파일은 열고, 명령 전용 기록은 막는다."""

    def setUp(self):
        super().setUp()
        patcher = mock.patch.dict(os.environ, {"GEON_KIT_HOME": str(self.home)})
        patcher.start()
        self.addCleanup(patcher.stop)

    def space(self, rel):
        return self.repo / ".geon-kit" / rel

    def test_records_the_flow_writes_are_free(self):
        """지휘 세션과 에이전트가 쓰는 기록, worktree 아래 제품 코드는 쓸 수 있다."""
        for rel in ["profile.md", "items/W001/design.md", "items/W001/plan.md",
                    "items/W001/report.md", "items/W001/conflict-U2.md",
                    "items/W001/integration-test.md", "items/W001/units/U1/impl.md",
                    "items/W001/units/U1/fix-2.md", "items/W001/units/U1/recheck-1.md",
                    "items/W001/units/U1/commit-hook-1.md", "worktrees/W001-U2/src/a.py"]:
            self.assertEqual(protect.classify(self.space(rel))[0], protect.FREE, rel)

    def test_append_only_records(self):
        """ledger.md와 qa.md는 덧붙이기만 된다."""
        self.assertEqual(protect.classify(self.space("items/W001/ledger.md")),
                         (protect.APPEND, "ledger"))
        self.assertEqual(protect.classify(self.space("items/W001/units/U1/qa.md")),
                         (protect.APPEND, "qa"))

    def test_command_owned_records_are_denied(self):
        """명령만 쓰는 기록과 목록 밖의 공간 경로는 막는다."""
        expected = {"items/W001/state.json": "state", "items/W001/waivers.md": "waivers",
                    "items/W001/baseline/test.txt": "baseline",
                    "items/W001/units/U1/brief.md": "brief",
                    "items/W001/units/U1/answers.md": "answers",
                    "items/W001/units/U1/note.md": "note",
                    "items/W001/units/U1/evidence/qa-1-test.txt": "evidence",
                    "items/W001/units/U1/discarded-1/impl.md": "archive",
                    "items/W001/units/U1/earlier-fixes-1/fix-1.md": "archive",
                    ".gitignore": "root", "": "root", "items": "root",
                    "items/W001/new-file.md": "item", "items/W001/integration.md": "item",
                    "items/W001/units/U1/new.md": "unit",
                    "items/W001/units/U1/integration-1.md": "unit", "items/W001": "space"}
        for rel, kind in expected.items():
            self.assertEqual(protect.classify(self.space(rel)), (protect.DENY, kind), rel)

    def test_evidence_baseline_and_archive_folders_at_any_depth(self):
        """작업 폴더의 evidence/도 단위의 것처럼 검사 근거이고, 근거·기준선·보관 폴더 자체도
        그 종류로 판정한다."""
        expected = {"items/W001/evidence": "evidence",
                    "items/W001/evidence/integration-test.txt": "evidence",
                    "items/W001/evidence/sub/x.txt": "evidence",
                    "items/W001/units/U1/evidence": "evidence",
                    "items/W001/baseline": "baseline",
                    "items/W001/units/U1/discarded-1": "archive"}
        for rel, kind in expected.items():
            self.assertEqual(protect.classify(self.space(rel)), (protect.DENY, kind), rel)

    def test_space_denials_name_what_may_be_written_there(self):
        """목록 밖 경로의 거부 이유는 그 폴더에서 쓸 수 있는 파일이나 만드는 명령을 알려 준다."""
        opening = "geon-kit이 관리하는 기록입니다: %s. "
        for rel, needles in (
                (".gitignore", ["geon-kit profile check", "item init", "profile.md뿐"]),
                ("items/W001/integration.md",
                 ["design.md, plan.md, report.md, conflict-<U>.md, integration-<k>.md, "
                  "ledger.md(덧붙이기만)"]),
                ("items/W001/units/U1/integration-1.md",
                 ["impl.md, fix-<r>.md, recheck-<r>.md, commit-hook-<r>.md, qa.md(덧붙이기만)"]),
                ("items/W001/evidence/x.txt", ["geon-kit capture"])):
            path = self.space(rel)
            reason = protect.deny_reason(path, protect.classify(path)[1])
            self.assertTrue(reason.startswith(opening % path), reason)
            for needle in needles:
                self.assertIn(needle, reason, rel)

    def test_dot_dot_and_symlink_still_land_in_the_space(self):
        """`..`나 심볼릭 링크를 거쳐도 실제 위치로 판정한다."""
        tricky = self.repo / "src" / ".." / ".geon-kit" / "items" / "W001" / "state.json"
        self.assertEqual(protect.classify(tricky)[0], protect.DENY)
        (self.repo / ".geon-kit").mkdir(exist_ok=True)
        (self.tmp / "alias").symlink_to(self.repo / ".geon-kit")
        self.assertEqual(protect.classify(self.tmp / "alias" / "items" / "W001" / "waivers.md"),
                         (protect.DENY, "waivers"))

    def test_personal_space_is_denied_and_not_created(self):
        """개인 공간(GEON_KIT_HOME)은 전부 막고, 판정 중에 폴더를 만들지 않는다."""
        home = self.tmp / "personal"
        with mock.patch.dict(os.environ, {"GEON_KIT_HOME": str(home)}):
            self.assertEqual(protect.classify(home / "items" / "W001.md"),
                             (protect.DENY, "card"))
            self.assertEqual(protect.classify(home / "errors" / "index.json")[1], "errorlog")
            self.assertEqual(protect.classify(home / "guards.md")[1], "errorlog")
        self.assertFalse(home.exists())

    def test_space_folder_matches_in_any_case(self):
        """대소문자를 구분하지 않는 파일 시스템에서 `.GEON-KIT`도 같은 공간이다."""
        self.assertEqual(
            protect.classify(self.repo / ".GEON-KIT" / "items" / "W001" / "waivers.md"),
            (protect.DENY, "waivers"))
        self.assertEqual(protect.classify(self.repo / ".Geon-Kit" / "items" / "W001" / "design.md"),
                         (protect.FREE, "record"))

    def test_paths_outside_any_space_are_free(self):
        """공간 밖의 경로는 판정 대상이 아니다."""
        self.assertEqual(protect.classify(self.repo / "src" / "a.py"), (protect.FREE, ""))

    def test_appends_only(self):
        """새 내용이 현재 내용으로 그대로 시작할 때만 덧붙이기다."""
        self.assertTrue(protect.appends_only("a\nb\n", "a\nb\nc\n"))
        self.assertFalse(protect.appends_only("a\nb\n", "a\nB\nc\n"))
        self.assertFalse(protect.appends_only("a\nb\n", "a \nb\nc\n"))
