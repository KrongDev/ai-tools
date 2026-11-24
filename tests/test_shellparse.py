import unittest

import helpers  # noqa: F401  (puts the plugin lib on sys.path)
from geon_kit import shellparse


class ShellparseTest(unittest.TestCase):
    def commits(self, command):
        return shellparse.find(command)["commits"]

    def test_commit_variants(self):
        self.assertEqual(self.commits("git commit -m x"), [None])
        self.assertEqual(self.commits("git -C '/tmp/a b' commit -m x"), ["/tmp/a b"])
        self.assertEqual(self.commits("cd sub && git add -A && git commit --amend --no-edit"),
                         ["sub"])
        self.assertEqual(self.commits("GIT_AUTHOR_NAME=x git -c user.name=y commit -m 'a; b'"),
                         [None])
        self.assertEqual(self.commits("git status; git log --grep commit"), [])
        self.assertEqual(self.commits("echo 'git commit'"), [])

    def test_push_waiver_discard(self):
        self.assertEqual(len(shellparse.find("git push -u origin feature/x")["pushes"]), 1)
        self.assertEqual(len(shellparse.find("gh pr create --fill")["pushes"]), 1)
        self.assertEqual(shellparse.find("git stash push")["pushes"], [])
        waiver = shellparse.find('python3 "/p/bin/geon-kit" waiver add W001 '
                                 '--target check.integration --reason "샌드박스 없음"')
        self.assertEqual(waiver["waivers"], [{"item": "W001", "target": "check.integration",
                                              "reason": "샌드박스 없음"}])
        self.assertEqual(shellparse.find("geon-kit unit discard W001 U1 --yes")["discards"],
                         [("W001", "U1")])

    def test_unbalanced_quotes_fall_back_to_cautious_detection(self):
        self.assertEqual(self.commits("git commit -m 'unterminated"), [None])
        self.assertEqual(len(shellparse.find("git push 'oops")["pushes"]), 1)

    def test_wrappers_are_seen_through(self):
        self.assertEqual(self.commits('bash -lc "cd sub && git commit -m x"'), ["sub"])
        self.assertEqual(self.commits("env GIT_AUTHOR_NAME=x git commit -m y"), [None])
        self.assertEqual(len(shellparse.find("command git push")["pushes"]), 1)
        self.assertEqual(self.commits("nohup time git commit -m x"), [None])
        self.assertEqual(self.commits("eval 'git commit -m x'"), [None])
        self.assertEqual(self.commits("cd a && bash -c 'cd b && git commit -m x'"), ["b"])
        self.assertEqual(self.commits("sh -c 'ls'"), [])
