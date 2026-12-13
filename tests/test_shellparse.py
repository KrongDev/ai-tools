import unittest

import helpers  # noqa: F401  (puts the plugin lib on sys.path)
from geon_kit import shellparse

KIT = 'python3 "/p/bin/geon-kit"'
GATED = ("commits", "pushes", "waivers", "discards", "resets")


class ShellparseTest(unittest.TestCase):
    def commits(self, command):
        return shellparse.find(command)["commits"]

    def pushes(self, command):
        return len(shellparse.find(command)["pushes"])

    def units(self, entries):
        return [(entry["item"], entry["unit"]) for entry in entries]

    def nothing_gated(self, command):
        found = shellparse.find(command)
        return not any(found[key] for key in GATED)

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
        self.assertEqual(self.units(shellparse.find("geon-kit unit discard W001 U1 --yes")["discards"]),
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
        self.assertEqual(self.commits("cd a && bash -c 'cd b && git commit -m x'"), ["a/b"])
        self.assertEqual(self.commits("sh -c 'ls'"), [])

    def test_hash_inside_a_word_is_not_a_comment(self):
        self.assertEqual(self.commits("echo a#b && git commit -m x"), [None])
        self.assertEqual(len(shellparse.find("curl http://h/#x && git push")["pushes"]), 1)
        self.assertEqual(self.commits("ls # git commit -m x"), [])
        self.assertEqual(self.commits("ls # note\ngit commit -m x"), [None])

    def test_heredoc_bodies_are_not_commands(self):
        self.assertEqual(self.commits("cat > s.sh <<'EOF'\ngit commit -m x\nEOF"), [])
        self.assertEqual(self.commits(
            "cat > notes.md <<'EOF'\nDon't run git commit directly\nEOF"), [])
        self.assertEqual(self.commits("cat <<-EOF\n\tgit commit\n\tEOF\ngit commit -m y"), [None])
        self.assertEqual(self.commits('git commit -m "$(cat <<\'EOF\'\nmessage\nEOF\n)"'), [None])

    def test_shell_keywords_and_sudo_are_skipped(self):
        self.assertEqual(self.commits("if true; then git commit -m x; fi"), [None])
        self.assertEqual(self.commits("{ git commit -m x; }"), [None])
        self.assertEqual(self.commits("! git commit -m x"), [None])
        self.assertEqual(len(shellparse.find("sudo git push")["pushes"]), 1)

    # C1: a backslash-newline outside single quotes joins the two lines.
    def test_line_continuation_joins_lines(self):
        self.assertEqual(self.commits("git add -A && \\\n  git commit -m x"), [None])
        self.assertEqual(self.pushes("cd . && \\\ngit push -u origin work"), 1)
        waiver = shellparse.find("cd /r && \\\n  " + KIT
                                 + ' waiver add W001 --target check.test --reason "flaky"')
        self.assertEqual(waiver["waivers"], [{"item": "W001", "target": "check.test",
                                              "reason": "flaky"}])
        self.assertEqual(self.commits("git log -1 --format=%B | \\\n  git commit -F -"), [None])
        self.assertEqual(self.commits("git \\\n  commit -m x"), [None])
        self.assertEqual(self.commits('git commit -m "one \\\ntwo"'), [None])
        self.assertFalse(shellparse.find("git add -A && \\\n  git commit -m x")["unreadable"])

    # A-C1: a `#` that starts a word after a newline starts a comment.
    def test_comment_lines_after_the_first_are_comments(self):
        waiver = shellparse.find("cd /r\n# record the user's waiver\n" + KIT
                                 + ' waiver add W001 --target check.test --reason "flaky"')
        self.assertEqual(waiver["waivers"], [{"item": "W001", "target": "check.test",
                                              "reason": "flaky"}])
        self.assertFalse(waiver["unreadable"])
        discard = shellparse.find("cd /r\n# it's blocked; throw it away\n" + KIT
                                  + " unit discard W001 U1 --yes")["discards"]
        self.assertEqual([(d["item"], d["unit"], d["dir"]) for d in discard], [("W001", "U1", "/r")])
        self.assertEqual(self.commits("cd /r\n# it's ready\ngit add -A && git commit -m wip"), ["/r"])
        self.assertEqual(self.commits('git status\n# say "hi\ngit commit -m wip'), [None])
        self.assertEqual(self.commits("ls;# don't\ngit commit -m wip"), [None])

    def test_unreadable_command_is_flagged_with_every_gated_kind(self):
        cases = {"commits": "git commit -m 'unterminated",
                 "pushes": "git push 'oops",
                 "waivers": KIT + " waiver add W001 --target t --reason 'it",
                 "discards": KIT + ' unit discard W001 U1 --yes "',
                 "resets": KIT + " unit unblock W001 U1 --to FIXING --reset-rounds 'x"}
        for key, command in cases.items():
            found = shellparse.find(command)
            self.assertTrue(found["unreadable"], command)
            self.assertEqual(len(found[key]), 1, command)
        self.assertIn("/r", self.commits("cd /r && git commit -m 'x"))
        self.assertFalse(shellparse.find("git commit -m 'closed'")["unreadable"])

    # R28 (a): a word whose basename is git, anywhere in a simple command.
    def test_git_at_any_word_position(self):
        for command in ("timeout 60 git commit -m x", "nice git commit -m x",
                        "command -p git commit -m x", "time -p git commit -m x",
                        "env -u X git commit -m x", "echo m | xargs git commit -F -",
                        "/usr/bin/git commit -m x"):
            self.assertEqual(self.commits(command), [None], command)
        self.assertEqual(self.commits("nice -n 5 timeout 9 git -C sub commit -m x"), ["sub"])
        for command in ("stdbuf -oL git push", "sudo -u me git push",
                        "timeout 60 git push origin work", "timeout 5 gh pr create --fill"):
            self.assertEqual(self.pushes(command), 1, command)
        # Accepted false positive (R28): an unquoted `git commit` handed to another program.
        self.assertEqual(self.commits("echo git commit -m x"), [None])

    # R28 (b): `geon-kit … capture … -- CMD` runs CMD.
    def test_capture_command_is_scanned(self):
        self.assertEqual(self.commits(KIT + " capture --out c.txt -- 'git add -A && git commit -qm wip'"),
                         [None])
        self.assertEqual(self.commits(KIT + " capture --out c.txt -- git commit -qam wip"), [None])
        self.assertEqual(self.pushes(KIT + " capture --out c.txt -- git push origin main"), 1)
        self.assertIn("sub", self.commits(KIT + " capture --out c.txt --cwd sub -- 'git commit -qam x'"))
        self.assertEqual(self.commits("cd /r && $K capture --out c.txt -- 'git commit -qam x'"), ["/r"])
        self.assertEqual(self.commits(KIT + " capture --out c.txt -- 'python3 -m unittest -v'"), [])

    # R28 (c): command substitutions inside double quotes, and backquotes.
    def test_substitutions_are_commands(self):
        self.assertEqual(self.commits('echo "$(git commit -m x)"'), [None])
        self.assertEqual(self.commits('echo "`git commit -m x`"'), [None])
        self.assertEqual(self.commits("echo `git commit -m x`"), [None])
        self.assertEqual(self.commits('echo "made: $(cd sub && git commit -m x)"'), ["sub"])
        self.assertEqual(self.pushes('out="$(git push origin work 2>&1)"'), 1)
        self.assertEqual(self.commits('echo "$(echo "a b") $(git commit -m "x y")"'), [None])
        self.assertEqual(self.commits("echo '$(git commit -m x)'"), [])

    # R28 (d): shell options before -c.
    def test_shell_options_before_dash_c(self):
        self.assertEqual(self.commits("bash -o pipefail -c 'git commit -m x'"), [None])
        self.assertEqual(self.commits("bash -euo pipefail -c 'cd sub && git commit -m x'"), ["sub"])
        self.assertEqual(self.commits("bash --norc -O extglob -c 'git commit -m x'"), [None])
        self.assertEqual(self.commits("bash -c -e 'git commit -m x'"), [None])
        self.assertEqual(self.pushes('timeout 9 sh -e -c "git push"'), 1)

    # R28 (e): unquoted here-document terminators are whole words; `<<` in arithmetic is a shift.
    def test_heredoc_terminators_and_arithmetic(self):
        self.assertEqual(self.commits(
            "cat > n.txt <<END-OF-FILE\ngit commit -m body\nEND-OF-FILE\ncd r && git commit -am y"),
            ["r"])
        self.assertEqual(self.commits("cat <<EOF.\ngit commit -m body\nEOF.\ncd r && git commit -am y"),
                         ["r"])
        self.assertEqual(self.commits("n=$((1<<2))\necho $n\ncd r && git commit -am y"), ["r"])
        self.assertEqual(self.commits("(( n = 1 << 2 ))\ncd r && git commit -am y"), ["r"])
        self.assertEqual(self.commits("cat <<EOF\n$(git commit -m x)\nEOF"), [None])
        self.assertEqual(self.commits("cat <<'EOF'\n$(git commit -m x)\nEOF"), [])

    def test_heredoc_fed_to_a_shell_is_a_script(self):
        self.assertEqual(self.commits("bash <<'EOF'\ngit add -A && git commit -m x\nEOF"), [None])
        self.assertEqual(self.commits("cd a && sh -s <<EOF\ncd sub && git commit -m x\nEOF"),
                         ["a/sub"])
        self.assertEqual(self.pushes("timeout 9 bash <<'EOF'\ngit push\nEOF"), 1)
        self.assertEqual(self.commits("bash -c 'cat' <<'EOF'\ngit commit -m x\nEOF"), [])
        self.assertEqual(self.commits("bash run.sh <<'EOF'\ngit commit -m x\nEOF"), [])
        self.assertEqual(self.commits("python3 - <<'EOF'\ngit commit -m x\nEOF"), [])

    # R28 (f): `cd` is scoped to its subshell, and relative `cd`s compose.
    def test_cd_is_scoped_and_composed(self):
        self.assertEqual(self.commits("(cd /other && git status) && git commit -am x"), [None])
        self.assertEqual(self.commits("cd a && cd b && git commit -m x"), ["a/b"])
        self.assertEqual(self.commits("cd /a/x && cd ../b && git commit -m x"), ["/a/b"])
        self.assertEqual(self.commits("cd /a && git -C b commit -m x"), ["/a/b"])
        self.assertEqual(self.commits("cd a; (cd b; git commit -m x); git commit -m y"), ["a/b", "a"])
        self.assertEqual(self.commits("x=$(cd /other && pwd) && git commit -m y"), [None])
        self.assertEqual(self.commits('R=/repo; cd "$R" && git commit -m x'), ["/repo"])
        self.assertEqual(self.commits('cd /r && git -C "$PWD" commit -m x'), ["/r"])
        self.assertEqual(self.commits('git -C "$PWD/sub" commit -m x'), ["sub"])
        self.assertEqual(self.commits('cd "$UNSET_DIR" && git commit -m x'), ["$UNSET_DIR"])

    # R28 (g): approvals after python, a geon-kit path or an unexpanded `$` word.
    def test_approvals_after_python_a_kit_path_or_a_variable(self):
        waiver = [{"item": "W001", "target": "t", "reason": "r"}]
        for command in ("P=/p/bin/geon-kit; python3 $P waiver add W001 --target t --reason r",
                        "$K waiver add W001 --target t --reason r",
                        'K="python3 /p/bin/geon-kit"; $K waiver add W001 --target=t --reason=r',
                        "/p/bin/geon-kit --home /h waiver add W001 --reason r --target t",
                        "python3.11 ${P} waiver add W001 --target t --reason r"):
            self.assertEqual(shellparse.find(command)["waivers"], waiver, command)
        discards = shellparse.find('P=/p/bin/geon-kit; python3 "$P" unit discard W001 U1 --yes')
        self.assertEqual(self.units(discards["discards"]), [("W001", "U1")])
        discard = shellparse.find("python3 /x/geon-kit --repo /r unit discard W001 U2 --yes")
        self.assertEqual([(d["unit"], d["dir"]) for d in discard["discards"]], [("U2", "/r")])
        self.assertEqual(self.units(shellparse.find(
            'python3 "$P" unit discard "$ID" "$U" --yes')["discards"]), [("$ID", "$U")])
        self.assertTrue(self.nothing_gated("echo waiver add W001"))
        self.assertTrue(self.nothing_gated("python3 -m pip install unit"))

    # R37: the fix-round reset is gated; design approval is not.
    def test_reset_rounds_with_any_abbreviation(self):
        for flag in ("--reset-rounds", "--reset", "--res", "--r"):
            found = shellparse.find(KIT + " unit unblock W001 U1 --to FIXING " + flag)
            self.assertEqual(self.units(found["resets"]), [("W001", "U1")], flag)
        self.assertEqual(self.units(shellparse.find(
            "P=/p/geon-kit; python3 $P unit unblock W001 U2 --reset-rounds --to IN_QA")["resets"]),
            [("W001", "U2")])
        self.assertTrue(self.nothing_gated(KIT + " unit unblock W001 U1 --to FIXING"))
        self.assertTrue(self.nothing_gated(KIT + " design approve W001"))

    # R35: the branches a push writes to, from its arguments.
    def test_push_targets(self):
        cases = [(["origin", "main"], ["main"]),
                 (["origin", "HEAD:main"], ["main"]),
                 (["--force", "origin", "work:master"], ["master"]),
                 ([], ["HEAD"]),
                 (["origin"], ["HEAD"]),
                 (["-u", "origin", "HEAD"], ["HEAD"]),
                 (["--all", "origin"], ["--all"]),
                 (["origin", "--tags"], ["--tags"]),
                 (["--mirror", "backup"], ["--mirror"]),
                 (["origin", "work", "--tags"], ["work", "--tags"]),
                 (["origin", "+refs/heads/main"], ["main"]),
                 (["origin", ":old"], ["old"]),
                 (["--delete", "origin", "old"], ["old"]),
                 (["-o", "ci.skip", "--force-with-lease=work", "origin", "a", "b:c"], ["a", "c"])]
        for args, expected in cases:
            self.assertEqual(shellparse.push_targets(args), expected, args)
        push = shellparse.find("cd /a && git -C r push origin main")["pushes"]
        self.assertEqual([(p["args"], p["dir"]) for p in push], [(["origin", "main"], "/a/r")])


class WritesTest(unittest.TestCase):
    def writes(self, command):
        return [(w["path"], w["mode"], w["dir"]) for w in shellparse.find(command)["writes"]]

    def test_redirections(self):
        self.assertEqual(self.writes("echo x >> .geon-kit/items/W001/waivers.md"),
                         [(".geon-kit/items/W001/waivers.md", "append", None)])
        self.assertEqual(self.writes("cd sub && printf a > out.txt"), [("out.txt", "overwrite", "sub")])
        self.assertEqual(self.writes("make test 2>&1 > /dev/null < in.txt"), [])
        self.assertEqual(self.writes("cmd &>> log.txt"), [("log.txt", "append", None)])

    def test_redirect_target_is_not_an_argument(self):
        found = shellparse.find("echo x > a.txt && git commit -m y")
        self.assertEqual(found["commits"], [None])
        self.assertEqual([w["path"] for w in found["writes"]], ["a.txt"])

    def test_tee_sed_cp_mv_rm(self):
        self.assertEqual(self.writes("echo a | tee -a l.md other.md"),
                         [("l.md", "append", None), ("other.md", "append", None)])
        self.assertEqual(self.writes("sed -i '' 's/a/b/' s.json"), [("s.json", "overwrite", None)])
        self.assertEqual(self.writes("sed --in-place -e 1d a b"),
                         [("a", "overwrite", None), ("b", "overwrite", None)])
        self.assertEqual(self.writes("cp x.md y.md"), [("y.md", "overwrite", None)])
        self.assertEqual(self.writes("mv x.md y.md"), [("x.md", "delete", None), ("y.md", "overwrite", None)])
        self.assertEqual(self.writes("rm -f a b"), [("a", "delete", None), ("b", "delete", None)])

    def test_assignment_on_the_same_line_is_resolved(self):
        self.assertEqual(self.writes('F=.geon-kit/items/W001/waivers.md; echo x >> "$F"'),
                         [(".geon-kit/items/W001/waivers.md", "append", None)])

    def test_redirection_forms(self):
        """방향 바꾸기의 여러 형태: 파일 기술자 번호, `>|`, `>& 파일`, 복제, 닫기, 입력, 프로세스 치환."""
        self.assertEqual(self.writes("cmd 2> err.txt 1>>out.txt"),
                         [("err.txt", "overwrite", None), ("out.txt", "append", None)])
        self.assertEqual(self.writes("cmd >| a && cmd &> b && cmd >& c && cmd 1<> d"),
                         [("a", "overwrite", None), ("b", "overwrite", None),
                          ("c", "overwrite", None), ("d", "overwrite", None)])
        self.assertEqual(self.writes("cmd 2>&1 >&2 3>&- 0<&3 < in <<< word > /dev/stderr"), [])
        self.assertEqual(self.writes("cmd > >(tee -a log.txt) 2> /dev/stdout"),
                         [("log.txt", "append", None)])
        self.assertEqual(self.writes(">.geon-kit/items/W001/state.json"),
                         [(".geon-kit/items/W001/state.json", "overwrite", None)])

    def test_redirection_targets_and_descriptors_are_not_arguments(self):
        """방향 바꾸기의 대상과 파일 기술자 번호는 명령 인자에 남지 않는다."""
        push = shellparse.find("git push origin work 2>&1 > push.log")["pushes"]
        self.assertEqual([p["args"] for p in push], [["origin", "work"]])
        self.assertEqual(self.writes("echo 2 > a"), [("a", "overwrite", None)])
        self.assertEqual(shellparse.find("bash > log.txt <<'EOF'\ngit commit -m x\nEOF")["commits"],
                         [None])

    def test_heredocs_with_redirections(self):
        """here-document와 함께 쓴 방향 바꾸기는 앞뒤 어느 쪽에 있어도 모은다."""
        self.assertEqual(self.writes("cat > design.md <<'EOF'\n> not a redirect\nEOF"),
                         [("design.md", "overwrite", None)])
        self.assertEqual(self.writes("cat <<'EOF' >> ledger.md\n- a\nEOF\necho done"),
                         [("ledger.md", "append", None)])

    def test_writes_in_subshells_groups_and_nested_commands(self):
        """괄호, 묶음, 명령 치환, sh -c, capture 안의 쓰기도 모으고 그 폴더를 붙인다."""
        self.assertEqual(self.writes("(cd a && echo x > f) > g"),
                         [("f", "overwrite", "a"), ("g", "overwrite", None)])
        self.assertEqual(self.writes("cd a && bash -c 'cd b && rm -rf c'"), [("c", "delete", "a/b")])
        self.assertEqual(self.writes('echo "$(echo x | tee t.txt)"'), [("t.txt", "overwrite", None)])
        self.assertEqual(self.writes('python3 "/p/bin/geon-kit" capture --out c.txt --cwd d '
                                     "-- 'make > m.txt'"), [("m.txt", "overwrite", "d")])

    def test_comparisons_are_not_redirections(self):
        """`[[ … ]]`와 `(( … ))` 안의 `<`, `>`는 비교이지 방향 바꾸기가 아니다."""
        self.assertEqual(self.writes('[[ "$a" > b ]] && echo y'), [])
        self.assertEqual(self.writes("(( n > 2 )) && echo y"), [])
        self.assertEqual(self.writes('[[ -n "$a" ]] > out.txt'), [("out.txt", "overwrite", None)])
        self.assertEqual(self.writes("if [[ a > b ]]; then echo y; fi"), [])
        self.assertEqual(self.writes('! [[ "[[" > b ]]'), [])

    def test_double_bracket_word_outside_command_position_is_not_a_test(self):
        """`[[`는 명령 자리에서만 예약어다. 인자로 쓴 `[[` 뒤의 `>`는 방향 바꾸기다."""
        self.assertEqual(self.writes("echo '[[' >> .geon-kit/items/W001/waivers.md"),
                         [(".geon-kit/items/W001/waivers.md", "append", None)])
        self.assertEqual(self.writes("printf '%s\\n' [[ x > out.txt"), [("out.txt", "overwrite", None)])

    def test_sed_forms(self):
        """sed는 -i가 있을 때만 쓰고, 스크립트가 아닌 인자만 파일이다."""
        self.assertEqual(self.writes("sed -n 1p s.json"), [])
        self.assertEqual(self.writes("sed -i 's/a/b/' s.json"), [("s.json", "overwrite", None)])
        self.assertEqual(self.writes("sed -i.bak -E 's/a/b/' s.json"), [("s.json", "overwrite", None)])
        self.assertEqual(self.writes("sed -Ei -e 1d -f x.sed a"), [("a", "overwrite", None)])
        self.assertEqual(self.writes("sed 1d a -i"), [("a", "overwrite", None)])
        self.assertEqual(self.writes("sed --in-place=.bak --expression=1d a"),
                         [("a", "overwrite", None)])

    def test_bsd_sed_suffix_word(self):
        """BSD `sed -i .bak SCRIPT FILE`: 점으로 시작하는 다음 단어는 뒤에 피연산자가 둘 이상일 때 접미사다."""
        self.assertEqual(self.writes("sed -i .bak 's/.geon-kit/x/' .gitignore"),
                         [(".gitignore", "overwrite", None)])
        self.assertEqual(self.writes("sed -I .orig -n 's/a/b/p' a b"),
                         [("a", "overwrite", None), ("b", "overwrite", None)])
        # GNU reads these words as files, so they stay files.
        self.assertEqual(self.writes("sed -i .x -e 1d f"),
                         [(".x", "overwrite", None), ("f", "overwrite", None)])
        self.assertEqual(self.writes("sed -i .geon-kit/items/W001/state.json -e 1d f"),
                         [(".geon-kit/items/W001/state.json", "overwrite", None),
                          ("f", "overwrite", None)])
        self.assertEqual(self.writes("sed -i .hidden f"), [("f", "overwrite", None)])

    def test_cp_mv_rm_forms(self):
        """cp·mv의 -t 폴더, 값을 받는 옵션, `--` 뒤의 인자."""
        self.assertEqual(self.writes("cp -r a b -t dest"), [("dest", "overwrite", None)])
        self.assertEqual(self.writes("mv --target-directory=dest a b"),
                         [("a", "delete", None), ("b", "delete", None), ("dest", "overwrite", None)])
        self.assertEqual(self.writes("cp -S .old a b"), [("b", "overwrite", None)])
        self.assertEqual(self.writes("cp a"), [])
        self.assertEqual(self.writes("rm -rf -- -x .geon-kit"),
                         [("-x", "delete", None), (".geon-kit", "delete", None)])
        self.assertEqual(self.writes("sudo rm -rf .geon-kit"), [(".geon-kit", "delete", None)])

    def test_cp_mv_destination_keeps_its_sources(self):
        """cp·mv의 대상에는 원본 목록이 붙는다(대상이 폴더면 훅이 그 안의 파일로 판정). `-T`는
        대상을 파일로 다루므로 붙이지 않고, 다른 쓰기에는 없다."""
        def sources(command):
            return [w["sources"] for w in shellparse.find(command)["writes"]]
        self.assertEqual(sources("cp x.md y.md"), [["x.md"]])
        self.assertEqual(sources("cp -r a b -t dest"), [["a", "b"]])
        self.assertEqual(sources("mv a b dest/"), [None, None, ["a", "b"]])
        self.assertEqual(sources("cp -T a dest"), [None])
        self.assertEqual(sources("mv --no-target-directory a dest"), [None, None])
        self.assertEqual(sources("cp --parents a/b dest"), [None])
        self.assertEqual(sources("cp --pa -t dest a/b"), [None])
        self.assertEqual(sources("echo x > a; tee b < a; rm c"), [None, None, None])

    def test_reading_a_file_is_not_a_write(self):
        """기록을 읽기만 하는 명령은 쓰기로 세지 않는다."""
        for command in ("cat .geon-kit/items/W001/state.json",
                        "grep rm .geon-kit/items/W001/state.json",
                        "sed -n 1p .geon-kit/items/W001/waivers.md",
                        "tee < .geon-kit/items/W001/state.json",
                        "echo rm cp mv .geon-kit"):
            self.assertEqual(self.writes(command), [], command)

    def test_unresolved_targets_are_kept_as_written(self):
        """풀리지 않는 변수는 쓰인 그대로 남기고, cd 폴더도 함께 준다."""
        self.assertEqual(self.writes('cd "$D" && echo x > "$OUT"'), [("$OUT", "overwrite", "$D")])

    def test_writes_before_an_unreadable_part_are_kept(self):
        """끝까지 읽지 못한 명령도 읽은 줄의 쓰기는 남긴다(앞줄은 실행될 수 있다)."""
        found = shellparse.find("echo x >> .geon-kit/items/W001/waivers.md\necho 'oops")
        self.assertTrue(found["unreadable"])
        self.assertEqual([(w["path"], w["mode"]) for w in found["writes"]],
                         [(".geon-kit/items/W001/waivers.md", "append")])
        self.assertEqual(self.writes("cat > waivers.md <<'EOF'\n- x\n"),
                         [("waivers.md", "overwrite", None)])

    def test_writes_are_not_gated(self):
        """writes는 커밋·push 판정의 GATED에 들어가지 않는다."""
        self.assertNotIn("writes", shellparse.GATED)

    def test_repeated_writes_to_one_file_are_all_kept(self):
        """같은 파일을 두 번 쓰면 두 번 모두 남긴다(훅이 같은 명령 안의 다른 쓰기를 센다)."""
        self.assertEqual(self.writes("echo a > q.md; echo b > q.md"),
                         [("q.md", "overwrite", None), ("q.md", "overwrite", None)])


if __name__ == "__main__":
    unittest.main()


class WindowsSpellingTest(unittest.TestCase):
    """Git Bash on Windows: `git.exe`, quoted Windows program paths and drive folders."""

    def test_exe_and_windows_program_paths_are_seen(self):
        self.assertEqual(shellparse.find("git.exe commit -m x")["commits"], [None])
        self.assertEqual(shellparse.find('"C:\\Program Files\\Git\\cmd\\git.exe" push')["pushes"][0]
                         ["tool"], "git")
        found = shellparse.find('"C:/Python/python.exe" "C:\\p\\bin\\geon-kit" waiver add W001 '
                                '--target t --reason r')
        self.assertEqual(len(found["waivers"]), 1)

    def test_drive_folders_are_absolute(self):
        self.assertEqual(shellparse.find("cd sub && cd C:/r && git commit -m x")["commits"],
                         ["C:/r"])
        self.assertEqual(shellparse.find("git -C 'C:\\a b' commit -m x")["commits"], ["C:\\a b"])
