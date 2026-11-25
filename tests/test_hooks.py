import json
import os
import shutil
import subprocess
import tempfile
from pathlib import Path
from unittest import mock

from helpers import KitCase, PLUGIN

KIT = 'python3 "/p/bin/geon-kit"'
NOT_PASSED = "아직 QA를 통과하지 않았으므로 통과할 때까지 이 작업 트리에서는 아무것도 커밋할 수 없습니다"
WARNING = "경고: 보호 브랜치입니다."


class HooksTest(KitCase):
    def pre_bash(self, command, cwd=None):
        payload = json.dumps({"tool_name": "Bash", "tool_input": {"command": command},
                              "cwd": str(cwd or self.repo)})
        code, out, _ = self.cli("hook", "pre-bash", stdin=payload)
        return code, (json.loads(out)["hookSpecificOutput"] if out.strip() else None)

    def reason(self, command, cwd=None, expect="ask"):
        code, decision = self.pre_bash(command, cwd)
        self.assertEqual(code, 0)
        self.assertIsNotNone(decision, command)
        self.assertEqual(decision["permissionDecision"], expect, decision)
        return decision["permissionDecisionReason"]

    def records(self, item):
        folder = self.item_dir(item)
        return (folder / "state.json").read_bytes(), (folder / "ledger.md").read_bytes()

    def other_repo(self):
        other = self.tmp / "other"
        other.mkdir()
        self.git("init", "-q", cwd=other)
        return other

    def neutral_link(self):
        """A path to the repository that holds neither `git` nor `geon-kit`."""
        base = Path(tempfile.mkdtemp(prefix="hookcwd-")).resolve()
        self.addCleanup(shutil.rmtree, str(base), True)
        link = base / "r"
        link.symlink_to(self.repo)
        if any(word in str(link) for word in ("git", "geon-kit", "gh ", "waiver", "discard")):
            self.skipTest("the temp folder path holds a word the wrapper looks for")
        return link

    def wrapper(self, command, cwd, env=None):
        """Run `sh hooks/pre-bash` as Claude Code does; returns (exit code, stdout)."""
        payload = json.dumps({"tool_name": "Bash", "tool_input": {"command": command},
                              "cwd": str(cwd)}, ensure_ascii=False)
        done = subprocess.run(["sh", str(PLUGIN / "hooks" / "pre-bash")],
                              input=payload.encode("utf-8"), capture_output=True, env=env)
        return done.returncode, done.stdout.decode("utf-8", "replace")

    def wrapper_decision(self, command, cwd, env=None):
        code, out = self.wrapper(command, cwd, env)
        self.assertEqual(code, 0)
        self.assertTrue(out.strip(), "no hook output for: %s" % command)
        return json.loads(out)["hookSpecificOutput"]["permissionDecision"]

    def test_raw_commit_denied_only_in_gated_tree(self):
        item = self.ready_item()
        self.assertEqual(self.pre_bash("git commit -m x"), (0, None))
        self.to_in_qa(item, "U1")
        code, decision = self.pre_bash("git add -A && git commit -m x")
        self.assertEqual((code, decision["permissionDecision"], decision["hookEventName"]),
                         (0, "deny", "PreToolUse"))
        self.assertIn(f"{item}-U1(IN_QA)", decision["permissionDecisionReason"])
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
        self.assertEqual(self.pre_bash("ls 'unterminated"), (0, None))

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

    # C1
    def test_line_continuation_does_not_hide_a_commit_or_a_push(self):
        item = self.ready_item()
        self.to_in_qa(item, "U1")
        reason = self.reason("git add -A && \\\n  git commit -m wip", expect="deny")
        self.assertIn(f"{item}-U1(IN_QA)", reason)
        self.assertIn("브랜치: work", self.reason("cd . && \\\ngit push -u origin work"))

    # A-C1
    def test_comment_line_with_a_quote_does_not_hide_a_waiver_or_a_commit(self):
        item = self.ready_item()
        self.to_in_qa(item, "U1")
        reason = self.reason(f"cd '{self.repo}'\n# record the user's waiver\n{KIT} waiver add "
                             f'{item} --target check.test --reason "flaky"')
        self.assertIn("check.test — flaky", reason)
        self.reason(f"cd '{self.repo}'\n# it's ready\ngit add -A && git commit -m wip",
                    cwd=self.home, expect="deny")

    def test_unreadable_command_asks_unless_it_is_denied(self):
        item = self.ready_item()
        self.to_in_qa(item, "U1")
        self.reason("git commit -m 'unterminated", expect="deny")
        self.assertIn("읽지 못했습니다", self.reason("git commit -m 'unterminated", cwd=self.home))
        self.assertIn("읽지 못했습니다", self.reason(f"{KIT} unit discard {item} U1 --yes 'oops"))

    # R28
    def test_wrapped_and_nested_commits_are_denied(self):
        item = self.ready_item()
        self.to_in_qa(item, "U1")
        other = self.other_repo()
        for command in (f"{KIT} capture --out c.txt -- 'git add -A && git commit -qm wip'",
                        "timeout 60 git commit -am wip",
                        f"(cd '{other}' && git status) && git commit -am x",
                        'echo "$(git commit -am x)"',
                        "bash -o pipefail -c 'git commit -am x'",
                        "n=$((1<<2))\necho $n\ngit commit -am y",
                        "cat > n.txt <<END-OF-FILE\nx\nEND-OF-FILE\ngit commit -am y",
                        f"false && cd '{other}'; git commit -am x"):
            self.reason(command, expect="deny")
        self.reason(f"cd '{other}'; cd '{self.repo}' && git commit -am x", cwd=other, expect="deny")

    def test_unknown_commit_tree_asks(self):
        self.ready_item()
        reason = self.reason('cd "$SOME_REPO" && git commit -am x')
        self.assertIn("$SOME_REPO", reason)
        self.assertEqual(self.pre_bash(f'R="{self.repo}"; cd "$R" && git commit -am x'), (0, None))

    # BI10
    def test_approvals_through_a_variable_path_ask(self):
        self.assertIn("test — r", self.reason(
            "P=/p/bin/geon-kit; python3 $P waiver add W001 --target test --reason r"))
        self.assertIn("W001 U1", self.reason(
            'P=/p/bin/geon-kit; python3 "$P" unit discard W001 U1 --yes'))
        self.assertIn("test — r", self.reason("$K waiver add W001 --target test --reason r"))

    # R37
    def test_reset_rounds_asks_and_design_approve_does_not(self):
        reason = self.reason(f"{KIT} unit unblock W001 U1 --to FIXING --reset-rounds")
        self.assertIn("W001 U1", reason)
        self.assertIn("3회", reason)
        self.assertIn("다시 시도하기로", reason)
        self.assertEqual(self.pre_bash(f"{KIT} unit unblock W001 U1 --to FIXING"), (0, None))
        self.assertEqual(self.pre_bash(f"{KIT} design approve W001"), (0, None))

    # R35
    def test_push_names_every_destination(self):
        for command, names, warned in (("git push origin main", "main", True),
                                       ("git push origin HEAD:main", "main", True),
                                       ("git push --force origin work:master", "master", True),
                                       ("git push -u origin HEAD", "work", False),
                                       ("git push origin work && git push origin main",
                                        "work, main", True),
                                       ("git push --all origin", "--all", True),
                                       ('git push -u origin "$(git branch --show-current)"',
                                        "$(git branch --show-current)", True)):
            reason = self.reason(command)
            self.assertIn(f"(브랜치: {names})", reason, command)
            self.assertEqual(WARNING in reason, warned, command)
        reason = self.reason(f"git -C '{self.repo}' push origin main", cwd=self.home)
        self.assertIn("(브랜치: main)", reason)
        self.assertIn(WARNING, reason)
        reason = self.reason(f"cd '{self.repo}' && git push", cwd=self.home)
        self.assertIn("(브랜치: work)", reason)

    def test_protected_always_holds_main_master_and_the_base_branch(self):
        from geon_kit import profile
        self.profile(protected_branches="", base_branch="develop")
        self.assertEqual(profile.protected(self.repo), ["main", "master", "develop"])
        self.assertIn(WARNING, self.reason("git push origin develop"))
        self.git("switch", "-q", "main")
        self.assertIn(WARNING, self.reason("git push origin main"))
        self.profile(protected_branches="release, main", base_branch="main")
        self.assertEqual(profile.protected(self.repo), ["main", "master", "release"])

    # Task 14 deferred line 7
    def test_deny_reason_depends_on_the_unit_status(self):
        item = self.ready_item()
        self.cli("unit", "start", item, "U1")
        seen = []

        def denied(status):
            before = self.records(item)
            reason = self.reason("git commit -am x", expect="deny")
            self.assertEqual(self.records(item), before)
            self.assertIn(f"{item}-U1({status})", reason)
            seen.append(status)
            return reason

        reason = denied("IMPLEMENTING")
        self.assertIn(NOT_PASSED, reason)
        self.assertNotIn("unit commit", reason)
        self.write("src/a.txt", "one\n")
        self.write(f".geon-kit/items/{item}/units/U1/impl.md", "# 구현 보고\n")
        self.cli("unit", "submit", item, "U1")
        self.assertIn(NOT_PASSED, denied("IN_QA"))
        self.verdict(item, "U1", "FAIL")
        self.assertIn(NOT_PASSED, denied("FIXING"))
        self.write(f".geon-kit/items/{item}/units/U1/fix-1.md", "# 조치\n")
        self.cli("unit", "fixed", item, "U1")
        self.verdict(item, "U1", "PASS")
        self.assertIn(f"'geon-kit unit commit {item} U1 -m …'", denied("PASSED"))
        self.cli("unit", "block", item, "U1", "--reason", "r")
        reason = denied("BLOCKED")
        for text in ("막힌 단위", "사용자가 정합니다", "park", "discard"):
            self.assertIn(text, reason)
        self.assertNotIn("unit commit", reason)
        self.assertEqual(seen, ["IMPLEMENTING", "IN_QA", "FIXING", "PASSED", "BLOCKED"])

    # R39
    def test_discard_ask_lists_what_will_be_deleted(self):
        item = self.ready_item()
        self.to_in_qa(item, "U1")
        self.write("README.md", "# changed\n")
        self.cli("unit", "block", item, "U1", "--reason", "r")
        before = self.records(item)
        reason = self.reason(f"{KIT} unit discard {item} U1 --yes")
        self.assertEqual(self.records(item), before)
        self.assertIn(f"{item} U1", reason)
        self.assertIn("M README.md", reason)
        self.assertIn("?? src/", reason)
        self.assertNotRegex(reason, r"외 \d+개")
        for number in range(25):
            self.write(f"f{number:02d}.txt", "x\n")
        reason = self.reason(f"{KIT} unit discard {item} U1 --yes")
        self.assertIn("외 7개", reason)
        self.assertNotIn("f24.txt", reason)
        code, _, err = self.cli("unit", "park", item, "U1")
        self.assertEqual(code, 0, err)
        reason = self.reason(f"cd '{self.repo}' && {KIT} unit discard {item} U1 --yes",
                             cwd=self.home)
        self.assertIn("작업 트리는 건드리지 않습니다", reason)
        self.assertNotIn("README.md", reason)

    def test_discard_ask_for_a_worktree_unit(self):
        item = self.ready_item(units=("U1", "U2"), batches=[["U1", "U2"]])
        code, _, err = self.cli("unit", "start", item, "U2", "--worktree")
        self.assertEqual(code, 0, err)
        self.cli("unit", "block", item, "U2", "--reason", "r")
        reason = self.reason(f"{KIT} unit discard {item} U2 --yes")
        self.assertIn("worktree", reason)
        self.assertIn(f"geon-kit/{item}-U2", reason)

    # A-M1
    def test_gate_survives_a_non_utf8_locale(self):
        item = self.ready_item()
        self.to_in_qa(item, "U1")
        env = {key: value for key, value in os.environ.items()
               if key not in ("LANG", "LC_ALL", "LC_CTYPE", "PYTHONIOENCODING", "PYTHONUTF8")}
        env["LC_ALL"] = "en_US.ISO8859-1"
        self.assertEqual(self.wrapper_decision("git commit -am x", self.repo, env), "deny")

    # A-I6, hook side
    def test_wrapper_skips_python_for_unrelated_commands(self):
        link = self.neutral_link()
        fake = self.tmp / "fakebin"
        fake.mkdir()
        (fake / "python3").write_text("#!/bin/sh\necho PYTHON-RAN\n", encoding="utf-8")
        (fake / "python3").chmod(0o755)
        env = dict(os.environ, PATH=f"{fake}{os.pathsep}{os.environ.get('PATH', '')}")
        self.assertEqual(self.wrapper("ls -la", link, env), (0, ""))
        self.assertIn("PYTHON-RAN", self.wrapper("git status", link, env)[1])

    def test_wrapper_denies_a_gated_commit(self):
        item = self.ready_item()
        self.to_in_qa(item, "U1")
        self.assertEqual(self.wrapper_decision("git commit -am x", self.neutral_link()), "deny")

    def test_wrapper_asks_for_approvals_through_a_variable(self):
        link = self.neutral_link()
        for command in ("$K waiver add W001 --target test --reason r",
                        "$K unit discard W001 U1 --yes",
                        "$K unit unblock W001 U1 --to FIXING --reset-rounds"):
            self.assertEqual(self.wrapper_decision(command, link), "ask", command)

    def test_second_commit_of_a_command_is_checked(self):
        item = self.ready_item()
        self.to_in_qa(item, "U1")
        other = self.other_repo()
        reason = self.reason(f"git commit -m a; cd '{self.repo}' && git commit -m b", cwd=other,
                             expect="deny")
        self.assertIn(f"{item}-U1(IN_QA)", reason)

    def test_gate_error_asks(self):
        item = self.ready_item()
        self.to_in_qa(item, "U1")
        with mock.patch("geon_kit.gate.blocking_unit", side_effect=RuntimeError("boom")):
            reason = self.reason("git commit -am x")
        self.assertIn("geon-kit 게이트 오류: boom", reason)
