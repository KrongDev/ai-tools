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

    def test_profile_check_creates_the_ignored_space_when_the_profile_is_missing(self):
        """프로필이 없으면 profile check가 주 작업 트리에 .geon-kit/과 `*` 한 줄짜리 .gitignore를
        만든 뒤 exit 3 한다(쓰기 보호가 세션의 .gitignore 쓰기를 막으므로). 작업 트리는 깨끗하다."""
        self.git("worktree", "add", "-q", "-b", "side", str(self.tmp / "side"))
        for repo in (self.tmp / "side", self.repo):
            code, _, err = self.cli("profile", "check", repo=repo)
            self.assertEqual(code, 3, err)
            self.assertIn("profile missing", err)
            self.assertEqual((self.repo / ".geon-kit" / ".gitignore").read_text(encoding="utf-8"),
                             "*\n")
            self.assertEqual(sorted(p.name for p in (self.repo / ".geon-kit").iterdir()),
                             [".gitignore"])
            self.assertEqual(self.git("status", "--porcelain"), "")
        self.assertFalse((self.tmp / "side" / ".geon-kit").exists())

    def test_profile_check_creates_nothing_when_the_profile_exists(self):
        """프로필이 있으면 profile check는 아무것도 만들지 않는다(불완전해도)."""
        ignore = self.repo / ".geon-kit" / ".gitignore"
        for over, code in (({}, 0), ({"base_branch": ""}, 3)):
            self.profile(**over)
            ignore.unlink()
            self.assertEqual(self.cli("profile", "check")[0], code, over)
            self.assertFalse(ignore.exists(), over)
            self.assertEqual(sorted(p.name for p in (self.repo / ".geon-kit").iterdir()),
                             ["profile.md"])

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
        self.git("switch", "-q", "-c", "work2")  # R31: W001's branch stays W001's
        second = self.ready_item(title="둘째")
        self.assertIn("baseline: reused from W001", self.cli("baseline", "run", second)[1])
        self.assertTrue((self.item_dir(second) / "baseline" / "test.txt").exists())

    # R23 (A-I9, BI3): a profile check runs whole, through /bin/sh -c
    def test_capture_check_runs_the_profile_command_whole(self):
        command = "echo build-ok && sh -c 'echo \"1 test FAILED\"; exit 1'"
        self.profile(check_test=command)
        out_file = self.tmp / "ev" / "qa-1-test.txt"
        code, out, err = self.cli("capture", "--check", "test", "--out", str(out_file))
        self.assertEqual(code, 1, err)
        lines = out_file.read_text(encoding="utf-8").splitlines()
        self.assertEqual(lines, ["$ " + command, "build-ok", "1 test FAILED", "EXIT_CODE=1"])
        self.assertEqual(out.splitlines()[-1], "EXIT_CODE=1")

    def test_capture_check_runs_in_cwd_or_at_the_top_level(self):
        self.profile(check_build="pwd -P", check_integration="pwd -P && exit 4")
        sub = self.repo / "app 하위"
        sub.mkdir()
        out_file = self.tmp / "b.txt"
        self.assertEqual(self.cli("capture", "--check", "build", "--out", str(out_file),
                                  "--cwd", str(sub))[0], 0)
        self.assertEqual(out_file.read_text(encoding="utf-8").splitlines()[1], str(sub))
        self.assertEqual(self.cli("capture", "--check", "build", "--out", str(out_file),
                                  repo=sub)[0], 0)
        self.assertEqual(out_file.read_text(encoding="utf-8").splitlines()[1], str(self.repo))
        code, _, _ = self.cli("capture", "--check", "integration", "--out", str(out_file))
        self.assertEqual(code, 4)
        self.assertTrue(out_file.read_text(encoding="utf-8").endswith("EXIT_CODE=4\n"))

    def test_capture_check_refusals(self):
        self.ready_item()
        out_file = self.tmp / "c.txt"
        self.assert_refused(("capture", "--check", "test", "--out", str(out_file)), 3,
                            "profile missing")
        self.profile(check_lint="")
        for name in ("lint", "nosuch"):
            self.assert_refused(("capture", "--check", name, "--out", str(out_file)), 1,
                                "geon-kit: check.%s is not set" % name)
        self.assert_refused(("capture", "--check", "test", "--out", str(out_file), "--", "true"),
                            2, "--check and a command after -- cannot be used together")
        self.assertFalse(out_file.exists())
