import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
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
        env = {key: value for key, value in os.environ.items() if key != "GEON_KIT_HOME"}
        env["PATH"] = f"{fake}{os.pathsep}{os.environ.get('PATH', '')}"
        # Named outright too: on Windows the launcher keeps the Python it found earlier.
        env["GEON_KIT_PYTHON"] = str(fake / "python3")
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

    # ---- write guard ----

    def pre_write(self, tool, tool_input, cwd=None):
        """Run `hook pre-write` for a write-tool call; returns (exit code, decision or None)."""
        payload = json.dumps({"tool_name": tool, "tool_input": tool_input,
                              "cwd": str(cwd or self.repo)})
        code, out, _ = self.cli("hook", "pre-write", stdin=payload)
        return code, (json.loads(out)["hookSpecificOutput"] if out.strip() else None)

    def write_decision(self, tool, tool_input, cwd=None):
        code, decision = self.pre_write(tool, tool_input, cwd)
        self.assertEqual(code, 0)
        self.assertIsNotNone(decision, tool_input)
        self.assertEqual(decision["hookEventName"], "PreToolUse")
        return decision["permissionDecision"], decision["permissionDecisionReason"]

    def space_file(self, rel):
        return self.repo / ".geon-kit" / rel

    def test_write_to_waivers_is_denied(self):
        """waivers.md를 Write로 쓰면 막고, waiver add 명령을 알려 준다."""
        decision, reason = self.write_decision("Write", {
            "file_path": str(self.space_file("items/W001/waivers.md")), "content": "x\n"})
        self.assertEqual(decision, "deny")
        self.assertIn("geon-kit waiver add", reason)

    def test_write_to_design_is_silent(self):
        """흐름이 쓰는 design.md는 아무것도 묻지 않는다."""
        self.assertEqual(self.pre_write("Write", {
            "file_path": str(self.space_file("items/W001/design.md")), "content": "# 설계\n"}),
            (0, None))

    def test_ledger_append_by_write_and_edit_is_allowed(self):
        """ledger.md 끝에 덧붙이는 Write와 Edit은 통과한다."""
        old = "# 진행 기록 — W001\n- a\n"
        ledger = self.write(".geon-kit/items/W001/ledger.md", old)
        self.assertEqual(self.pre_write("Write", {"file_path": str(ledger),
                                                  "content": old + "- b\n"}), (0, None))
        self.assertEqual(self.pre_write("Edit", {"file_path": str(ledger), "old_string": "- a\n",
                                                 "new_string": "- a\n- b\n"}), (0, None))

    def test_ledger_rewrite_is_denied_with_how_to_append(self):
        """ledger.md의 기존 내용을 바꾸면 막고, 덧붙이는 방법을 알려 준다."""
        ledger = self.write(".geon-kit/items/W001/ledger.md", "# 진행 기록 — W001\n- a\n")
        decision, reason = self.write_decision("Edit", {
            "file_path": str(ledger), "old_string": "- a", "new_string": "- x"})
        self.assertEqual(decision, "deny")
        self.assertIn("덧붙이기만", reason)
        self.assertIn("cat >>", reason)
        decision, _ = self.write_decision("Write", {
            "file_path": str(ledger), "content": "#  진행 기록 — W001\n- a\n- b\n"})
        self.assertEqual(decision, "deny")

    def test_multiedit_on_qa_checks_the_combined_result(self):
        """qa.md의 MultiEdit은 바꾸기를 차례로 적용한 결과로 판정한다."""
        old = "## Attempt 1 — 2026-11-24 — FAIL\n\n- 테스트 실패\n"
        qa = self.write(".geon-kit/items/W001/units/U1/qa.md", old)
        second = "## Attempt 2 — 2026-11-24 — PASS\n"
        appends = [{"old_string": "- 테스트 실패\n", "new_string": "- 테스트 실패\n\n" + second},
                   {"old_string": second, "new_string": second + "\n- 모두 통과\n"}]
        self.assertEqual(self.pre_write("MultiEdit", {"file_path": str(qa), "edits": appends}),
                         (0, None))
        rewrites = [appends[0],
                    {"old_string": "## Attempt 1 — 2026-11-24 — FAIL",
                     "new_string": "## Attempt 1 — 2026-11-24 — PASS"}]
        decision, reason = self.write_decision("MultiEdit", {"file_path": str(qa),
                                                             "edits": rewrites})
        self.assertEqual(decision, "deny")
        self.assertIn("덧붙이기만", reason)

    def test_worktree_and_unrelated_paths_are_silent(self):
        """worktree 아래 제품 코드와 공간 밖의 파일은 아무것도 묻지 않는다."""
        for path in (self.space_file("worktrees/W001-U2/src/a.py"), self.repo / "src" / "a.py"):
            self.assertEqual(self.pre_write("Write", {"file_path": str(path), "content": "x\n"}),
                             (0, None), path)

    def test_profile_draft_in_a_fresh_repository_is_allowed(self):
        """`.geon-kit/`이 없는 새 저장소: profile check가 공간을 만든 뒤 profile.md를 Write로
        쓸 수 있다. 세션이 .gitignore를 직접 쓰는 것은 여전히 막는다."""
        self.assertFalse(self.space_file("").exists())
        self.assertEqual(self.cli("profile", "check")[0], 3)
        self.assertEqual(self.pre_write("Write", {"file_path": str(self.space_file("profile.md")),
                                                  "content": "---\nname: practice\n---\n"}),
                         (0, None))
        decision, _ = self.write_decision("Write", {"file_path": str(self.space_file(".gitignore")),
                                                    "content": "*\n"})
        self.assertEqual(decision, "deny")

    def test_unlisted_record_names_point_to_the_allowed_names(self):
        """목록 밖 이름의 기록 파일은 거부하되, 그 폴더에서 쓸 수 있는 이름을 알려 준다.
        작업 폴더의 evidence/ 쓰기는 capture를 알려 준다."""
        decision, reason = self.write_decision("Write", {
            "file_path": str(self.item_dir() / "integration.md"), "content": "x\n"})
        self.assertEqual(decision, "deny")
        self.assertIn("integration-<k>.md", reason)
        reason = self.reason("echo x > .geon-kit/items/W001/evidence/integration-test.txt",
                             expect="deny")
        self.assertIn("geon-kit capture", reason)

    def test_relative_path_resolves_against_cwd(self):
        """상대 경로는 입력의 cwd 기준으로 푼다."""
        decision, reason = self.write_decision("Write", {
            "file_path": ".geon-kit/items/W001/state.json", "content": "{}\n"}, cwd=self.repo)
        self.assertEqual(decision, "deny")
        self.assertIn("명령으로만 바뀝니다", reason)

    def test_personal_space_card_is_denied(self):
        """개인 공간의 작업 카드는 Edit으로 고칠 수 없다."""
        card = self.home / "items" / "W001.md"
        with mock.patch.dict(os.environ, {"GEON_KIT_HOME": str(self.home)}):
            decision, reason = self.write_decision("Edit", {
                "file_path": str(card), "old_string": "TODO", "new_string": "DONE"})
        self.assertEqual(decision, "deny")
        self.assertIn("item new / item status", reason)

    def test_pre_write_ignores_broken_input(self):
        """깨진 입력이나 경로가 없는 입력에는 아무것도 내지 않는다."""
        for stdin in ("not json", "{}", json.dumps({"tool_name": "Write", "cwd": str(self.repo)})):
            self.assertEqual(self.cli("hook", "pre-write", stdin=stdin)[:2], (0, ""), stdin)

    def test_write_guard_error_on_a_protected_path_asks(self):
        """보호 대상으로 판정한 뒤 내부 오류가 나면 묻는다."""
        ledger = self.write(".geon-kit/items/W001/ledger.md", "- a\n")
        with mock.patch("geon_kit.protect.appends_only", side_effect=RuntimeError("boom")):
            decision, reason = self.write_decision("Write", {"file_path": str(ledger),
                                                             "content": "- a\n- b\n"})
        self.assertEqual(decision, "ask")
        self.assertIn("geon-kit 쓰기 보호 오류: boom", reason)

    def test_write_guard_error_before_a_verdict_asks_only_for_a_space_path(self):
        """판정 전에 내부 오류가 나면 경로 글자가 기록 공간(프로젝트 공간, 개인 공간)을
        가리킬 때만 묻고, 아니면 조용하다(pre_bash와 같은 원칙)."""
        with mock.patch("geon_kit.protect.classify", side_effect=RuntimeError("boom")):
            asked = [self.write_decision("Write", {"file_path": str(self.space_file(
                         "items/W001/state.json")), "content": "{}\n"}),
                     self.write_decision("Edit", {"file_path": ".geon-kit/items/W001/waivers.md",
                                                  "old_string": "a", "new_string": "b"}),
                     self.write_decision("Write", {"file_path": "items/W001.md", "content": "x\n"},
                                         cwd=self.home)]
            self.assertEqual(self.pre_write("Write", {"file_path": str(self.repo / "src" / "a.py"),
                                                      "content": "x\n"}), (0, None))
        for decision, reason in asked:
            self.assertEqual(decision, "ask")
            self.assertIn("geon-kit 쓰기 보호 오류: boom", reason)

    def write_wrapper(self, tool_input, cwd, env):
        """Run `sh hooks/pre-write` as Claude Code does; returns (exit code, stdout)."""
        payload = json.dumps({"tool_input": tool_input, "cwd": str(cwd)}, ensure_ascii=False)
        done = subprocess.run(["sh", str(PLUGIN / "hooks" / "pre-write")],
                              input=payload.encode("utf-8"), capture_output=True, env=env)
        return done.returncode, done.stdout.decode("utf-8", "replace")

    def test_pre_write_wrapper_skips_python_for_unrelated_paths(self):
        """관계없는 경로에는 Python을 띄우지 않고, 공간 경로에만 띄운다."""
        fake = self.tmp / "fakebin"
        fake.mkdir()
        (fake / "python3").write_text("#!/bin/sh\necho PYTHON-RAN\n", encoding="utf-8")
        (fake / "python3").chmod(0o755)
        env = {key: value for key, value in os.environ.items() if key != "GEON_KIT_HOME"}
        env["PATH"] = f"{fake}{os.pathsep}{os.environ.get('PATH', '')}"
        # Named outright too: on Windows the launcher keeps the Python it found earlier.
        env["GEON_KIT_PYTHON"] = str(fake / "python3")
        self.assertEqual(self.write_wrapper({"file_path": "/tmp/x/a.py"}, "/tmp/x", env), (0, ""))
        self.assertEqual(self.write_wrapper({"file_path": "/tmp/x/a.py"}, "/tmp/x",
                                            dict(env, GEON_KIT_HOME="")), (0, ""))
        self.assertIn("PYTHON-RAN", self.write_wrapper(
            {"file_path": "/tmp/x/.geon-kit/items/W001/state.json"}, "/tmp/x", env)[1])
        self.assertIn("PYTHON-RAN", self.write_wrapper(
            {"file_path": "/tmp/kit-home/items/W001.md"}, "/tmp/x",
            dict(env, GEON_KIT_HOME="/tmp/kit-home"))[1])
        self.assertIn("PYTHON-RAN", self.write_wrapper(
            {"file_path": "/tmp/x/.GEON-KIT/items/W001/waivers.md"}, "/tmp/x", env)[1])
        self.assertIn("PYTHON-RAN", self.write_wrapper(
            {"file_path": "/tmp/fake-home/kit/items/W001.md"}, "/tmp/x",
            dict(env, HOME="/tmp/fake-home", GEON_KIT_HOME="~/kit"))[1])

    def test_pre_write_wrapper_denies_a_command_owned_record(self):
        """감싸는 sh를 거쳐도 명령 전용 기록은 막힌다."""
        code, out = self.write_wrapper(
            {"file_path": str(self.space_file("items/W001/waivers.md")), "content": "x\n"},
            self.repo, dict(os.environ, GEON_KIT_HOME=str(self.home)))
        self.assertEqual(code, 0)
        self.assertEqual(json.loads(out)["hookSpecificOutput"]["permissionDecision"], "deny")

    def test_edit_whose_old_string_is_not_literally_in_an_append_only_record_is_denied(self):
        """덧붙이기 전용 기록에서 old_string이 글자 그대로 없으면 막는다(도구는 따옴표·줄바꿈을 맞춰 고쳐 쓸 수 있다)."""
        qa = self.write(".geon-kit/items/W001/units/U1/qa.md",
                        '## Attempt 1 — 2026-11-24 — FAIL\n\n- 결과: "FAIL"\n')
        decision, reason = self.write_decision("Edit", {
            "file_path": str(qa), "old_string": "- 결과: “FAIL”", "new_string": "- 결과: “PASS”"})
        self.assertEqual(decision, "deny")
        self.assertIn("덧붙이기만", reason)
        decision, _ = self.write_decision("MultiEdit", {"file_path": str(qa), "edits": [
            {"old_string": '"FAIL"\n', "new_string": '"FAIL"\n\n## Attempt 2\n'},
            {"old_string": "## Attempt 1 - 2026-11-24 - FAIL",
             "new_string": "## Attempt 1 - 2026-11-24 - PASS"}]})
        self.assertEqual(decision, "deny")
        ledger = self.item_dir() / "ledger.md"
        ledger.write_bytes("- a\r\n".encode("utf-8"))
        decision, _ = self.write_decision("Edit", {"file_path": str(ledger), "old_string": "- a\n",
                                                   "new_string": "- x\n"})
        self.assertEqual(decision, "deny")

    def test_dot_dot_is_folded_before_symlinks_as_the_tool_does(self):
        """도구는 `..`를 글자로 접은 뒤 쓰므로, worktree 안 링크를 거친 `..`도 그 결과로 판정한다."""
        worktree = self.space_file("worktrees/W001-U2")
        (worktree / "a" / "b" / "c").mkdir(parents=True)
        (worktree / "link").symlink_to(worktree / "a" / "b" / "c")
        path = str(worktree / "link") + "/../../../items/W001/state.json"
        decision, reason = self.write_decision("Write", {"file_path": path, "content": "{}\n"})
        self.assertEqual(decision, "deny")
        self.assertIn(str(self.item_dir() / "state.json"), reason)

    # ---- write guard, Bash side ----

    def test_bash_append_to_waivers_is_denied(self):
        """Bash로 waivers.md에 덧붙여도 막고, waiver add 명령을 알려 준다."""
        reason = self.reason('echo "| x |" >> .geon-kit/items/W001/waivers.md', expect="deny")
        self.assertIn("geon-kit waiver add", reason)

    def test_bash_append_to_ledger_is_silent_but_overwrite_is_denied(self):
        """ledger.md는 >>로 덧붙이면 조용하고, 이미 있는 ledger.md를 >로 고쳐 쓰면 막는다."""
        self.assertEqual(self.pre_bash("cat >> .geon-kit/items/W001/ledger.md <<'EOF'\n- a\nEOF"),
                         (0, None))
        self.write(".geon-kit/items/W001/ledger.md", "# 진행 기록 — W001\n")
        reason = self.reason("echo a > .geon-kit/items/W001/ledger.md", expect="deny")
        self.assertIn("덧붙이기만", reason)

    def test_bash_creating_a_missing_append_only_record_is_silent(self):
        """아직 없는 qa.md를 >로 만드는 것은 조용하다. 이미 있거나, 같은 명령의 다른 쓰기가
        같은 파일을 가리키거나, 지우는 것은 막는다(WG-R5)."""
        qa = ".geon-kit/items/W001/units/U1/qa.md"
        create = f"cat > {qa} <<'EOF'\n## Attempt 1 — 2026-12-02 — PASS\nEOF"
        self.assertEqual(self.pre_bash(create), (0, None))
        self.assertEqual(self.pre_bash(f"echo a | tee '{self.repo}/{qa}'"), (0, None))
        for command in (f"echo a >> {qa}; echo b > {qa}",
                        f"echo a > {qa}; echo b > ./{qa}",
                        f"cd .geon-kit/items/W001 && echo a > units/U1/qa.md; "
                        f"echo b >> '{self.repo}/{qa}'",
                        f"rm -f {qa}"):
            self.assertIn("덧붙이기만", self.reason(command, expect="deny"), command)
        self.write(qa, "## Attempt 1 — 2026-12-02 — FAIL\n")
        self.assertIn("덧붙이기만", self.reason(create, expect="deny"))

    def test_bash_writes_to_flow_records_are_silent(self):
        """흐름이 Bash로 쓰는 기록(design.md, qa.md에 덧붙이기)은 아무것도 묻지 않는다."""
        self.assertEqual(self.pre_bash(
            "cat > .geon-kit/items/W001/design.md <<'EOF'\n# 설계\n\n> 인용\nEOF"), (0, None))
        self.assertEqual(self.pre_bash(
            "cat >> .geon-kit/items/W001/units/U1/qa.md <<'EOF'\n## Attempt 2\nEOF"), (0, None))
        self.assertEqual(self.pre_bash(
            "printf '%s\\n' '- b' | tee -a .geon-kit/items/W001/ledger.md"), (0, None))

    def test_bash_sed_on_state_and_rm_of_space_are_denied(self):
        """state.json을 sed -i로 고치거나 공간을 rm으로 지우면 막는다."""
        reason = self.reason("sed -i '' s/A/B/ .geon-kit/items/W001/state.json", expect="deny")
        self.assertIn("명령으로만 바뀝니다", reason)
        self.reason("rm -rf .geon-kit", expect="deny")
        self.reason("mv .geon-kit/items/W001/ledger.md /tmp/l.md", expect="deny")
        self.reason(f"cd '{self.repo}/.geon-kit/items/W001' && cp /tmp/x state.json",
                    cwd=self.home, expect="deny")

    def test_bash_cp_mv_into_an_existing_folder_judges_the_files_inside(self):
        """cp·mv의 대상이 이미 있는 폴더면 그 안에 생길 파일(원본 이름)로 판정한다. 그 폴더에서
        쓸 수 없는 이름이면 지금처럼 막는다."""
        unit = self.item_dir() / "units" / "U1"
        unit.mkdir(parents=True)
        for command in ("cp /tmp/fix-1.md .geon-kit/items/W001/units/U1/",
                        "mv /tmp/fix-1.md .geon-kit/items/W001/units/U1",
                        "cp -t .geon-kit/items/W001/units/U1 /tmp/impl.md /tmp/a/recheck-1.md",
                        f"cd '{unit}' && cp /tmp/fix-2.md ."):
            self.assertEqual(self.pre_bash(command), (0, None), command)
        reason = self.reason("cp /tmp/state.json .geon-kit/items/W001/", expect="deny")
        self.assertIn(str(self.item_dir() / "state.json"), reason)
        self.assertIn("명령으로만 바뀝니다", reason)
        for command in ("cp -t .geon-kit/items/W001/units/U1 /tmp/impl.md /tmp/brief.md",
                        "cp -r /tmp/notes/ .geon-kit/items/W001/units/U1/",
                        'cp "$F" .geon-kit/items/W001/units/U1/',
                        "cp /tmp/fix-1.md .geon-kit/items/W001/units/U9/"):
            self.reason(command, expect="deny")

    def test_bash_cp_mv_source_the_shell_may_rename_keeps_the_folder_verdict(self):
        """셸이 마지막 이름을 바꿀 수 있는 원본(중괄호, *, ?, [, 맨 앞이 아닌 ~)은 원본 이름으로
        판정하지 않고 폴더로 판정한다. `/` 앞에서 열린 중괄호는 waivers.md나 qa.md가 될 수 있다."""
        (self.item_dir() / "units" / "U1").mkdir(parents=True)
        for verb in ("cp", "mv"):
            for command in (f"{verb} /tmp/src/{{a/waivers,b/integration-1}}.md .geon-kit/items/W001/",
                            f"{verb} /tmp/src/{{x/qa,y/recheck-1}}.md "
                            ".geon-kit/items/W001/units/U1/"):
                self.reason(command, expect="deny")
        for source in ("recheck-*.md", "recheck-?.md", "recheck-[12].md", "recheck-~1.md",
                       "s{x,y}/recheck-1.md"):
            self.reason(f"cp /tmp/{source} .geon-kit/items/W001/units/U1/", expect="deny")
        self.assertEqual(self.pre_bash("cp ~/fix-1.md .geon-kit/items/W001/units/U1/"), (0, None))

    def test_bash_cp_parents_keeps_the_folder_verdict(self):
        """GNU `cp --parents`는 <폴더>/<원본 경로>에 쓰므로 원본 이름으로 판정하지 않는다."""
        unit = self.item_dir() / "units" / "U1"
        unit.mkdir(parents=True)
        self.reason(f"cd /tmp/src && cp --parents earlier-fixes-1/fix-1.md '{unit}/'",
                    expect="deny")

    def test_bash_unresolved_variable_target(self):
        """풀리지 않은 변수 대상은 .geon-kit을 가리킬 때만 묻는다."""
        self.assertEqual(self.pre_bash('echo x > "$OUT"'), (0, None))
        reason = self.reason('echo x > "$X/.geon-kit/items/W001/state.json"')
        self.assertIn("$X/.geon-kit/items/W001/state.json", reason)
        self.assertIn("풀 수 없습니다", reason)
        self.assertEqual(self.pre_bash('F=.geon-kit/items/W001/ledger.md; echo x >> "$F"'), (0, None))
        self.assertIn("$GEON_KIT_HOME/items/W001.md",
                      self.reason('echo x > "$GEON_KIT_HOME/items/W001.md"'))

    def test_bash_unresolved_target_in_a_worktree_is_silent(self):
        """worktree에서 cd로 시작하는 명령의 변수 대상은 경로만 보고 판정한다. 폴더가 기록 공간
        안이거나 경로가 `..`로 올라가면 여전히 묻는다."""
        worktree = self.space_file("worktrees/W001-U2")
        (worktree / "src").mkdir(parents=True)
        for command in (f"cd '{worktree}' && T=$(mktemp -d) && cp -r src \"$T\" && rm -rf \"$T\"",
                        f"cd '{worktree}' && python3 -m pytest -q > \"$(mktemp)\" 2>&1",
                        f"cd '{worktree}' && make > \"$TMPDIR/build.log\" 2>&1",
                        f"cd '{worktree}' && for f in src/*.py; do sed -i '' 's/a/b/' \"$f\"; done"):
            self.assertEqual(self.pre_bash(command), (0, None), command)
        self.assertIn("풀 수 없습니다", self.reason('cd .geon-kit/items/W001 && echo x >> "$F"'))
        self.assertIn("풀 수 없습니다", self.reason(
            'echo x >> "$F"', cwd=self.write(".geon-kit/items/W001/ledger.md", "- a\n").parent))
        self.assertIn("풀 수 없습니다", self.reason(
            f"cd '{worktree}' && echo x > \"$T/../../items/W001/state.json\""))

    def test_bash_double_bracket_argument_does_not_hide_a_write(self):
        """인자로 쓴 `[[`가 기록 쓰기를 숨기지 못한다."""
        self.assertIn("waiver add", self.reason(
            "echo '[[' >> .geon-kit/items/W001/waivers.md", expect="deny"))

    def test_bash_bsd_sed_suffix_is_not_read_as_a_file(self):
        """BSD `sed -i .bak 's/.geon-kit/x/' .gitignore`의 스크립트를 파일로 읽어 막지 않는다."""
        self.assertEqual(self.pre_bash("sed -i .bak 's/.geon-kit/x/' .gitignore"), (0, None))

    def test_bash_commit_and_write_denials_are_reported_together(self):
        """커밋 거부와 쓰기 거부가 함께 있으면 deny 하나에 이유를 모두 담는다."""
        item = self.ready_item()
        self.to_in_qa(item, "U1")
        reason = self.reason(f"echo x >> .geon-kit/items/{item}/waivers.md; git commit -m y",
                             expect="deny")
        self.assertIn(NOT_PASSED, reason)
        self.assertIn("waiver add", reason)

    def test_bash_write_denial_survives_a_gate_error(self):
        """커밋 게이트가 오류를 내도 거부할 쓰기가 있으면 deny로 답한다."""
        item = self.ready_item()
        self.to_in_qa(item, "U1")
        with mock.patch("geon_kit.gate.blocking_unit", side_effect=RuntimeError("boom")):
            reason = self.reason(f"echo x >> .geon-kit/items/{item}/waivers.md; git commit -m y",
                                 expect="deny")
        self.assertIn("waiver add", reason)

    def test_bash_write_denial_wins_over_approvals_to_ask(self):
        """거부할 쓰기가 있으면 push 같은 질문 이유가 있어도 deny 하나로 답한다."""
        reason = self.reason("echo x > .geon-kit/items/W001/state.json && git push origin work",
                             expect="deny")
        self.assertIn("명령으로만 바뀝니다", reason)

    def test_bash_ordinary_writes_are_silent(self):
        """평소의 쓰기(출력 파일, 2>&1, /dev/null, worktree 아래, 관계없는 cp·rm)는 조용하다."""
        for command in ("make test > out.txt 2>&1", "ls >/dev/null 2>&1", "echo a | tee -a log.txt",
                        "cp a.txt b.txt && mv b.txt c.txt && rm -rf build",
                        "cd .geon-kit/worktrees/W001-U2 && echo x > src/a.py",
                        "sed -i '' s/a/b/ src/a.py", "cat .geon-kit/items/W001/state.json"):
            self.assertEqual(self.pre_bash(command), (0, None), command)

    def test_bash_personal_space_write_is_denied(self):
        """개인 공간의 작업 카드를 Bash로 써도 막는다."""
        card = self.home / "items" / "W001.md"
        reason = self.reason(f"echo x >> '{card}'", expect="deny")
        self.assertIn("item new / item status", reason)

    def test_bash_write_guard_error_asks_only_for_a_space_target(self):
        """쓰기 판정 중 오류가 나면 대상이 기록 공간일 때만 묻고, 아니면 조용하다."""
        with mock.patch("geon_kit.protect.classify", side_effect=RuntimeError("boom")):
            reason = self.reason("echo x >> .geon-kit/items/W001/ledger.md")
            self.assertEqual(self.pre_bash("echo x > out.txt"), (0, None))
        self.assertIn("geon-kit 쓰기 보호 오류: boom", reason)

    def test_pre_bash_wrapper_denies_a_write_named_by_geon_kit_home_alone(self):
        """감싸는 sh는 GEON_KIT_HOME 값이 명령에 있으면 Python에 넘긴다(`~` 형태 포함)."""
        base = Path(tempfile.mkdtemp(prefix="hookhome-")).resolve()
        self.addCleanup(shutil.rmtree, str(base), True)
        if any(word in str(base).lower() for word in ("git", "geon-kit", "gh ", "waiver",
                                                       "discard", "unblock")):
            self.skipTest("the temp folder path holds a word the wrapper looks for")
        env = dict(os.environ, HOME=str(base), GEON_KIT_HOME=str(base / "kit"))
        # as_posix: a Bash command spells a Windows folder `C:/…` (`\` is an escape there)
        for command in (f"echo x > {base.as_posix()}/kit/items/W001.md",
                        "echo x > ~/kit/items/W001.md"):
            for value in (str(base / "kit"), "~/kit"):
                self.assertEqual(self.wrapper_decision(command, base, dict(env, GEON_KIT_HOME=value)),
                                 "deny", (command, value))
        self.assertEqual(self.wrapper("echo x > out.txt", base, env), (0, ""))

    def test_pre_write_wrapper_denies_a_card_named_by_geon_kit_home_alone(self):
        """--home 없이 GEON_KIT_HOME(`~/…` 포함)만으로 개인 공간의 카드를 막는다."""
        base = Path(tempfile.mkdtemp(prefix="hookhome-")).resolve()
        self.addCleanup(shutil.rmtree, str(base), True)
        if "geon-kit" in str(base).lower():
            self.skipTest("the temp folder path holds a word the wrapper looks for")
        card = {"file_path": str(base / "kit" / "items" / "W001.md"), "content": "x\n"}
        for value in (str(base / "kit"), "~/kit"):
            code, out = self.write_wrapper(card, base, dict(os.environ, HOME=str(base),
                                                            GEON_KIT_HOME=value))
            self.assertEqual(code, 0, value)
            self.assertTrue(out.strip(), "no hook output for GEON_KIT_HOME=%s" % value)
            decision = json.loads(out)["hookSpecificOutput"]
            self.assertEqual(decision["permissionDecision"], "deny", value)
            self.assertIn("item new / item status", decision["permissionDecisionReason"])


class PowerShellHookTest(KitCase):
    """PowerShell 도구(Windows)로 보낸 명령 중 게이트가 볼 것은 Bash 도구로 돌려보낸다."""

    def decision(self, command, cwd=None):
        payload = json.dumps({"tool_name": "PowerShell", "tool_input": {"command": command},
                              "cwd": str(cwd or self.repo)})
        code, out, _ = self.cli("hook", "pre-powershell", stdin=payload)
        self.assertEqual(code, 0)
        return json.loads(out)["hookSpecificOutput"] if out.strip() else None

    def test_plain_commands_pass(self):
        for command in ("git status", "git log --oneline -5", "npm test", "Get-ChildItem src"):
            self.assertIsNone(self.decision(command), command)

    def test_gated_commands_go_to_the_bash_tool(self):
        for command in ("git commit -m 'x'", "git add -A; git commit -m x",
                        "git push origin main", "gh pr create --fill",
                        '& "C:/Python/python.exe" "C:/p/bin/geon-kit" item list',
                        'python "C:\\p\\bin\\geon-kit" waiver add W001 --target t --reason r',
                        "Get-Content .geon-kit/items/W001/ledger.md",
                        "Set-Content -Path .GEON-KIT/items/W001/state.json -Value x",
                        "git commit -m @'\nmessage\n'@"):
            decision = self.decision(command)
            self.assertIsNotNone(decision, command)
            self.assertEqual(decision["permissionDecision"], "deny", command)
            self.assertIn("Bash 도구", decision["permissionDecisionReason"], command)

    def test_the_personal_space_is_seen_in_either_spelling(self):
        card = self.home / "items" / "W001.md"  # the --home the hook gets
        for spelled in (str(card), card.as_posix()):
            decision = self.decision("Remove-Item '%s'" % spelled)
            self.assertIsNotNone(decision, spelled)
            self.assertEqual(decision["permissionDecision"], "deny", spelled)

    def test_wrapper_denies_a_commit(self):
        payload = json.dumps({"tool_name": "PowerShell", "cwd": str(self.repo),
                              "tool_input": {"command": "git commit -m x"}}, ensure_ascii=False)
        done = subprocess.run(["sh", str(PLUGIN / "hooks" / "pre-powershell")],
                              input=payload.encode("utf-8"), capture_output=True)
        self.assertEqual(done.returncode, 0, done.stderr)
        decision = json.loads(done.stdout)["hookSpecificOutput"]
        self.assertEqual(decision["permissionDecision"], "deny")


class WindowsSessionNoteTest(KitCase):
    """Windows에서는 세션 시작 때 KIT를 이 Python으로 적어 주고, Bash 도구를 쓰라고 알린다."""

    def context(self):
        payload = json.dumps({"hook_event_name": "SessionStart", "cwd": str(self.repo)})
        code, out, _ = self.cli("hook", "session-start", stdin=payload)
        self.assertEqual(code, 0)
        return json.loads(out)["hookSpecificOutput"]["additionalContext"]

    # Windows only: patching os.name elsewhere would make pathlib build WindowsPath and fail.
    @unittest.skipUnless(os.name == "nt", "the note exists on Windows only")
    def test_note_names_this_python_and_the_bash_tool(self):
        from geon_kit import hooks
        text = hooks._windows_text()
        self.assertIn("geon-kit on this computer (Windows)", text)
        self.assertIn('"%s"' % Path(sys.executable).as_posix(), text)
        self.assertIn('/bin/geon-kit"', text)
        self.assertIn("PowerShell", text)

    def test_note_only_on_windows(self):
        text = self.context()
        if os.name == "nt":
            self.assertIn("geon-kit on this computer (Windows)", text)
        else:
            self.assertNotIn("geon-kit on this computer", text)


@unittest.skipUnless(os.name == "nt", "Git Bash paths exist on Windows only")
class GitBashPathTest(KitCase):
    """Bash 명령이 /c/… 형태로 적은 기록 경로도 Windows 경로로 풀어 막는다."""

    def test_write_to_a_record_spelled_the_git_bash_way_is_denied(self):
        state = self.repo / ".geon-kit" / "items" / "W001" / "state.json"
        state.parent.mkdir(parents=True)
        state.write_text("{}\n", encoding="utf-8")
        drive, rest = state.as_posix().split(":", 1)
        payload = json.dumps({"tool_name": "Bash", "cwd": str(self.tmp), "tool_input": {
            "command": "echo x > '/%s%s'" % (drive.lower(), rest)}})
        code, out, _ = self.cli("hook", "pre-bash", stdin=payload)
        self.assertEqual(json.loads(out)["hookSpecificOutput"]["permissionDecision"], "deny")
