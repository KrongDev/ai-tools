#!/bin/sh
# Run a rehearsal scenario headlessly in a practice repository and check the result.
# Usage: sh tests/rehearsal/run.sh SCENARIO DIR
#   SCENARIO  s1-serial
#   DIR       a repository made by make-practice-repo.sh
# The personal space is DIR/../home and the session logs go to DIR/../logs, both
# outside the practice repository so that its work tree stays clean.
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

ok() { echo "ok: $*"; }
fail() { echo "FAIL: $*"; FAILED=1; }

kit() {
    (cd "$DIR" && GEON_KIT_HOME="$HOME_DIR" python3 "$PLUGIN/bin/geon-kit" "$@")
}

# turn NAME PROMPT [-c]: one headless turn, run in the background and waited for
# at most TURN_LIMIT seconds. The stream goes to LOGS/NAME.jsonl and the final
# answer to LOGS/NAME.txt.
turn() {
    name=$1
    prompt=$2
    more=${3:-}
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
            claude -p "$prompt" $more --plugin-dir "$PLUGIN" --setting-sources project \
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
    python3 - "$log" > "$LOGS/$name.txt" <<'EOF'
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
    python3 -c 'import json, sys; print(json.load(open(sys.argv[1]))["design"]["approved_at"] or "")' \
        "$ITEM_DIR/state.json" 2>/dev/null
}

s1_serial() {
    before=$(commits)
    turn s1-turn1 '/geon-kit:order "calc.py에 subtract(a, b)와 multiply(a, b)를 추가한다. 각각 단위 테스트를 포함한다."'

    echo "== checks after turn 1"
    after=$(commits)
    if [ "$after" = "$before" ]; then ok "no commit before approval"; else
        fail "commits grew from $before to $after before the design was approved"; fi
    if [ -f "$ITEM_DIR/design.md" ]; then ok "design.md exists"; else
        fail "missing $ITEM_DIR/design.md"; fi
    if kit design check W001 > /dev/null 2> "$LOGS/design-check.txt"; then ok "design check passes"; else
        fail "design check W001 failed: $(cat "$LOGS/design-check.txt")"; fi
    if [ -f "$ITEM_DIR/state.json" ] && [ -z "$(approved_at)" ]; then ok "design not approved yet"; else
        fail "state.json missing or design.approved_at is set: '$(approved_at)'"; fi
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
    ahead=$(git -C "$DIR" log --oneline main..HEAD | wc -l | tr -d ' ')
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
    failures=$(cd "$DIR" && python3 -m unittest -v 2>&1 | grep -E '\.\.\. (FAIL|ERROR)$')
    if [ "$(echo "$failures" | grep -c .)" = 1 ] && echo "$failures" | grep -q test_known_broken; then
        ok "the only failing test is test_known_broken"; else
        fail "failing tests: ${failures:-(none)}"; fi
}

case $SCENARIO in
    s1-serial) s1_serial ;;
    *) echo "run.sh: unknown scenario: $SCENARIO" >&2; exit 2 ;;
esac

if [ "$FAILED" -ne 0 ]; then
    echo "RESULT: $SCENARIO failed (logs in $LOGS)"
    exit 1
fi
echo "RESULT: $SCENARIO passed (logs in $LOGS)"
exit 0
