import json

from helpers import KitCase
from geon_kit import state


class CaptureTest(KitCase):
    def test_capture_records_output_and_exit_code(self):
        out_file = self.tmp / "ev" / "t.txt"
        code, out, _ = self.cli("capture", "--out", str(out_file), "--",
                                "echo 하나; echo 둘 >&2; exit 3")
        self.assertEqual(code, 3)
        text = out_file.read_text(encoding="utf-8")
        self.assertIn("하나", text)
        self.assertIn("둘", text)
        self.assertTrue(text.endswith("EXIT_CODE=3\n"))
        self.assertIn("EXIT_CODE=3", out)

    def test_capture_vector_form_and_missing_command(self):
        f = self.tmp / "v.txt"
        self.assertEqual(self.cli("capture", "--out", str(f), "--", "git", "--version")[0], 0)
        self.assertEqual(self.cli("capture", "--out", str(f), "--",
                                  "no-such-command-geon-kit", "x")[0], 127)

    def test_profile_check(self):
        code, _, err = self.cli("profile", "check")
        self.assertEqual(code, 3)
        self.assertIn("profile missing", err)
        self.profile(base_branch="", check_test="")
        code, _, err = self.cli("profile", "check")
        self.assertEqual(code, 3)
        self.assertIn("profile incomplete: base_branch, check.build or check.test", err)
        self.profile()
        self.assertEqual(self.cli("profile", "check")[1].strip(), "profile: ok")
        self.assertEqual(self.cli("profile", "get", "check.test")[1].strip(), "true")

    def test_init_reads_protected_branches_from_profile(self):
        self.profile(protected_branches="main,work")
        self.cli("item", "new", "--title", "t")
        code, _, err = self.cli("item", "init", "W001", "--base-branch", "main")
        self.assertEqual(code, 3)
        self.assertIn("on protected branch: work", err)

    def test_baseline_records_failures_and_is_reused(self):
        self.profile(check_lint="true", check_test="echo 'FAILED test_old'; exit 1")
        item = self.ready_item()
        code, out, _ = self.cli("baseline", "run", item)
        self.assertEqual(code, 0)
        self.assertIn("lint=0", out)
        self.assertIn("test=1", out)
        base = self.item_dir() / "baseline"
        summary = json.loads((base / "summary.json").read_text())
        self.assertEqual(summary["sha"], self.git("rev-parse", "HEAD"))
        self.assertEqual(summary["checks"]["test"]["exit"], 1)
        self.assertIn("FAILED test_old", (base / "test.txt").read_text())
        self.assertEqual(state.load(self.item_dir())["baseline"]["failed"], ["test"])
        self.assertEqual(self.cli("item", "status", item, "DROPPED")[0], 0)
        second = self.ready_item(title="둘째")
        self.assertIn("baseline: reused from W001", self.cli("baseline", "run", second)[1])
        self.assertTrue((self.item_dir(second) / "baseline" / "test.txt").exists())
