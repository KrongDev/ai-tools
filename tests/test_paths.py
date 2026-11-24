import os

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
