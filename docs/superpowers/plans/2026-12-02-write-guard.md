# 기록 파일 쓰기 보호 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** geon-kit의 명령 전용 기록 파일을 쓰기 도구(Write, Edit, MultiEdit, NotebookEdit)와 흔한 Bash 쓰기로부터 막고, `ledger.md`·`qa.md`는 덧붙이기만 허용한다.

**Architecture:** 경로를 판정하는 모듈 `protect.py` 하나가 "자유 / 덧붙이기만 / 거부"를 정한다. 새 훅 `hook pre-write`가 쓰기 도구 호출에 그 판정을 쓰고, 기존 `hook pre-bash`는 명령 해석기가 새로 모으는 쓰기 대상(`writes`)에 같은 판정을 쓴다.

**Tech Stack:** Python 3.9+ 표준 라이브러리, POSIX sh, Claude Code 플러그인 훅.

**Spec:** `docs/superpowers/specs/2026-12-02-write-guard-design.md`

## Global Constraints

- Python 3.9 이상, 표준 라이브러리만. 라이브러리 모듈의 첫 줄은 `from __future__ import annotations`. git 2.25에서 동작. macOS와 Linux.
- 테스트 클래스·메서드 이름은 영어(ASCII)로만 짓는다. 한국어 설명은 docstring에 둔다.
- 훅은 세션을 깨뜨리지 않는다: 언제나 종료 코드 0, 관계없는 입력에는 출력 없음, 깨진 입력에는 출력 없음. 보호 대상으로 판정한 뒤 내부 오류가 나면 `ask`.
- 훅의 거부·질문 이유는 한국어. 명령의 stderr 오류는 영어 한 줄(`geon-kit: <message>`).
- 판정 중에 어떤 폴더도 만들지 않는다(`paths.home()`은 개인 공간을 만들므로 훅에서 쓰지 않는다).
- 이 저장소의 테스트는 저장소 루트에서 `python3 -m unittest discover -s tests`와 `/usr/bin/python3 -m unittest discover -s tests` 둘 다로 돌린다.
- 커밋은 Task마다 한 번, Conventional Commits 형식에 한국어 설명. push하지 않는다.

## Review Focus

1. `..`가 든 경로나 심볼릭 링크로 공간 안을 가리키는 경로(`/repo/src/../.geon-kit/items/W001/state.json`)도 거부된다. (Task 1)
2. 상대 경로 `file_path`는 훅 입력의 `cwd`를 기준으로 풀린다. (Task 1)
3. `ledger.md`의 Edit: 마지막 줄 뒤에 덧붙이면 통과, 가운데 줄을 바꾸면 거부. Write가 앞부분의 공백만 바꿔도 거부되고, 이유에 덧붙이는 방법이 들어 있다. (Task 1)
4. Bash의 `2>&1`, `> /dev/null`, `< input`은 쓰기로 세지 않는다. (Task 2)
5. Bash에서 같은 줄 대입으로 보호 경로를 가리키는 `F=…/waivers.md; echo x >> "$F"`는 거부되고, `.geon-kit`이 없는 풀리지 않는 변수 경로(`> "$OUT"`)는 조용히 통과한다. (Task 2)

## File Structure

```
plugins/geon-kit/lib/geon_kit/protect.py      경로 판정, 덧붙이기 판정, 거부 이유 (새 파일)
plugins/geon-kit/lib/geon_kit/hooks.py        pre_write 훅 추가, pre_bash에 쓰기 판정 추가
plugins/geon-kit/lib/geon_kit/shellparse.py   find()가 "writes"를 모음
plugins/geon-kit/hooks/hooks.json             쓰기 도구용 PreToolUse 항목 추가
plugins/geon-kit/hooks/pre-write              sh 선별기 (새 파일)
plugins/geon-kit/hooks/pre-bash               선별 조건에 GEON_KIT_HOME 추가
tests/test_protect.py                         (새 파일)
tests/test_hooks.py, tests/test_shellparse.py, tests/test_plugin_layout.py
```

---

### Task 1: 경로 판정과 쓰기 도구 훅

**Files:**
- Create: `plugins/geon-kit/lib/geon_kit/protect.py`, `plugins/geon-kit/hooks/pre-write`, `tests/test_protect.py`
- Modify: `plugins/geon-kit/lib/geon_kit/hooks.py` (pre_write, hook 그룹에 `pre-write`), `plugins/geon-kit/hooks/hooks.json`, `tests/test_hooks.py`, `tests/test_plugin_layout.py`

**Interfaces:**
- Produces:
  - `protect.FREE = "free"`, `protect.APPEND = "append"`, `protect.DENY = "deny"`
  - `protect.personal_space() -> Path`: `GEON_KIT_HOME` 또는 `~/.geon-kit`, `expanduser`, 폴더를 만들지 않는다.
  - `protect.classify(path: Path) -> tuple[str, str]`: `(판정, 종류)`. 경로는 절대 경로로 받고, 존재하는 가장 가까운 조상을 `realpath`로 풀고 나머지를 붙여 정규화한다. 종류는 아래 표의 영어 이름.
  - `protect.appends_only(old: str, new: str) -> bool`: `new.startswith(old)`.
  - `protect.deny_reason(path: Path, kind: str) -> str`: 한국어 이유.
  - 명령 `geon-kit hook pre-write` (stdin JSON → stdout JSON 또는 출력 없음).

판정 규칙(`classify`):

| 경로 | 판정 | 종류 |
|---|---|---|
| 개인 공간 안 어디든 (개인 공간 자체 포함) | DENY | `card` (`items/W*.md`), `errorlog` (`errors/`, `errorlog.md`, `guards.md`), 그 밖은 `space` |
| 공간 밖 (경로에 `.geon-kit` 폴더 구성 요소가 없음) | FREE | `""` |
| `<X>/.geon-kit/worktrees/` 아래 | FREE | `worktree` |
| `.geon-kit/profile.md` | FREE | `record` |
| `items/W<n>/design.md`, `plan.md`, `report.md`, `conflict-*.md`, `integration-*.md` | FREE | `record` |
| `items/W<n>/ledger.md` | APPEND | `ledger` |
| `items/W<n>/units/U<n>/impl.md`, `fix-<n>.md`, `recheck-*.md`, `commit-hook-*.md` | FREE | `record` |
| `items/W<n>/units/U<n>/qa.md` | APPEND | `qa` |
| `items/W<n>/state.json` | DENY | `state` |
| `items/W<n>/waivers.md` | DENY | `waivers` |
| `items/W<n>/baseline/` 아래 | DENY | `baseline` |
| `units/U<n>/brief.md` / `answers.md` / `note.md` | DENY | `brief` / `answers` / `note` |
| `units/U<n>/evidence/`, `earlier-fixes-*/`, `discarded-*/` 아래 | DENY | `evidence` / `archive` / `archive` |
| 그 밖의 `.geon-kit/` 안 모든 경로 (공간 폴더 자체, `.gitignore`, 잠금 파일 포함) | DENY | `space` |

개인 공간 검사가 먼저다(기본 개인 공간 `~/.geon-kit`도 `.geon-kit` 구성 요소를 가지므로). 공간 폴더는 경로에서 마지막 `.geon-kit` 구성 요소로 정한다.

거부 이유(`deny_reason`)는 `geon-kit이 관리하는 기록입니다: <경로>.` 다음에 종류별 문장을 붙인다: `state` → `geon-kit unit … / item … 명령으로만 바뀝니다.`; `waivers` → `예외는 geon-kit waiver add로만 기록합니다(사용자 승인 필요).`; `baseline` → `geon-kit baseline run으로만 만듭니다.`; `brief` → `geon-kit unit brief로만 만듭니다.`; `answers` → `geon-kit unit answer로만 기록합니다.`; `note` → `geon-kit unit add --note-file로만 만듭니다.`; `evidence` → `검사 근거는 geon-kit capture로만 남깁니다.`; `archive` → `따로 보관한 예전 기록은 고치지 않습니다.`; `card` → `작업 카드는 geon-kit item new / item status로만 바뀝니다.`; `errorlog` → `ErrorLog는 geon-kit error new / error recur로만 기록합니다.`; `space` → `geon-kit 명령으로만 바뀝니다.`; `ledger`·`qa`(덧붙이기 위반) → `이 파일은 덧붙이기만 됩니다. 기존 내용을 그대로 두고 끝에 덧붙이세요(예: Bash에서 cat >> <경로> <<'EOF').`

`hook pre-write` 규칙:
1. stdin이 JSON이 아니거나 `tool_input`에 경로(`file_path`, NotebookEdit는 `notebook_path`)가 없으면 출력 없이 종료.
2. 상대 경로는 입력의 `cwd`(없으면 현재 폴더) 기준으로 푼다.
3. `FREE` → 출력 없음. `DENY` → `deny`와 `deny_reason`.
4. `APPEND` → 파일이 없으면 출력 없음. 있으면 현재 내용을 읽고 결과 내용을 계산한다: Write는 `content`; Edit은 `old_string`을 `new_string`으로(`replace_all`이면 전부, 아니면 첫 번째) 바꾼 결과; MultiEdit은 `edits`를 차례로 적용한 결과; NotebookEdit는 거부. `old_string`이 현재 내용에 없으면 도구가 스스로 실패하므로 출력 없음. `appends_only(current, result)`가 거짓이면 `deny`.
5. 판정 뒤 예외가 나면 대상이 `FREE`가 아닐 때만 `ask`와 `geon-kit 쓰기 보호 오류: <메시지>`.
6. 출력 형식은 기존 pre-bash와 같은 `{"hookSpecificOutput": {"hookEventName": "PreToolUse", "permissionDecision": …, "permissionDecisionReason": …}}`.

`hooks/hooks.json`의 `PreToolUse`에 항목을 하나 더한다: `"matcher": "Write|Edit|MultiEdit|NotebookEdit"`, 명령 `sh "${CLAUDE_PLUGIN_ROOT}/hooks/pre-write"`, `"timeout": 10`. `hooks/pre-write`는 stdin에 `geon-kit`이 있거나, `GEON_KIT_HOME`이 비어 있지 않고 stdin에 그 값이 있을 때만 Python(`hook pre-write`)을 띄우고, 아니면 출력 없이 종료한다.

- [ ] **Step 1: 실패하는 테스트를 쓴다**

`tests/test_protect.py`(`KitCase`를 쓰고, 개인 공간은 `GEON_KIT_HOME`을 테스트 폴더로 두고 정리한다):

```python
class ClassifyTest(KitCase):
    def space(self, rel):
        return self.repo / ".geon-kit" / rel

    def test_records_the_flow_writes_are_free(self):
        for rel in ["profile.md", "items/W001/design.md", "items/W001/plan.md",
                    "items/W001/report.md", "items/W001/conflict-U2.md",
                    "items/W001/integration-test.md", "items/W001/units/U1/impl.md",
                    "items/W001/units/U1/fix-2.md", "items/W001/units/U1/recheck-1.md",
                    "items/W001/units/U1/commit-hook-1.md", "worktrees/W001-U2/src/a.py"]:
            self.assertEqual(protect.classify(self.space(rel))[0], protect.FREE, rel)

    def test_append_only_records(self):
        self.assertEqual(protect.classify(self.space("items/W001/ledger.md")),
                         (protect.APPEND, "ledger"))
        self.assertEqual(protect.classify(self.space("items/W001/units/U1/qa.md")),
                         (protect.APPEND, "qa"))

    def test_command_owned_records_are_denied(self):
        expected = {"items/W001/state.json": "state", "items/W001/waivers.md": "waivers",
                    "items/W001/baseline/test.txt": "baseline",
                    "items/W001/units/U1/brief.md": "brief",
                    "items/W001/units/U1/answers.md": "answers",
                    "items/W001/units/U1/note.md": "note",
                    "items/W001/units/U1/evidence/qa-1-test.txt": "evidence",
                    "items/W001/units/U1/discarded-1/impl.md": "archive",
                    "items/W001/units/U1/earlier-fixes-1/fix-1.md": "archive",
                    ".gitignore": "space", "items/W001/new-file.md": "space", "": "space"}
        for rel, kind in expected.items():
            self.assertEqual(protect.classify(self.space(rel)), (protect.DENY, kind), rel)

    def test_dot_dot_and_symlink_still_land_in_the_space(self):
        tricky = self.repo / "src" / ".." / ".geon-kit" / "items" / "W001" / "state.json"
        self.assertEqual(protect.classify(tricky)[0], protect.DENY)
        (self.repo / ".geon-kit").mkdir(exist_ok=True)
        (self.tmp / "alias").symlink_to(self.repo / ".geon-kit")
        self.assertEqual(protect.classify(self.tmp / "alias" / "items" / "W001" / "waivers.md"),
                         (protect.DENY, "waivers"))

    def test_personal_space_is_denied_and_not_created(self):
        home = self.tmp / "personal"
        with mock.patch.dict(os.environ, {"GEON_KIT_HOME": str(home)}):
            self.assertEqual(protect.classify(home / "items" / "W001.md"),
                             (protect.DENY, "card"))
            self.assertEqual(protect.classify(home / "errors" / "index.json")[1], "errorlog")
            self.assertEqual(protect.classify(home / "guards.md")[1], "errorlog")
        self.assertFalse(home.exists())

    def test_paths_outside_any_space_are_free(self):
        self.assertEqual(protect.classify(self.repo / "src" / "a.py"), (protect.FREE, ""))

    def test_appends_only(self):
        self.assertTrue(protect.appends_only("a\nb\n", "a\nb\nc\n"))
        self.assertFalse(protect.appends_only("a\nb\n", "a\nB\nc\n"))
        self.assertFalse(protect.appends_only("a\nb\n", "a \nb\nc\n"))
```

`tests/test_hooks.py`에 `pre_write(tool, tool_input, cwd=None)` 도우미(입력 `{"tool_name", "tool_input", "cwd"}`로 `hook pre-write`를 부르고 `(code, decision)`을 돌려줌)와 다음 테스트를 더한다:

- `test_write_to_waivers_is_denied`: Write `…/.geon-kit/items/W001/waivers.md` → `deny`, 이유에 `geon-kit waiver add`.
- `test_write_to_design_is_silent`: Write `design.md` → `(0, None)`.
- `test_ledger_append_by_write_and_edit_is_allowed`: 기존 `ledger.md`(`# 진행 기록 — W001\n- a\n`)에 Write로 `+ "- b\n"` → 출력 없음; Edit `old_string="- a\n"`, `new_string="- a\n- b\n"` → 출력 없음.
- `test_ledger_rewrite_is_denied_with_how_to_append`: Edit `old_string="- a"`, `new_string="- x"` → `deny`, 이유에 `덧붙이기만` 과 `cat >>`; Write로 앞부분의 공백만 바꾼 내용 → `deny`.
- `test_multiedit_on_qa_checks_the_combined_result`: `qa.md`에 MultiEdit 두 개(끝에 덧붙이기 두 번) → 출력 없음; 그중 하나가 기존 `## Attempt 1 — 2026-11-24 — FAIL`을 `PASS`로 바꾸면 `deny`.
- `test_worktree_and_unrelated_paths_are_silent`: `.geon-kit/worktrees/W001-U2/src/a.py`와 `src/a.py`의 Write → `(0, None)`.
- `test_relative_path_resolves_against_cwd`: `file_path=".geon-kit/items/W001/state.json"`, `cwd=self.repo` → `deny`.
- `test_personal_space_card_is_denied`: `GEON_KIT_HOME`을 테스트 폴더로 두고 그 아래 `items/W001.md`의 Edit → `deny`, 이유에 `item new / item status`.
- `test_pre_write_ignores_broken_input`: `"not json"`, `"{}"`, `tool_input` 없는 입력 → 모두 `(0, "")`.
- `test_pre_write_wrapper_skips_python_for_unrelated_paths`: `sh hooks/pre-write`에 `{"tool_input": {"file_path": "/tmp/x/a.py"}, "cwd": "/tmp/x"}`를 넣으면 출력 없음, 종료 코드 0(테스트 폴더 이름에 `geon-kit`이 들어가지 않도록 `cwd`를 둔다).

`tests/test_plugin_layout.py`의 `test_hooks_manifest`에 `Write|Edit|MultiEdit|NotebookEdit` 항목과 `${CLAUDE_PLUGIN_ROOT}/hooks/pre-write`가 있는지 단언을 더한다.

- [ ] **Step 2: 실패를 확인한다**

Run: `python3 -m unittest discover -s tests -p 'test_protect.py'`
Expected: `ImportError: cannot import name 'protect'`

- [ ] **Step 3: `protect.py`, `hooks.pre_write`, `hook pre-write` 하위 명령, `hooks/pre-write`, `hooks.json` 항목을 위 규칙대로 구현한다**

- [ ] **Step 4: 통과를 확인한다**

Run: `python3 -m unittest discover -s tests && /usr/bin/python3 -m unittest discover -s tests && claude plugin validate ./plugins/geon-kit < /dev/null`
Expected: 전부 OK, validate 종료 코드 0

- [ ] **Step 5: 커밋한다**

```bash
git add plugins tests
git commit -m "feat: 쓰기 도구로 명령 전용 기록을 고치지 못하게 막는 훅 추가"
```

### Task 2: Bash 쓰기 판정

**Files:**
- Modify: `plugins/geon-kit/lib/geon_kit/shellparse.py`, `plugins/geon-kit/lib/geon_kit/hooks.py` (pre_bash), `plugins/geon-kit/hooks/pre-bash`, `tests/test_shellparse.py`, `tests/test_hooks.py`

**Interfaces:**
- Consumes: `protect.classify(path) -> (verdict, kind)`, `protect.deny_reason(path, kind)`, `protect.FREE / APPEND / DENY`.
- Produces: `shellparse.find(command)`의 결과에 `"writes"` 키: `[{"path": str, "mode": "append" | "overwrite" | "delete", "dir": Optional[str]}]`. `path`는 쓰인 그대로(같은 줄의 단순 대입은 풀린 뒤), `dir`은 그 명령의 `cd`/`-C` 위치(없으면 None, 호출한 쪽의 폴더). `"writes"`는 `GATED`에 넣지 않는다(커밋·push 판정과 섞지 않기 위해).

모으는 형태:
- 출력 방향 바꾸기: `> f`, `>| f`, `&> f`, `N> f` → `overwrite`; `>> f`, `&>> f`, `N>> f` → `append`. `>&N`, `N>&M`(다른 파일 기술자로 복제)과 대상이 `/dev/null`, `/dev/stdout`, `/dev/stderr`인 것은 세지 않는다. `<` 입력은 세지 않는다. 지금 읽기 도구는 방향 바꾸기 대상 단어를 명령 인자처럼 남기므로, 대상은 인자에서 빼고 `writes`로 옮긴다.
- `tee [-a] f…` → 각 `f`가 `-a`면 `append`, 아니면 `overwrite`.
- `sed -i…` / `sed --in-place…` → 마지막 인자들 중 스크립트가 아닌 파일(첫 비옵션 인자는 스크립트, `-e`/`-f`가 있으면 모든 비옵션 인자가 파일) → `overwrite`.
- `cp … dest` → `dest`만 `overwrite`. `mv src… dest` → 각 `src`는 `delete`, `dest`는 `overwrite`. `rm f…` → `delete`. `-t DIR` 형태의 `cp`/`mv`는 `DIR`을 대상으로 본다.

`pre_bash` 규칙(기존 커밋 거부·질문 판정에 더함):
- 각 `write`의 경로를 `dir`(입력 `cwd` 기준) 위에 풀고 `protect.classify`.
- `DENY` → 거부 이유에 `deny_reason`. `APPEND` 인데 `mode`가 `append`가 아님 → 거부 이유에 덧붙이기 위반 문장. `FREE`와 `APPEND`+`append`는 통과.
- 경로에 풀리지 않은 `$`가 남았고 글자에 `.geon-kit`이 들어 있으면 → 질문 이유 `geon-kit 기록 폴더를 가리키는 쓰기 대상을 풀 수 없습니다: <경로>. 명령을 확인한 뒤에만 승인하세요.` 없으면 무시.
- 거부 이유가 하나라도 있으면(커밋 거부 포함) 모두 한 번에 `deny`. 아니면 기존처럼 질문 이유를 모아 `ask`.
- 쓰기 판정 중 예외 → 대상 중 하나라도 `.geon-kit` 또는 개인 공간을 가리키면 `ask`(`geon-kit 쓰기 보호 오류: …`), 아니면 조용히.

`hooks/pre-bash` 선별 조건에 `GEON_KIT_HOME`(비어 있지 않을 때 그 값)이 stdin에 있는 경우를 더한다. 기존 `*geon-kit*` 조건이 `.geon-kit`을 이미 덮는다.

- [ ] **Step 1: 실패하는 테스트를 쓴다**

`tests/test_shellparse.py`:

```python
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
```

`tests/test_hooks.py`:

- `test_bash_append_to_waivers_is_denied`: `echo "| x |" >> .geon-kit/items/W001/waivers.md` → `deny`, 이유에 `geon-kit waiver add`.
- `test_bash_append_to_ledger_is_silent_but_overwrite_is_denied`: `cat >> .geon-kit/items/W001/ledger.md <<'EOF'⏎- a⏎EOF` → 출력 없음; `echo a > .geon-kit/items/W001/ledger.md` → `deny`, 이유에 `덧붙이기만`.
- `test_bash_writes_to_flow_records_are_silent`: `cat > .geon-kit/items/W001/design.md <<'EOF'⏎…⏎EOF` → 출력 없음.
- `test_bash_sed_on_state_and_rm_of_space_are_denied`: `sed -i '' s/A/B/ .geon-kit/items/W001/state.json` → `deny`; `rm -rf .geon-kit` → `deny`.
- `test_bash_unresolved_variable_target`: `echo x > "$OUT"` → 출력 없음; `echo x > "$X/.geon-kit/items/W001/state.json"` → `ask`.
- `test_bash_commit_and_write_denials_are_reported_together`: 단위가 `IN_QA`인 트리에서 `echo x >> .geon-kit/items/W001/waivers.md; git commit -m y` → `deny` 하나, 이유에 커밋 거부 문장과 `waiver add`가 모두 들어 있음.

- [ ] **Step 2: 실패를 확인한다**

Run: `python3 -m unittest discover -s tests -p 'test_shellparse.py'`
Expected: `KeyError: 'writes'`

- [ ] **Step 3: `shellparse`의 `writes` 수집, `pre_bash`의 쓰기 판정, `hooks/pre-bash` 선별 조건을 위 규칙대로 구현한다**

- [ ] **Step 4: 통과를 확인한다**

Run: `python3 -m unittest discover -s tests && /usr/bin/python3 -m unittest discover -s tests`
Expected: 전부 OK. 리허설 기록에 남은 Bash 명령(`tests/rehearsal/RESULTS.md`가 가리키는 로그가 아직 있으면 그 명령들)을 `shellparse.find`에 넣어, 기존 키의 결과가 이 Task 전과 같음을 확인하고 보고에 적는다.

- [ ] **Step 5: 커밋한다**

```bash
git add plugins tests
git commit -m "feat: Bash 쓰기로 명령 전용 기록을 고치지 못하게 막음"
```

### Task 3: 규칙 글, 안내서, 버전

**Files:**
- Modify: `plugins/geon-kit/skills/working-rules/SKILL.md`, `plugins/geon-kit/agents/qa.md`(필요한 경우만), `README.md`, `plugins/geon-kit/.claude-plugin/plugin.json`, `plugins/geon-kit/lib/geon_kit/__init__.py`, `tests/test_plugin_layout.py`

- `working-rules`에 규칙 하나를 더한다(영어, 기존 규칙들과 같은 형식): geon-kit's records under `.geon-kit/` and the personal space are written by its commands; a session or agent writes only `profile.md`, `design.md`, `plan.md`, `report.md`, the note files, `impl.md`, `fix-<r>.md`, `recheck-<r>.md`, `commit-hook-<r>.md`, and appends to `ledger.md` and `qa.md`; a refused write names the command to use instead. 규칙 9개의 번호와 기존 문장은 바꾸지 않고 10번으로 더한다.
- `agents/qa.md`의 `qa.md` 덧붙이기 안내가 덧붙이기 전용 규칙과 맞는지 확인한다(앞의 내용을 바꾸지 않고 끝에 덧붙임). 맞으면 바꾸지 않는다.
- README의 장치 표에 `쓰기 보호` 행을 더한다: 언제(Claude가 Write·Edit·MultiEdit·NotebookEdit 도구를 쓰기 직전, 그리고 Bash의 `>`, `>>`, `tee`, `sed -i`, `cp`, `mv`, `rm`), 하는 일(명령 전용 기록이면 거부하고 쓸 명령을 알려 줌, `ledger.md`·`qa.md`는 덧붙이기만, worktree와 흐름이 쓰는 기록은 그대로), 한계(파이썬 같은 프로그램 안의 파일 쓰기는 보지 못함).
- 버전을 `0.2.0`으로: `plugin.json`, `__version__`, `test_launcher_prints_version`의 기대값.

- [ ] **Step 1: `test_launcher_prints_version`의 기대값을 `geon-kit 0.2.0`으로 바꾸고 실패를 확인한다**

Run: `python3 -m unittest discover -s tests -p 'test_plugin_layout.py'`
Expected: `AssertionError: 'geon-kit 0.1.0' != 'geon-kit 0.2.0'`

- [ ] **Step 2: 버전, 규칙 글, README를 위 내용대로 바꾼다**

- [ ] **Step 3: 통과를 확인한다**

Run: `python3 -m unittest discover -s tests && /usr/bin/python3 -m unittest discover -s tests && claude plugin validate . < /dev/null && claude plugin validate ./plugins/geon-kit < /dev/null`
Expected: 전부 OK, validate 둘 다 종료 코드 0

- [ ] **Step 4: 커밋한다**

```bash
git add README.md plugins tests
git commit -m "docs: 쓰기 보호 규칙과 안내를 더하고 버전을 0.2.0으로 올림"
```

### Task 4: 리허설로 정상 흐름이 막히지 않는지 확인

**Files:**
- Modify: `tests/rehearsal/RESULTS.md`

정상 흐름이 쓰는 파일이 하나도 거부되지 않는지 실제 세션으로 확인한다. `s1-serial`, `s2-parallel`, `s3-fix-resume`을 새 연습 저장소에서 `tests/rehearsal/run.sh`로 돌린다(각 턴은 백그라운드, 기록 파일, 바깥 세션의 환경 변수 제거, 사용자 설정을 읽지 않음 — 기존 실행기 그대로).

- [ ] **Step 1: 세 시나리오를 돌린다**

Run: `sh tests/rehearsal/run.sh <시나리오> "$(sh tests/rehearsal/make-practice-repo.sh "<새 폴더>/practice" | tail -1)"` (세 시나리오 각각)
Expected: 세 시나리오 모두 실행기의 검사가 통과한다.

- [ ] **Step 2: 거부가 없었는지 기록에서 확인한다**

각 시나리오의 stream-json 기록에서 `PreToolUse` 훅 응답 중 `permissionDecision`이 `deny`인 것을 모두 찾는다. 정상 흐름에서 나온 거부가 0건이어야 한다. 하나라도 있으면 어떤 파일, 어떤 도구였는지 보고하고, 허용 목록이 빠뜨린 정상 기록이면 Task 1의 판정 규칙과 테스트를 고친 뒤 그 시나리오를 다시 돌린다(최대 두 번).

- [ ] **Step 3: `tests/rehearsal/RESULTS.md`에 날짜가 붙은 구획을 더한다**

시나리오별 통과 여부, 걸린 시간, 쓰기 보호 훅이 실행된 횟수와 거부 0건(또는 찾은 것과 고친 것), 기록 폴더 경로.

- [ ] **Step 4: 커밋한다**

```bash
git add tests/rehearsal/RESULTS.md
git commit -m "test: 쓰기 보호 뒤 리허설 결과 기록"
```
