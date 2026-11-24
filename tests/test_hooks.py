import json
import subprocess

from helpers import KitCase, PLUGIN


class HooksTest(KitCase):
    def pre_bash(self, command, cwd=None):
        payload = json.dumps({"tool_name": "Bash", "tool_input": {"command": command},
                              "cwd": str(cwd or self.repo)})
        code, out, _ = self.cli("hook", "pre-bash", stdin=payload)
        return code, (json.loads(out)["hookSpecificOutput"] if out.strip() else None)

    def test_raw_commit_denied_only_in_gated_tree(self):
        item = self.ready_item()
        self.assertEqual(self.pre_bash("git commit -m x"), (0, None))
        self.to_in_qa(item, "U1")
        code, decision = self.pre_bash("git add -A && git commit -m x")
        self.assertEqual((code, decision["permissionDecision"], decision["hookEventName"]),
                         (0, "deny", "PreToolUse"))
        self.assertIn(f"geon-kit unit commit {item} U1", decision["permissionDecisionReason"])
        other = self.tmp / "wt 셋"
        self.git("worktree", "add", "-q", "-b", "other", str(other))
        self.assertEqual(self.pre_bash("git commit -m x", cwd=other), (0, None))
        self.assertEqual(self.pre_bash(f"git -C '{self.repo}' commit -m x",
                                       cwd=other)[1]["permissionDecision"], "deny")

    def test_heredoc_text_mentioning_git_is_silent_in_gated_tree(self):
        item = self.ready_item()
        self.to_in_qa(item, "U1")
        self.assertEqual(self.pre_bash(
            "cat > notes.md <<'EOF'\nDon't run git commit directly\nEOF"), (0, None))
        self.assertEqual(self.pre_bash("echo a#b && git commit -m x")[1]["permissionDecision"],
                         "deny")

    def test_push_asks_with_branch_and_warns_on_protected(self):
        _, decision = self.pre_bash("git push origin work")
        self.assertEqual(decision["permissionDecision"], "ask")
        self.assertIn("브랜치: work", decision["permissionDecisionReason"])
        self.assertNotIn("보호 브랜치", decision["permissionDecisionReason"])
        self.git("switch", "-q", "main")
        self.assertIn("경고: 보호 브랜치입니다.",
                      self.pre_bash("git push")[1]["permissionDecisionReason"])

    def test_waiver_and_discard_ask(self):
        _, decision = self.pre_bash('geon-kit waiver add W001 --target check.integration '
                                    '--reason "샌드박스 없음"')
        self.assertEqual(decision["permissionDecision"], "ask")
        self.assertIn("check.integration — 샌드박스 없음", decision["permissionDecisionReason"])
        _, decision = self.pre_bash("geon-kit unit discard W001 U1 --yes")
        self.assertEqual(decision["permissionDecision"], "ask")
        self.assertIn("W001 U1", decision["permissionDecisionReason"])

    def test_unrelated_malformed_and_non_git_inputs_are_silent(self):
        self.assertEqual(self.pre_bash("ls -la"), (0, None))
        self.assertEqual(self.cli("hook", "pre-bash", stdin="not json")[:2], (0, ""))
        self.assertEqual(self.cli("hook", "pre-bash", stdin="{}")[:2], (0, ""))
        self.assertEqual(self.pre_bash("git commit -m x", cwd=self.home), (0, None))

    def test_session_start_injects_rules_guards_and_work(self):
        item = self.ready_item()
        self.cli("item", "status", item, "IN_PROGRESS")
        self.cli("error", "new", "--item", item, "--unit", "U1", "--stage", "implement",
                 "--title", "t", "--symptom", "s", "--cause", "c", "--fix", "f",
                 "--guard", "마이그레이션 파일을 만들기 전에 최신 번호를 ls로 확인한다",
                 "--scope", "project", "--keywords", "migration")
        code, out, _ = self.cli("hook", "session-start",
                                stdin=json.dumps({"cwd": str(self.repo), "source": "startup"}))
        self.assertEqual(code, 0)
        payload = json.loads(out)["hookSpecificOutput"]
        self.assertEqual(payload["hookEventName"], "SessionStart")
        text = payload["additionalContext"]
        self.assertLessEqual(len(text), 9000)
        self.assertIn("# geon-kit working rules", text)
        self.assertNotIn("description:", text)
        self.assertIn("G-001", text)
        self.assertIn(f"{item} IN_PROGRESS", text)
        self.assertIn(f"/geon-kit:resume {item}", text)

    def test_session_start_outside_git_still_gives_rules(self):
        code, out, _ = self.cli("hook", "session-start",
                                stdin=json.dumps({"cwd": str(self.home)}))
        self.assertEqual(code, 0)
        text = json.loads(out)["hookSpecificOutput"]["additionalContext"]
        self.assertIn("# geon-kit working rules", text)
        self.assertNotIn("Work in progress", text)
        code, out, _ = self.cli("hook", "session-start", stdin="not json")
        self.assertEqual(code, 0)
        self.assertIn("# geon-kit working rules", out)

    def test_wrapper_skips_python_for_unrelated_commands(self):
        payload = json.dumps({"tool_input": {"command": "ls"}, "cwd": str(self.repo)})
        done = subprocess.run(["sh", str(PLUGIN / "hooks" / "pre-bash")], input=payload,
                              capture_output=True, text=True)
        self.assertEqual((done.returncode, done.stdout), (0, ""))
