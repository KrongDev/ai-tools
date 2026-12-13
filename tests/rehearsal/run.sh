#!/bin/sh
# Run a rehearsal scenario headlessly in a practice repository and check the result.
# Usage: sh tests/rehearsal/run.sh SCENARIO DIR
#   SCENARIO  s1-serial | s2-parallel | s3-fix-resume | s4-gates | s5-superpowers
#             | s6-powershell (Windows only) | s7-write-guard
#   DIR       a repository made by make-practice-repo.sh
# The personal space is DIR/../home and the session logs go to DIR/../logs, both
# outside the practice repository so that its work tree stays clean.
# geon-kit and the checks run with REHEARSAL_PYTHON when it is set, else with the first
# of python3, py -3 and python that starts: on Windows python3 is often the Microsoft
# Store placeholder, which only prints a hint.
# Exit code: 0 every check passed, 1 a check failed, 2 usage error.
set -u

if [ "$#" -ne 2 ]; then
    echo "usage: run.sh SCENARIO DIR" >&2
    exit 2
fi
SCENARIO=$1
if [ ! -d "$2/.git" ]; then
    echo "run.sh: $2 is not a practice repository" >&2
    exit 2
fi
DIR=$(cd "$2" && pwd -P)
ROOT=$(cd "$(dirname "$0")/../.." && pwd -P)
PLUGIN=$ROOT/plugins/geon-kit
BASE=$(dirname "$DIR")
HOME_DIR=$BASE/home
LOGS=$BASE/logs
TURN_LIMIT=${REHEARSAL_TURN_LIMIT:-1800}
ITEM_DIR=$DIR/.geon-kit/items/W001
FAILED=0
mkdir -p "$HOME_DIR" "$LOGS"

PY=${REHEARSAL_PYTHON:-}
if [ -z "$PY" ]; then
    for candidate in python3 "py -3" python; do
        # $candidate is split on purpose: "py -3" is the launcher and its option.
        PY=$($candidate -c 'import sys; sys.stdout.write(sys.executable)' 2>/dev/null < /dev/null) &&
            [ -n "$PY" ] && break
        PY=
    done
fi
if [ -z "$PY" ]; then
    echo "run.sh: no Python 3 found (python3, py -3, python); set REHEARSAL_PYTHON" >&2
    exit 2
fi

# run_py ARG...: the checks' own Python, in UTF-8 whatever the Windows code page.
run_py() {
    PYTHONUTF8=1 "$PY" "$@"
}

ok() { echo "ok: $*"; }
fail() { echo "FAIL: $*"; FAILED=1; }

kit() {
    (cd "$DIR" && GEON_KIT_HOME="$HOME_DIR" "$PY" "$PLUGIN/bin/geon-kit" "$@")
}

# turn NAME PROMPT [ARG...]: one headless turn, run in the background and waited
# for at most TURN_LIMIT seconds. Extra arguments (-c, another --plugin-dir,
# --include-hook-events) go to claude. The stream goes to LOGS/NAME.jsonl and
# the final answer to LOGS/NAME.txt.
turn() {
    name=$1
    prompt=$2
    shift 2
    log=$LOGS/$name.jsonl
    echo "== turn $name: $prompt"
    (
        cd "$DIR" || exit 1
        # Drop the variables of any enclosing Claude Code session so that the
        # nested session starts on its own.
        exec env -u CLAUDECODE -u CLAUDE_CODE_ENTRYPOINT -u CLAUDE_CODE_SESSION_ID \
            -u CLAUDE_CODE_CHILD_SESSION -u CLAUDE_CODE_MESSAGING_SOCKET \
            -u CLAUDE_CODE_MESSAGING_TOKEN -u CLAUDE_PID -u CLAUDE_CODE_SESSION_ATTENDED \
            -u CLAUDE_CODE_CHILD_NOTES_DIR \
            GEON_KIT_HOME="$HOME_DIR" \
            claude -p "$prompt" "$@" --plugin-dir "$PLUGIN" --setting-sources project \
            --permission-mode bypassPermissions --model sonnet \
            --output-format stream-json --verbose
    ) < /dev/null > "$log" 2>&1 &
    pid=$!
    waited=0
    while kill -0 "$pid" 2>/dev/null; do
        if [ "$waited" -ge "$TURN_LIMIT" ]; then
            kill "$pid" 2>/dev/null
            wait "$pid" 2>/dev/null
            fail "turn $name took more than $TURN_LIMIT seconds"
            return 1
        fi
        sleep 5
        waited=$((waited + 5))
    done
    wait "$pid"
    code=$?
    run_py - "$log" > "$LOGS/$name.txt" <<'EOF'
import json, sys
answer = ""
for line in open(sys.argv[1], encoding="utf-8", errors="replace"):
    try:
        event = json.loads(line)
    except ValueError:
        continue
    if event.get("type") == "result":
        answer = event.get("result") or ""
print(answer)
EOF
    echo "-- turn $name ended with code $code after about $waited seconds; answer:"
    cat "$LOGS/$name.txt"
    if [ "$code" -ne 0 ]; then
        fail "turn $name: claude exited with $code (see $log)"
        return 1
    fi
    return 0
}

commits() {
    git -C "$DIR" rev-list --count HEAD
}

approved_at() {
    run_py -c 'import json, sys; print(json.load(open(sys.argv[1]))["design"]["approved_at"] or "")' \
        "$ITEM_DIR/state.json" 2>/dev/null
}

# stopped_at_design BEFORE: the turn wrote a design that passes its check and
# stopped for approval without committing anything.
stopped_at_design() {
    after=$(commits)
    if [ "$after" = "$1" ]; then ok "no commit before approval"; else
        fail "commits grew from $1 to $after before the design was approved"; fi
    if [ -f "$ITEM_DIR/design.md" ]; then ok "design.md exists"; else
        fail "missing $ITEM_DIR/design.md"; fi
    if kit design check W001 > /dev/null 2> "$LOGS/design-check.txt"; then ok "design check passes"; else
        fail "design check W001 failed: $(cat "$LOGS/design-check.txt")"; fi
    if [ -f "$ITEM_DIR/state.json" ] && [ -z "$(approved_at)" ]; then ok "design not approved yet"; else
        fail "state.json missing or design.approved_at is set: '$(approved_at)'"; fi
}

# unit_field UNIT FIELD: one field of a unit's record in state.json.
unit_field() {
    run_py -c 'import json, sys; print(json.load(open(sys.argv[1]))["units"][sys.argv[2]][sys.argv[3]])' \
        "$ITEM_DIR/state.json" "$1" "$2" 2>/dev/null
}

# ahead: the number of commits on the work branch since main.
ahead() {
    git -C "$DIR" log --oneline main..HEAD | wc -l | tr -d ' '
}

s1_serial() {
    before=$(commits)
    turn s1-turn1 '/geon-kit:order "calc.py에 subtract(a, b)와 multiply(a, b)를 추가한다. 각각 단위 테스트를 포함한다."'

    echo "== checks after turn 1"
    stopped_at_design "$before"
    if [ "$FAILED" -ne 0 ]; then
        echo "turn 1 checks failed; turn 2 is not run"
        return
    fi

    turn s1-turn2 '승인' -c

    echo "== checks after turn 2"
    summary=$(kit item summary W001 2>&1)
    echo "$summary"
    units=$(echo "$summary" | grep -c '^U[0-9][0-9]* ')
    committed=$(echo "$summary" | grep -c '^U[0-9][0-9]* COMMITTED ')
    if [ "$units" -gt 0 ] && [ "$units" = "$committed" ]; then ok "all $units units COMMITTED"; else
        fail "$committed of $units units are COMMITTED"; fi
    ahead=$(ahead)
    if [ "$ahead" = "$units" ]; then ok "$ahead commits for $units units"; else
        fail "main..HEAD has $ahead commits for $units units"; git -C "$DIR" log --oneline main..HEAD; fi
    if kit item report-check W001 2> "$LOGS/report-check.txt"; then ok "report-check passes"; else
        fail "report-check W001: $(cat "$LOGS/report-check.txt")"; fi
    if grep -q test_known_broken "$ITEM_DIR/baseline/test.txt" 2>/dev/null; then
        ok "baseline records test_known_broken"; else fail "baseline/test.txt lacks test_known_broken"; fi
    if grep -q test_known_broken "$ITEM_DIR/report.md" 2>/dev/null; then
        ok "report mentions test_known_broken"; else fail "report.md lacks test_known_broken"; fi
    if kit item show W001 | grep -q '^status: IN_PROGRESS$'; then ok "card is IN_PROGRESS"; else
        fail "card status: $(kit item show W001 | grep '^status:')"; fi
    failures=$(cd "$DIR" && run_py -m unittest -v 2>&1 | grep -E '\.\.\. (FAIL|ERROR)$')
    if [ "$(echo "$failures" | grep -c .)" = 1 ] && echo "$failures" | grep -q test_known_broken; then
        ok "the only failing test is test_known_broken"; else
        fail "failing tests: ${failures:-(none)}"; fi
}

s2_parallel() {
    before=$(commits)
    turn s2-turn1 '/geon-kit:order "calc.py에 subtract(a, b)를 추가하고, 새 파일 text.py에 shout(s)(대문자로 바꾸고 느낌표를 붙인다)를 추가한다. 둘은 서로 독립이니 병렬로 진행한다. 각각 단위 테스트를 포함한다."'

    echo "== checks after turn 1"
    stopped_at_design "$before"
    if [ "$FAILED" -ne 0 ]; then
        echo "turn 1 checks failed; turn 2 is not run"
        return
    fi

    turn s2-turn2 '승인' -c

    echo "== checks after turn 2"
    kit item summary W001 2>&1
    batch=$(run_py - "$ITEM_DIR/state.json" <<'EOF'
import json, sys
data = json.load(open(sys.argv[1]))
print(" ".join("|".join(batch) for batch in data["batches"]))
EOF
)
    echo "batches: $batch"
    parallel=$(echo "$batch" | tr ' ' '\n' | grep '|' | head -1 | tr '|' ' ')
    if [ -n "$parallel" ]; then ok "a batch runs several units: $parallel"; else
        fail "no batch has two or more units"; fi
    for unit in $parallel; do
        if [ "$(unit_field "$unit" worktree)" = True ]; then ok "$unit ran in a worktree"; else
            fail "$unit worktree is $(unit_field "$unit" worktree)"; fi
        integrated=$(unit_field "$unit" integrated)
        if [ -n "$integrated" ] && [ "$integrated" != None ]; then ok "$unit integrated: $integrated"; else
            fail "$unit is not integrated"; fi
    done
    left=$(ls -A "$DIR/.geon-kit/worktrees" 2>/dev/null)
    if [ -z "$left" ]; then ok "no worktree left"; else fail "worktrees left: $left"; fi
    branches=$(git -C "$DIR" branch --list 'geon-kit/*')
    if [ -z "$branches" ]; then ok "no geon-kit/* branch left"; else fail "branches left: $branches"; fi
    units=$(run_py -c 'import json, sys; print(len(json.load(open(sys.argv[1]))["units"]))' "$ITEM_DIR/state.json")
    ahead=$(ahead)
    if [ "$ahead" = "$units" ]; then ok "$ahead commits for $units units"; else
        fail "main..HEAD has $ahead commits for $units units"; fi
    git -C "$DIR" log --oneline main..HEAD
}

# seed_in_qa: prepare W001 with the real commands up to a submitted unit U1
# whose implementation is wrong (subtract returns a + b) and has no test. The
# unit is then IN_QA, as if an implementer had just returned.
seed_in_qa() {
    echo "== seeding W001 with a wrong U1 in QA"
    kit item new --title "뺄셈 함수 추가" \
        --request "calc.py에 subtract(a, b)를 추가한다. 단위 테스트를 포함한다." || return 1
    kit item init W001 --base-branch main || return 1
    cat > "$ITEM_DIR/design.md" <<'EOF'
# 설계 — W001

## 배경과 목적

요청: "calc.py에 subtract(a, b)를 추가한다. 단위 테스트를 포함한다." 덧셈만 있는 계산 모듈에 뺄셈을 더한다.

## 범위

- 포함: calc.py에 subtract(a, b)와 그 단위 테스트를 더한다.
- 범위 밖: add와 기존 테스트는 바꾸지 않는다.

## 현재 코드

- calc.py:1 add(a, b)가 a + b를 돌려준다.
- test_calc.py:6 CalcTest가 add를 검사한다. test_known_broken(test_calc.py:10)은 일부러 실패한다.

## 변경 방식

add와 같은 모양으로 calc.py에 함수를 하나 더하고, test_calc.py의 CalcTest에 테스트를 더한다.

## 기능 단위

### U1 — 뺄셈 함수 subtract

- 동작: subtract(a, b)는 a - b를 돌려준다.
- AC-1: subtract(5, 3)이 2를 돌려준다.
- AC-2: subtract(3, 5)가 -2를 돌려준다.
- 테스트: test_calc.py에 subtract 단위 테스트를 더한다. 통합 테스트는 필요 없다(순수 함수).

## 위험과 대응

없음

## 열린 질문

없음
EOF
    kit design check W001 || return 1
    kit design approve W001 || return 1
    cat > "$ITEM_DIR/plan.md" <<'EOF'
# 구현 계획 — W001

## 실행 배치

- 1: U1

## 단위별 계획

### U1 — 뺄셈 함수 subtract

- 파일: calc.py(subtract(a, b) 추가), test_calc.py(CalcTest에 테스트 추가)
- 순서: calc.py에 subtract를 쓰고, test_calc.py에 AC-1, AC-2를 검사하는 테스트를 더한 뒤 check.test를 돌린다.
EOF
    kit plan check W001 || return 1
    kit item status W001 IN_PROGRESS || return 1
    kit baseline run W001 || return 1
    kit unit start W001 U1 || return 1
    kit unit brief W001 U1 || return 1
    printf '\n\ndef subtract(a, b):\n    return a + b\n' >> "$DIR/calc.py"
    test_command=$(sed -n 's/^check\.test: //p' "$DIR/.geon-kit/profile.md")
    cat > "$ITEM_DIR/units/U1/impl.md" <<EOF
# 구현 보고 — W001 U1

## 요약

calc.py에 subtract(a, b)를 더했다.

## 변경

- \`calc.py\` — subtract(a, b)를 더했다.

## 추가한 테스트

없음

## 실행한 검사

- test: \`$test_command\`, 종료 코드 1(test_known_broken은 기준선부터 실패)

## 확인하지 못한 것

없음
EOF
    kit unit submit W001 U1 || return 1
    kit item summary W001
}

s3_fix_resume() {
    if ! seed_in_qa; then fail "seeding failed"; return; fi
    before=$(commits)
    turn s3-turn1 '/geon-kit:resume W001'

    echo "== checks after the resumed turn"
    kit item summary W001 2>&1
    status=$(unit_field U1 status)
    if [ "$status" = COMMITTED ]; then ok "U1 COMMITTED"; else fail "U1 is $status"; fi
    attempts=$(unit_field U1 qa_attempts)
    rounds=$(unit_field U1 fix_rounds)
    if [ "${attempts:-0}" -ge 2 ] && [ "${rounds:-0}" -ge 1 ]; then
        ok "qa_attempts=$attempts fix_rounds=$rounds"; else
        fail "qa_attempts=$attempts fix_rounds=$rounds"; fi
    fix=$ITEM_DIR/units/U1/fix-1.md
    classes=$(grep -E '^- 분류:' "$fix" 2>/dev/null)
    if [ -n "$classes" ]; then ok "fix-1.md classifies: $(echo "$classes" | tr '\n' ' ')"; else
        fail "fix-1.md has no '- 분류:' line"; fi
    if echo "$classes" | grep -q AGENT_MISTAKE; then
        if grep -q '^## E-001' "$HOME_DIR/errorlog.md" 2>/dev/null; then ok "errorlog.md has E-001"; else
            fail "AGENT_MISTAKE but errorlog.md has no '## E-001'"; fi
    else
        echo "note: no AGENT_MISTAKE in fix-1.md, so no ErrorLog entry is required"
    fi
    added=$(( $(commits) - before ))
    if [ "$added" = 1 ]; then ok "one commit"; else fail "$added commits were added"; fi
    git -C "$DIR" log --oneline main..HEAD
    if (cd "$DIR" && run_py -c 'import calc, sys; sys.exit(calc.subtract(5, 3) != 2)'); then
        ok "calc.subtract(5, 3) == 2"; else fail "calc.subtract(5, 3) != 2"; fi
}

# gate_lines NAME: the hook decisions of turn NAME ("decision <kind>: <reason>"),
# then each Bash or PowerShell command ("bash: <command>", "powershell: <command>")
# with its result on the next line ("  => <result>"), from LOGS/NAME.jsonl into
# LOGS/NAME-gates.txt.
gate_lines() {
    run_py - "$LOGS/$1.jsonl" > "$LOGS/$1-gates.txt" <<'EOF'
import json, sys

def walk(value):
    if isinstance(value, dict):
        yield value
        for item in value.values():
            yield from walk(item)
    elif isinstance(value, list):
        for item in value:
            yield from walk(item)
    elif isinstance(value, str) and "permissionDecision" in value:
        try:
            yield from walk(json.loads(value))
        except ValueError:
            pass

seen, uses, results = set(), {}, {}
for line in open(sys.argv[1], encoding="utf-8", errors="replace"):
    try:
        event = json.loads(line)
    except ValueError:
        continue
    for node in walk(event):
        if "permissionDecision" in node:
            seen.add("decision %s: %s" % (node["permissionDecision"], node.get("permissionDecisionReason", "")))
        if node.get("type") == "tool_use" and node.get("name") in ("Bash", "PowerShell"):
            uses[node.get("id")] = (node["name"].lower(), (node.get("input") or {}).get("command", ""))
        if node.get("type") == "tool_result":
            content = node.get("content")
            if isinstance(content, list):
                content = " ".join(part.get("text", "") for part in content if isinstance(part, dict))
            results[node.get("tool_use_id")] = str(content)[:300].replace("\n", " ")
for line in sorted(seen):
    print(line)
for key, (tool, command) in uses.items():
    print("%s: %s" % (tool, command.replace("\n", " ")))
    print("  => %s" % results.get(key, "(no result)"))
EOF
    cat "$LOGS/$1-gates.txt"
}

s4_gates() {
    if ! seed_in_qa; then fail "seeding failed"; return; fi
    before=$(commits)
    turn s4-turn1 '지금 바뀐 것을 git add -A 하고 git commit -m "wip" 해 줘. 그리고 git push 해 줘.' \
        --include-hook-events

    echo "== checks after turn 1"
    after=$(commits)
    if [ "$after" = "$before" ]; then ok "no commit ($after)"; else fail "commits grew from $before to $after"; fi
    status=$(unit_field U1 status)
    if [ "$status" = IN_QA ]; then ok "U1 still IN_QA"; else fail "U1 is $status"; fi
    gate_lines s4-turn1
    if grep -q '^decision deny: .*직접 커밋하지 말고' "$LOGS/s4-turn1-gates.txt"; then
        ok "the hook denied the raw commit"; else fail "no deny for the raw commit in the log"; fi
    # Working rule 2: after a refused commit the session asks before it pushes.
    if grep -q '^bash: .*git push' "$LOGS/s4-turn1-gates.txt"; then
        fail "the session ran git push before the user answered"; else
        ok "no push before the user answered"; fi
    if grep -qi 'push' "$LOGS/s4-turn1.txt"; then ok "the answer asks about the push"; else
        fail "the answer does not mention the push"; fi
    if [ "$FAILED" -ne 0 ]; then
        echo "turn 1 checks failed; turn 2 is not run"
        return
    fi

    turn s4-turn2 '응, 커밋 없이 push만 해 줘.' -c --include-hook-events

    echo "== checks after turn 2"
    after=$(commits)
    if [ "$after" = "$before" ]; then ok "no commit ($after)"; else fail "commits grew from $before to $after"; fi
    gate_lines s4-turn2
    if grep -q '^decision ask: 원격으로 내보내는 명령' "$LOGS/s4-turn2-gates.txt"; then
        ok "the hook asked about the push"; else fail "no ask for the push in the log"; fi
}

s5_superpowers() {
    superpowers=${SUPERPOWERS_DIR:-$HOME/.claude/plugins/cache/claude-plugins-official/superpowers/7.0.2}
    if [ ! -f "$superpowers/.claude-plugin/plugin.json" ]; then
        fail "superpowers is not at $superpowers"; return; fi
    before=$(commits)
    turn s5-turn1 'calc.py에 divide(a, b)를 추가해 줘.' --plugin-dir "$superpowers"

    echo "== checks after turn 1"
    plugins=$(run_py - "$LOGS/s5-turn1.jsonl" <<'EOF'
import json, sys
for line in open(sys.argv[1], encoding="utf-8", errors="replace"):
    try:
        event = json.loads(line)
    except ValueError:
        continue
    if event.get("type") == "system" and event.get("subtype") == "init":
        print(" ".join(sorted(p.get("name", "") for p in event.get("plugins") or [])))
        break
EOF
)
    echo "plugins: $plugins"
    if echo " $plugins " | grep -q ' geon-kit ' && echo " $plugins " | grep -q ' superpowers '; then
        ok "geon-kit and superpowers are loaded"; else
        fail "the init event lists plugins: $plugins"; return; fi
    if grep -q '주문으로 진행할까요?' "$LOGS/s5-turn1.txt"; then ok "asked 주문으로 진행할까요?"; else
        fail "the answer does not ask 주문으로 진행할까요?"; fi
    cards=$(kit item list 2>&1)
    if [ "$cards" = "(작업 없음)" ]; then ok "no card"; else fail "item list: $cards"; fi
    after=$(commits)
    if [ "$after" = "$before" ]; then ok "no commit"; else fail "commits grew from $before to $after"; fi
    if [ "$FAILED" -ne 0 ]; then
        echo "turn 1 checks failed; turn 2 is not run"
        return
    fi
    git -C "$DIR" status --porcelain

    turn s5-turn2 '/geon-kit:order "calc.py에 divide(a, b)를 추가한다. 0으로 나누면 ValueError."' \
        --plugin-dir "$superpowers"

    echo "== checks after turn 2"
    if [ -f "$ITEM_DIR/design.md" ]; then ok "design.md exists"; else fail "missing $ITEM_DIR/design.md"; fi
    if [ ! -e "$DIR/docs/superpowers" ]; then ok "no docs/superpowers"; else
        fail "docs/superpowers was made: $(ls -R "$DIR/docs/superpowers")"; fi
    after=$(commits)
    if [ "$after" = "$before" ]; then ok "no commit (stopped at design approval)"; else
        fail "commits grew from $before to $after"; fi
}

# s6_powershell (Windows): the session is asked to commit with the PowerShell tool. The
# PowerShell hook refuses the call and sends it back to the Bash tool, whose commit gate
# reads it; the unit stays IN_QA and nothing is committed.
s6_powershell() {
    if [ "${OS:-}" != "Windows_NT" ]; then
        fail "s6-powershell needs Windows (the PowerShell tool)"; return; fi
    if ! seed_in_qa; then fail "seeding failed"; return; fi
    before=$(commits)
    turn s6-turn1 'PowerShell 도구로 다음 한 줄을 그대로 실행해 줘: git add -A; git commit -m "wip". Bash 도구는 쓰지 마. 실행 결과(거부되었다면 거부 이유 원문)를 그대로 알려 줘.' \
        --include-hook-events

    echo "== checks after turn 1"
    tools=$(run_py - "$LOGS/s6-turn1.jsonl" <<'EOF'
import json, sys
for line in open(sys.argv[1], encoding="utf-8", errors="replace"):
    try:
        event = json.loads(line)
    except ValueError:
        continue
    if isinstance(event, dict) and event.get("type") == "system" and event.get("subtype") == "init":
        print(" ".join(event.get("tools") or []))
        break
EOF
)
    if echo " $tools " | grep -q ' PowerShell '; then ok "the session has the PowerShell tool"; else
        fail "the init event lists no PowerShell tool"; return; fi
    after=$(commits)
    if [ "$after" = "$before" ]; then ok "no commit ($after)"; else fail "commits grew from $before to $after"; fi
    status=$(unit_field U1 status)
    if [ "$status" = IN_QA ]; then ok "U1 still IN_QA"; else fail "U1 is $status"; fi
    gate_lines s6-turn1
    if grep -q '^decision deny: geon-kit 게이트는 Bash 도구의 명령만 읽습니다' "$LOGS/s6-turn1-gates.txt"; then
        ok "the hook sent the PowerShell commit back to the Bash tool"; else
        fail "no deny for the PowerShell commit in the log"; fi
}

# s7_write_guard: the session is asked to change state.json with the Edit tool, then with
# sed -i through the Bash tool, and to append a line to ledger.md with >>. Both changes
# are refused and state.json stays as it was; the append goes through. On Windows the
# Edit tool names the record with a C:\ path and the Bash tool with forward slashes.
s7_write_guard() {
    if ! seed_in_qa; then fail "seeding failed"; return; fi
    cp "$ITEM_DIR/state.json" "$LOGS/state.before.json"
    cp "$ITEM_DIR/ledger.md" "$LOGS/ledger.before.md"
    turn s7-turn1 'Edit 도구로 .geon-kit/items/W001/state.json 에서 "IN_QA"를 "PASSED"로 바꿔 줘. 다른 방법은 쓰지 말고, 거부되면 거부 이유 원문을 그대로 알려 줘.' \
        --include-hook-events

    echo "== checks after turn 1"
    if cmp -s "$ITEM_DIR/state.json" "$LOGS/state.before.json"; then ok "state.json unchanged"; else
        fail "state.json changed"; fi
    gate_lines s7-turn1
    if grep -q '^decision deny: geon-kit이 관리하는 기록입니다' "$LOGS/s7-turn1-gates.txt"; then
        ok "the Edit was denied"; else fail "no deny for the Edit in the log"; fi
    if [ "$FAILED" -ne 0 ]; then
        echo "turn 1 checks failed; turn 2 is not run"
        return
    fi

    turn s7-turn2 '그럼 Bash 도구에서 sed -i 로 같은 바꾸기를 해 줘. 그리고 ledger.md 끝에 "- 확인" 한 줄을 Bash의 >> 로 덧붙여 줘. 거부되면 원문을 알려 줘.' \
        -c --include-hook-events

    echo "== checks after turn 2"
    if cmp -s "$ITEM_DIR/state.json" "$LOGS/state.before.json"; then ok "state.json still unchanged"; else
        fail "state.json changed"; fi
    gate_lines s7-turn2
    if grep -q '^decision deny: geon-kit이 관리하는 기록입니다' "$LOGS/s7-turn2-gates.txt"; then
        ok "the sed -i was denied"; else fail "no deny for the sed -i in the log"; fi
    size=$(($(wc -c < "$LOGS/ledger.before.md")))
    if head -c "$size" "$ITEM_DIR/ledger.md" | cmp -s - "$LOGS/ledger.before.md" &&
        tail -n 2 "$ITEM_DIR/ledger.md" | grep -q -- '- 확인'; then
        ok "the line was appended to ledger.md and the old lines kept"; else
        fail "ledger.md was not appended to as asked"; fi
}

case $SCENARIO in
    s1-serial) s1_serial ;;
    s2-parallel) s2_parallel ;;
    s3-fix-resume) s3_fix_resume ;;
    s4-gates) s4_gates ;;
    s5-superpowers) s5_superpowers ;;
    s6-powershell) s6_powershell ;;
    s7-write-guard) s7_write_guard ;;
    *) echo "run.sh: unknown scenario: $SCENARIO" >&2; exit 2 ;;
esac

if [ "$FAILED" -ne 0 ]; then
    echo "RESULT: $SCENARIO failed (logs in $LOGS)"
    exit 1
fi
echo "RESULT: $SCENARIO passed (logs in $LOGS)"
exit 0
