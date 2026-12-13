import os
from unittest import mock

from helpers import KitCase
from geon_kit import GeonKitError, paths


class PathsTest(KitCase):
    def test_home_prefers_override_then_env(self):
        os.environ["GEON_KIT_HOME"] = str(self.tmp / "env-home")
        self.addCleanup(os.environ.pop, "GEON_KIT_HOME", None)
        self.assertEqual(paths.home(None), self.tmp / "env-home")
        self.assertTrue((self.tmp / "env-home").is_dir())
        self.assertEqual(paths.home(str(self.home)), self.home)

    def test_project_space_is_self_ignoring(self):
        space = paths.project_space(self.repo, create=True)
        self.assertEqual(space, self.repo / ".geon-kit")
        self.assertEqual((space / ".gitignore").read_text(), "*\n")
        self.assertEqual(self.git("status", "--porcelain"), "")

    def test_linked_worktree_resolves_to_main_root(self):
        wt = self.tmp / "wt 둘"
        self.git("worktree", "add", "-q", "-b", "other", str(wt))
        self.assertEqual(paths.repo_main_root(wt), self.repo)
        self.assertEqual(paths.project_space(wt, create=True), self.repo / ".geon-kit")
        self.assertEqual(paths.project_name(wt), "repo 한글")

    def test_outside_git_repo_raises(self):
        with self.assertRaises(GeonKitError):
            paths.repo_main_root(self.home)

    def test_now_uses_override(self):
        self.assertEqual(paths.now(), "2026-11-24T10:00:00")
        self.assertEqual(paths.today(), "2026-11-24")

    def test_native_turns_git_bash_paths_into_windows_ones(self):
        """Windows에서는 Git Bash 경로(/c/…)와 셸의 ~(HOME)를 Windows 경로로 바꾼다."""
        with mock.patch.object(paths.os, "name", "nt"), \
                mock.patch.dict(os.environ, {"HOME": "C:/Users/me"}):
            self.assertEqual(paths.native("/c/Users/x/a b"), "C:/Users/x/a b")
            self.assertEqual(paths.native("/d"), "D:/")
            self.assertEqual(paths.native("~/.geon-kit"), "C:/Users/me/.geon-kit")
            self.assertEqual(paths.native("C:/x"), "C:/x")
            self.assertEqual(paths.native("rel/x"), "rel/x")
            self.assertEqual(paths.native("//server/share"), "//server/share")

    def test_native_leaves_posix_paths_alone(self):
        """POSIX에서는 ~만 풀고 나머지는 그대로 둔다."""
        with mock.patch.object(paths.os, "name", "posix"):
            self.assertEqual(paths.native("/c/Users/x"), "/c/Users/x")
            self.assertEqual(paths.native("/tmp/a"), "/tmp/a")
