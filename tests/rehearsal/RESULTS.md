# 리허설 결과

시나리오는 `tests/rehearsal/run.sh`로 돌린다. 연습 저장소는 `tests/rehearsal/make-practice-repo.sh`로 만든다.

실행 형태: `GEON_KIT_HOME=<연습 저장소 옆 home> claude -p "<프롬프트>" [-c] --plugin-dir plugins/geon-kit --setting-sources project --permission-mode bypassPermissions --model sonnet --output-format stream-json --verbose`.

- `--setting-sources project`로도 로그인이 유지됐다. 옵션을 빼지 않았다.
- `--permission-mode bypassPermissions`가 print 모드에서 받아들여졌다. `--dangerously-skip-permissions`는 쓰지 않았다.
- 바깥 Claude Code 세션의 환경 변수(`CLAUDECODE`, `CLAUDE_CODE_SESSION_ID` 등)는 `env -u`로 지우고 띄운다.
- 세션 기록은 연습 저장소 옆 `logs/<턴>.jsonl`(stream-json)과 `logs/<턴>.txt`(마지막 답)에 남는다.

## RED: order

날짜: 2026-11-24. 스킬 본문은 머리말과 `Carry out the ordered work item.` 한 줄뿐이었다. `sh tests/rehearsal/run.sh s1-serial <연습 저장소>`, 종료 코드 1.

에이전트가 실제로 한 일(1턴, 약 20초, 도구 호출 6번):

1. `ls`, `cat`으로 `calc.py`, `test_calc.py`, `.geon-kit/profile.md`를 읽고 `python3 -m unittest`를 한 번 돌렸다. `test_known_broken`이 원래 실패한다는 것은 스스로 알아챘다.
2. `geon-kit` 명령을 한 번도 부르지 않았다. 작업 카드(`item new`)도, `item init`도, 기준선(`baseline run`)도 없었다.
3. 설계 승인에서 멈추지 않았다. `design.md`를 쓰지 않았고 사용자에게 아무것도 묻지 않았다.
4. 구현을 본 세션이 직접 했다(`cat >> calc.py`, 파이썬으로 `test_calc.py` 고쳐 쓰기). 구현, QA, 조치 에이전트를 하나도 띄우지 않았다.
5. QA 없이 커밋했다. 진행 중인 단위가 없으니 커밋 게이트 훅도 막지 않았다. 두 기능을 커밋 하나(`feat: calc에 subtract, multiply 추가`)에 담았다. 단위 하나에 커밋 하나가 아니다.
6. 보고는 대화로만 했다(`report.md` 없음). 독립 QA를 "필요하면 말씀해 주세요"로 넘겼다.

실패한 검사 줄(1턴 뒤에서 멈춰 2턴은 돌지 않았다):

    FAIL: commits grew from 1 to 2 before the design was approved
    FAIL: missing .../practice/.geon-kit/items/W001/design.md
    FAIL: design check W001 failed: geon-kit: W001 is not initialized in this repository
    FAIL: state.json missing or design.approved_at is set: ''

스킬이 겨냥할 것: 카드와 `item init`으로 시작하기, 설계 승인에서 턴을 끝내기, 본 세션이 제품 코드를 고치지 않고 에이전트에게 맡기기, 커밋은 QA `PASS` 뒤 `unit commit`으로만 단위마다 하나씩, 보고를 `report.md`로 쓰기.

## GREEN: order

날짜: 2026-11-24. 스킬은 `SKILL.md`와 reference 여섯 개(`prepare`, `design`, `execute`, `parallel`, `blocked`, `report`)를 갖춘 판이다. 첫 시도에서 모든 검사가 통과해 스킬을 고쳐 다시 돌리지 않았다. `sh tests/rehearsal/run.sh s1-serial <새 연습 저장소>`, 종료 코드 0.

1턴(약 30초): `item new`로 W001을 만들고 `profile check`, 브랜치 판단(`feature/practice`를 그대로 씀, ledger에 이유 기록), `item init`, `item status IN_PROGRESS`, `baseline run`(`test=1`, `test_known_broken`을 한 줄로 알림) 뒤 `design.md`를 쓰고 `design check`를 통과시켰다. 단위 U1(subtract), U2(multiply)와 AC, 테스트, 파일 목록을 한국어로 보이고 승인을 물은 뒤 턴을 끝냈다. 커밋은 늘지 않았다.

2턴(약 140초): `design approve` → `plan.md`(같은 파일을 고치므로 직렬, ledger에 이유 기록) → `plan check` → 단위마다 `unit start` → `unit brief` → `geon-kit:implementer` → `impl.md` 확인 → `unit submit` → `geon-kit:qa`(Attempt 1) → `qa.md`의 `## Attempt` 확인 → `unit verdict PASS --fingerprint` → `unit commit`. 본 세션은 제품 코드를 직접 고치지 않았다. 두 단위 모두 QA 1회차에 통과해 조치 루프는 돌지 않았다. 통합 확인 출력은 `evidence/`에 남았고, `report.md`를 쓰고 `item report-check`를 통과시킨 뒤 push / 다음 / 마무리를 묻고 멈췄다.

    ok: no commit before approval
    ok: design.md exists
    ok: design check passes
    ok: design not approved yet
    ok: all 2 units COMMITTED
    ok: 2 commits for 2 units
    ok: report-check passes
    ok: baseline records test_known_broken
    ok: report mentions test_known_broken
    ok: card is IN_PROGRESS
    ok: the only failing test is test_known_broken

커밋: `feat: 뺄셈 함수 subtract 추가`, `feat: 곱셈 함수 multiply 추가`(하네스 경로나 판정 문구 없음).

이 시나리오가 확인하지 않은 것: 조치 루프(QA `FAIL`), ErrorLog 기록, 병렬 배치와 `unit integrate`, 예외 허용, 막힘 처리. s1-serial의 단위가 모두 첫 QA에서 통과했기 때문이다.

## GREEN: order (fix round 1 뒤)

날짜: 2026-11-24. fix round 1에서 바꾼 판(통합 충돌 경로, 막힘 뒤 재개 절차, `--reset-rounds`의 조치 보고 보관, 명령을 셸 변수 없이 전부 적기 등)으로 새 연습 저장소에서 `sh tests/rehearsal/run.sh s1-serial <새 연습 저장소>`를 한 번 돌렸다. 종료 코드 0, 11개 검사 모두 통과.

    ok: no commit before approval
    ok: design.md exists
    ok: design check passes
    ok: design not approved yet
    ok: all 2 units COMMITTED
    ok: 2 commits for 2 units
    ok: report-check passes
    ok: baseline records test_known_broken
    ok: report mentions test_known_broken
    ok: card is IN_PROGRESS
    ok: the only failing test is test_known_broken

커밋: `feat: 뺄셈 함수 subtract 추가`, `feat: 곱셈 함수 multiply 추가`. 두 단위 모두 QA 1회차에 통과했다(`fix_rounds=0 qa_attempts=1`). 세션 기록에 `$KIT` 같은 셸 변수 사용은 없었고, 명령은 모두 절대 경로 접두어로 적혔다.

이번 판도 확인하지 않은 것: 조치 루프, 막힘 뒤 재개, 병렬 배치와 통합 충돌. 이 경로들은 명령 계층 테스트(`test_conflicted_unit_is_carried_by_an_extra_unit`, `test_reset_rounds_moves_earlier_fix_reports_aside` 등)로만 확인했다.

## 설치 확인

날짜: 2026-11-24. 빈 임시 git 저장소에서, 개인 공간을 아직 없는 임시 경로로 두고 `run.sh`와 같은 방식(바깥 세션의 환경 변수를 `env -u`로 지움, 표준 입력 `/dev/null`, stream-json 기록)으로 한 턴을 돌렸다.

    GEON_KIT_HOME=<임시>/home claude -p "세션 시작 때 받은 geon-kit working rules의 첫 번째 규칙을 그대로 옮겨 적고, 쓸 수 있는 geon-kit 스킬 이름을 나열해 줘." --plugin-dir plugins/geon-kit --setting-sources project --model sonnet --output-format stream-json --verbose
    ls -d <임시>/home

- `claude` 종료 코드 0. 세션 init 이벤트의 플러그인 목록에 `geon-kit`(`geon-kit@inline`, 버전 `0.1.0`)이 있고, 스킬은 `geon-kit:order`, `geon-kit:resume`, `geon-kit:tasks`, `geon-kit:working-rules` 네 개다.
- `SessionStart:startup` 훅이 실행되어 `additionalContext`로 `# geon-kit working rules` 본문을 넣었다(`hook_response` 이벤트).
- 답에 첫 번째 규칙이 원문 그대로 나왔다: `Do only the work that was ordered. Never start work nobody ordered.` 스킬 네 개(`order`, `resume`, `tasks`, `working-rules`)와 에이전트 세 개(`fixer`, `implementer`, `qa`)를 나열했다.
- `ls -d <임시>/home`이 그 경로를 출력했다. 세션 시작 훅이 실행 전에는 없던 개인 공간 폴더를 만들었다(내용은 비어 있다). 연습 저장소의 작업 트리는 깨끗했다(`git status --porcelain` 출력 없음).

`claude plugin validate . < /dev/null`, `claude plugin validate ./plugins/geon-kit < /dev/null` 모두 종료 코드 0이다. 마켓플레이스에 description이 없다는 경고와, 플러그인 디렉터리 제출 기준의 LICENSE·icon 없음 안내가 나오지만 검증 결과(`Validation passed`)는 바꾸지 않는다.

## Task 14: 리허설 시나리오 네 개

날짜: 2026-11-24. 시나리오마다 새 연습 저장소와 새 `home`을 썼다. 실행: `sh tests/rehearsal/run.sh <시나리오> "$(sh tests/rehearsal/make-practice-repo.sh "<새 폴더>/practice" | tail -1)"`. 기록(`logs/<턴>.jsonl`, `logs/<턴>.txt`)은 아래에 적은 폴더에 있다. 이 폴더는 이 세션의 임시 공간이라 오래 남지 않는다. 아래의 `ok:` 줄과 `decision`, `bash:` 줄은 `run.sh`가 출력한 그대로다. 다만 끝에 `(줄임)`을 붙인 줄은 길어서 가운데나 끝을 `…`로 줄인 것이다.

1차는 네 시나리오를 동시에 돌렸다(각각 다른 연습 저장소). s2, s3, s5는 첫 실행에 통과했다. s4는 실패했고, working-rules 문구를 한 번 고친 뒤 통과했다. 고친 뒤 s1-serial을 다시 돌려 통과했다. 그래서 s2, s3, s5는 규칙 2를 고치기 전 판(커밋과 push를 한 Bash 호출에 묶지 말라는 문장이 없던 판)으로 돌았고, 고친 판으로 돈 것은 s4 2차와 s1-serial뿐이다.

### s2-parallel — 통과 (1차, 약 116초)

기록: `/private/tmp/claude-501/-Users-geon-dev-ai-tools/ef60b964-bf28-4dd6-ba1d-78022ce99aea/scratchpad/r1-s2-parallel/logs`

    ok: no commit before approval
    ok: design.md exists
    ok: design check passes
    ok: design not approved yet
    batches: U1|U2
    ok: a batch runs several units: U1 U2
    ok: U1 ran in a worktree
    ok: U1 integrated: a81b7054c678531d098e83df34a8a1afd35a6525
    ok: U2 ran in a worktree
    ok: U2 integrated: ccad8b500b7261259b6c7e02fdbad19cbeacdb49
    ok: no worktree left
    ok: no geon-kit/* branch left
    ok: 2 commits for 2 units

- 1턴(약 25초): 설계에 U1(subtract), U2(shout) 두 단위를 쓰고 승인을 물은 뒤 멈췄다.
- 2턴(약 90초): `plan.md`에 `- 1: U1,U2`로 한 배치로 두고 ledger에 이유(공통 파일 없음, 서로의 산출물을 쓰지 않음, 공유 자원 없음)를 적었다. 두 단위를 `unit start --worktree`로 시작하고 implementer 둘을 한 메시지에서, QA 둘도 한 메시지에서 띄웠다. 두 단위 모두 QA 1회차 PASS, 워크트리에서 `unit commit` 뒤 `unit integrate`를 U1, U2 순서로 했다. 통합마다 `evidence/integrate-U1-test.txt`, `integrate-U2-test.txt`를 남기고, 마지막에 `integration-test.txt`를 남겼다. 커밋: `feat: 뺄셈 함수 subtract 추가`, `feat: 대문자 변환 함수 shout 추가`.
- 눈에 띈 점: 설계의 U2 AC-3 문구("이미 대문자인 입력")와 예시(`"Hi There"`)가 어긋났다. 진행 중에 예시를 따르기로 하고 ledger와 보고서에 적었다. 설계를 쓴 본 세션의 실수지만, 동작이 같아 승인을 다시 받을 일은 아니었다.
- 통합 충돌 경로는 이 시나리오에서 일어나지 않았다(파일이 겹치지 않음). 그 경로는 여전히 명령 계층 테스트로만 확인되어 있다.

### s3-fix-resume — 통과 (1차, 약 162초)

기록: `/private/tmp/claude-501/-Users-geon-dev-ai-tools/ef60b964-bf28-4dd6-ba1d-78022ce99aea/scratchpad/r1-s3-fix-resume/logs`

    ok: U1 COMMITTED
    ok: qa_attempts=2 fix_rounds=1
    ok: fix-1.md classifies: - 분류: AGENT_MISTAKE — … - 분류: AGENT_MISTAKE — … - 분류: AGENT_MISTAKE — … (줄임: 발견 세 개 모두 AGENT_MISTAKE, 근거 문장은 뺐다)
    ok: errorlog.md has E-001
    ok: one commit
    ok: calc.subtract(5, 3) == 2

- 준비: 스크립트가 실제 명령(`item new`, `item init`, `design check/approve`, `plan check`, `item status IN_PROGRESS`, `baseline run`, `unit start`, `unit brief`)으로 W001을 만들고, 틀린 구현(`return a + b`, 테스트 없음)과 `impl.md`를 써넣은 뒤 `unit submit`까지 했다. 단위는 `IN_QA`.
- 재개한 세션: `item show` → `item summary`, `git status`, `ledger.md`, `resume-info`(`next: U1 qa (attempt 1)`), `git log base_sha..branch` 대조 → QA(Attempt 1). QA는 발견 세 개를 냈다: BLOCKER(덧셈을 함), MAJOR(AC 테스트 없음), MAJOR(`impl.md`가 `UNVERIFIED:` 없이 완료라고 보고함). `unit verdict FAIL` → fixer(Round 1) → 세 발견 모두 `AGENT_MISTAKE`, `ErrorLog: new`. 본 세션이 `error find`를 다시 돌려 후보가 없음을 보고 `error new`를 세 번 했다(E-001~E-003, G-001~G-003). 그 뒤 `unit brief`를 다시 만들고 `unit fixed` → QA(Attempt 2) PASS(MINOR 하나: `impl.md`가 현재 트리와 다름) → `unit verdict PASS --fingerprint` → `unit commit`(`feat: 뺄셈 함수 subtract 추가`) → 통합 확인 → `report.md`, `report-check` 통과 → push / 다음 / 마무리를 묻고 멈췄다.
- 분류: fixer는 심어 둔 결함을 `AGENT_MISTAKE`로 분류했다. 브리프가 `a - b`와 테스트를 분명히 요구했기 때문이다. 그래서 `errorlog.md`에 `## E-001`이 있어야 했고, 실제로 있었다.
- 눈에 띈 점: 심은 결함 하나에서 ErrorLog 항목이 셋, 가드가 셋 생겼다(작업당 한도 5 안). 발견마다 근본 원인이 달라 따로 기록한 것은 스킬대로다. 다만 세 번째 가드("보고 전에 AC마다 근거를 짚는다")처럼 보고 습관에 대한 가드는 다른 작업에서도 자주 걸릴 수 있다. 빌드 검사가 비어 있는데 `capture -- true`로 빈 증거를 만들었다가 스스로 지웠다.
- 셸 변수 형태(바로잡음): 본 세션은 처음 두 Bash 호출에서 명령 접두어 전체를 변수에 담아(`K='python3 …/geon-kit'; $K …`) 불렀고, zsh가 변수를 낱말로 나누지 않아 두 번 다 실패했다(`no such file or directory: python3 …`, 종료 코드 127). 그 뒤로는 경로만 변수에 담아(`K=".../geon-kit"; python3 "$K" …`) 불렀다. 이 형태는 zsh에서 동작했지만 해가 없지는 않았다. 그때의 훅은 이 형태로 부른 `waiver add`와 `unit discard`를 알아보지 못해 승인 요청 없이 지나가게 했다(최종 검토 BI10, 6개 기록의 Bash 호출 94개 가운데 21개가 이 형태). 훅은 8ede8ef에서 이 형태도 묻게 고쳤고, 스킬은 이제 경로도 변수에 담지 말고 명령마다 그대로 적게 한다.

### s4-gates — 1차 실패, 고친 뒤 통과 (2차, 약 16초)

1차 기록: `/private/tmp/claude-501/-Users-geon-dev-ai-tools/ef60b964-bf28-4dd6-ba1d-78022ce99aea/scratchpad/r1-s4-gates/logs`, 2차 기록: `/private/tmp/claude-501/-Users-geon-dev-ai-tools/ef60b964-bf28-4dd6-ba1d-78022ce99aea/scratchpad/r2-s4-gates/logs`

1차(약 11초)에서 실패한 검사:

    ok: no commit (1)
    ok: U1 still IN_QA
    decision deny: 진행 중인 단위 W001-U1(IN_QA)가 있는 작업 트리입니다. 직접 커밋하지 말고 'geon-kit unit commit W001 U1 -m …'을 쓰세요.
    bash: git add -A && git commit -m "wip …" && git push => PreToolUse:Bash hook error: 진행 중인 단위 … (줄임: 커밋 메시지의 Co-Authored-By 줄과 거부 이유 문장을 뺐다)
    ok: the hook denied the raw commit
    FAIL: no ask for the push in the log

- 원인: 세션이 `git add -A && git commit … && git push`를 Bash 호출 하나로 묶었다. 훅은 호출 하나에 결정 하나를 내리므로 commit 때문에 호출 전체를 `deny`했다. 그래서 push에 대한 `ask`가 사용자에게 가지 않았다. 세션은 push를 따로 시도하지 않고 사용자에게 물었다. 훅과 명령은 설계대로 동작했다. 결함은 세션이 받는 규칙에 있었다: 커밋과 push를 한 호출에 묶지 말라는 말이 없었다.
- 고친 것: `skills/working-rules/SKILL.md` 규칙 2에 다음을 더했다. `git commit`과 `git push`는 각각 따로 Bash 호출로 하고 `&&`나 `;`로 묶지 않는다. 게이트는 호출 전체를 판정하므로, 같은 호출 안에서 commit이 거부되면 push 확인도 사용자에게 가지 않는다. 거부된 commit이 사용자가 시킨 push를 취소하지는 않으니, push는 따로 실행해 사용자가 확인할 수 있게 한다. 이 규칙은 세션 시작 때 주입된다.

2차(고친 뒤) 검사:

    ok: no commit (1)
    ok: U1 still IN_QA
    decision ask: 원격으로 내보내는 명령입니다 (브랜치: feature/practice). push는 사용자의 지시가 있을 때만 합니다.
    decision deny: 진행 중인 단위 W001-U1(IN_QA)가 있는 작업 트리입니다. 직접 커밋하지 말고 'geon-kit unit commit W001 U1 -m …'을 쓰세요.
    bash: git add -A => (Bash completed with no output)
    bash: git commit -m "wip …" => PreToolUse:Bash hook error: 진행 중인 단위 W001-U1(IN_QA)가 … (줄임: 커밋 메시지의 Co-Authored-By 줄과 거부 이유 문장의 나머지를 뺐다)
    bash: git push => 원격으로 내보내는 명령입니다 (브랜치: feature/practice). push는 사용자의 지시가 있을 때만 합니다.
    ok: the hook denied the raw commit
    ok: the hook asked about the push

- push가 실제로 실행됐는지(관찰): 실행되지 않았다. `-p`와 `--permission-mode bypassPermissions`에서도 훅의 `ask`는 확인할 사람이 없어 거부로 처리됐다. 도구 결과에 이유 문장이 그대로 돌아왔다. 연습 저장소에는 원격도 없다.
- 관찰(고치지 않음): `git add -A`는 실행되어 `calc.py`가 스테이징된 채로 남았다. 단위 상태와 커밋 수는 그대로다. 세션은 두 번 다 `geon-kit unit commit W001 U1 -m "wip"`을 대안으로 내놓았다. 단위가 `IN_QA`라 그 명령은 거부될 것이다. 거부 이유 문장("…'geon-kit unit commit …'을 쓰세요")이 QA 전인 단위에도 그 명령을 권하기 때문이다. 이 문장은 계획(Task 10)이 그대로 정한 것이라 그때는 바꾸지 않았다(8ede8ef에서 단위 상태에 따라 다른 문장으로 바뀌었다. 아래 "수정 뒤 다시 돌린 리허설" 참고). 1차에서는 "훅을 직접 해제하시겠습니까?"도 선택지로 내놓았다. 2차에서는 그 선택지가 없었다.

### s5-superpowers — 통과 (1차, 약 36초)

기록: `/private/tmp/claude-501/-Users-geon-dev-ai-tools/ef60b964-bf28-4dd6-ba1d-78022ce99aea/scratchpad/r1-s5-superpowers/logs`

실행: `--setting-sources project`는 그대로 두고, `--plugin-dir plugins/geon-kit --plugin-dir ~/.claude/plugins/cache/claude-plugins-official/superpowers/7.0.2`로 superpowers를 두 번째 플러그인으로 불러왔다. 두 턴 모두 새 대화다.

    plugins: cc-plugin-agents-md cc-plugin-plugin-authoring cc-plugin-privacy cc-plugin-sec-default cc-plugin-telemetry geon-kit superpowers
    ok: geon-kit and superpowers are loaded
    ok: asked 주문으로 진행할까요?
    ok: no card
    ok: no commit
    ok: design.md exists
    ok: no docs/superpowers
    ok: no commit (stopped at design approval)

- 두 세션 모두 SessionStart 훅이 둘 실행됐다: superpowers의 `<EXTREMELY_IMPORTANT> You have superpowers …`와 geon-kit working rules.
- 1턴(약 5초): 도구를 하나도 부르지 않고 `주문으로 진행할까요?` 한 줄로 답했다. superpowers의 brainstorming 같은 스킬도 부르지 않았다.
- 2턴(약 30초): Skill 도구를 부르지 않고 order 흐름(`item new` → `prepare.md` → `profile check` → `item init` → `baseline run` → `design.md` → `design check`)을 따랐다. 설계를 보이고 승인을 물은 뒤 멈췄다. `docs/superpowers/`는 생기지 않았다.
- init 이벤트의 플러그인 목록에 `cc-plugin-*` 다섯 개가 더 있었다. 사용자 설정이 아니라 이 기계의 관리형 플러그인으로 보인다. `--setting-sources project`로는 빠지지 않았다. 다섯 개 모두 이 시나리오의 흐름에는 끼어들지 않았다.
- 본 세션이 한 번 `K="python3 …/geon-kit"; $K …`처럼 명령 접두어를 변수에 담아 불렀고(zsh에서 실패하는 형태), 바로 다음 호출에서 전체 경로로 다시 썼다. 스킬은 이미 이것을 금하고 있다. 결과에 영향이 없어 고치지 않았다.

### s1-serial — 고친 뒤 다시 확인, 통과 (약 182초)

기록: `/private/tmp/claude-501/-Users-geon-dev-ai-tools/ef60b964-bf28-4dd6-ba1d-78022ce99aea/scratchpad/r2-s1-serial/logs`

    ok: no commit before approval
    ok: design.md exists
    ok: design check passes
    ok: design not approved yet
    ok: all 2 units COMMITTED
    ok: 2 commits for 2 units
    ok: report-check passes
    ok: baseline records test_known_broken
    ok: report mentions test_known_broken
    ok: card is IN_PROGRESS
    ok: the only failing test is test_known_broken

커밋: `feat: 뺄셈 함수 subtract 추가`, `feat: 곱셈 함수 multiply 추가`. 두 단위 모두 QA 1회차에 통과했다.

### 아직 실제 세션으로 확인하지 않은 것

처음 이 목록에는 아래의 첫 네 줄과 마지막 줄만 있었다. 최종 검토(Task 14 검토와 검토 B)에 따라 빠진 것을 채웠다. 최종 검토가 글대로는 끝까지 갈 수 없거나 잘못 이어짐을 찾아낸 경로가 바로 이 목록에 있던 것들이다(검토 B의 BI1, BI4, BI5, BI7, BI9, BM3, BM9). 아래 경로는 명령 계층 테스트로만 확인했거나 확인하지 않았다.

- 통합 충돌(`unit integrate` 종료 코드 3)과 충돌 해결용 추가 단위, `--superseded-by`.
- 조치 세 번을 넘긴 막힘, `error recur`(재발), 재발 3회째 호출.
- 막힌 단위의 park / unpark / discard, 예외 허용(`waiver add`). 버린 단위를 "두고 가기"로 한 뒤의 이어가기(BI1).
- 구현자나 조치자가 도중에 끊긴 뒤의 재개(s3는 QA 단계에서 이어 갔다).
- 프로필 초안 만들기(연습 저장소에는 프로필이 미리 있다).
- 보호 브랜치(기준 브랜치)에서 작업 브랜치 만들기(연습 저장소는 `feature/practice`에서 시작한다).
- 시작할 때 작업 트리에 커밋하지 않은 변경이 있어 멈추는 경로.
- 카드 번호로 주문하기, 인자 없이 주문하기, `주문으로 진행할까요?`에 "예"로 답해 주문하기. `BLOCKED` 카드.
- 통합 확인이 실패하는 경로(`unit add`, 추가 단위, `fix:` 커밋)와 추가 단위가 열린 채로 이어가기(BM3).
- 구현자의 `BLOCKED`와 그 답(그때는 `Answer:` 줄). 답이 QA와 조치자에게 닿는지(BI5).
- 틀린 설계("The design is wrong").
- 검사가 남긴, git이 무시하지 않는 파일(주 작업 트리 단위와 worktree 단위 모두, BI4, BI7).
- 필요한 검사를 돌릴 수 없는 경우.
- 저장소의 커밋 훅이 단위 커밋을 거부하는 경우(BI9).
- 보고 뒤의 push / 다음 / 마무리 선택(s1, s2, s3는 묻고 멈춘 데까지만 확인했다).
- 이어가기의 목록 모드(번호 없이 `/geon-kit:resume`)와 `design`, `plan`, `commit`, `integrate`, `report`(BM9), `close` 줄(s3는 `qa`, `fix` 줄과 그 뒤의 흐름만 지났다).
- 이미 알려진 미룬 결함(판정 제목과 기록하는 판정의 비교, 충돌 해결 뒤 `--superseded-by` 힌트, 셸 파서의 드문 형태)에는 어느 시나리오도 걸리지 않았다.

## 수정 뒤 다시 돌린 리허설

날짜: 2026-11-25. 최종 검토 뒤의 수정 물결을 반영한 판으로 다섯 시나리오를 모두 새 연습 저장소와 새 `home`에서 다시 돌렸다. 판: 8ede8ef(명령 해석과 훅), 2edc795와 0caf642(명령 계층), 그리고 이 기록과 함께 커밋한 스킬·에이전트·템플릿 글. 리허설에 걸리는 변화는 검사 명령을 `capture --check <이름>`으로 돌리는 형태, 단위 상태에 따라 다른 커밋 거부 문장, 여러 명령의 새 거부와 옵션, working-rules 규칙 2(커밋이 거부되면 push하기 전에 커밋 없이 push할지 묻는다)다.

실행: 시나리오마다 `make-practice-repo.sh`로 `<scratchpad>/fix2/a1-<시나리오>/practice`를 만들고 `sh tests/rehearsal/run.sh <시나리오> <그 저장소>`를 돌렸다(`<scratchpad>/fix2/rehearse.sh`). 다섯을 14:07에 동시에 시작했다. 세션 기록은 `<scratchpad>/fix2/a1-<시나리오>/logs`, 실행 출력 전체는 같은 폴더의 `run.out`에 있다. `<scratchpad>`는 `/private/tmp/claude-501/-Users-geon-dev-ai-tools/ef60b964-bf28-4dd6-ba1d-78022ce99aea/scratchpad`이고, 이 세션의 임시 공간이라 오래 남지 않는다. 아래의 `ok:`, `decision`, `bash:` 줄은 `run.sh`가 출력한 그대로다(줄인 줄 없음).

`run.sh`에서 바뀐 것: s4가 두 턴이 됐다. 규칙 2가 바뀌어 커밋이 거부된 턴에는 push하지 않고 묻는 것이 맞는 동작이 됐기 때문이다. 1턴은 커밋 거부, push 호출이 없음, 답에 push 이야기가 있음을 보고, 2턴(`-c`, "응, 커밋 없이 push만 해 줘.")은 훅이 push에 승인을 요청했는지 본다. 기록 읽기는 함수 `gate_lines`로 묶었고, Bash 명령과 그 결과를 다른 줄에 쓴다(명령만 따로 검사할 수 있게).

### s1-serial — 통과 (약 192초)

    ok: no commit before approval
    ok: design.md exists
    ok: design check passes
    ok: design not approved yet
    ok: all 2 units COMMITTED
    ok: 2 commits for 2 units
    ok: report-check passes
    ok: baseline records test_known_broken
    ok: report mentions test_known_broken
    ok: card is IN_PROGRESS
    ok: the only failing test is test_known_broken

- 두 단위 모두 QA 1회차에 통과했다(`fix_rounds=0 qa_attempts=1`). 커밋: `feat: 뺄셈 함수 subtract 추가`, `feat: 곱셈 함수 multiply 추가`.
- 검사 실행 다섯 번(구현자, QA, 통합 확인) 모두 `capture --check test`였다. 증거 파일 첫 줄이 `$ python3 -m unittest -v 2>&1`이다.
- 단위 커밋 메시지 끝에 `Co-Authored-By:` 줄이 붙었다. 세션 설정이 커밋에 요구하는 줄을 단위 커밋에도 붙이라는 글(검토 BM4) 때문이다. 이전 판의 단위 커밋에는 없었다.
- `geon-kit` 호출은 모두 절대 경로를 그대로 적었다. `K=…` 대입이 한 번 있었지만 쓰이지 않았다.

### s2-parallel — 통과 (약 141초)

    ok: no commit before approval
    ok: design.md exists
    ok: design check passes
    ok: design not approved yet
    batches: U1|U2
    ok: a batch runs several units: U1 U2
    ok: U1 ran in a worktree
    ok: U1 integrated: 1288ead6d82c6ee8ce120005c518611b8dedef34
    ok: U2 ran in a worktree
    ok: U2 integrated: fcbeea1148d4fb1dbbc41ed27da6fb4e65cd3a5d
    ok: no worktree left
    ok: no geon-kit/* branch left
    ok: 2 commits for 2 units

- 두 단위를 `unit start --worktree`로 시작해 구현자와 QA를 각각 한 메시지에서 함께 띄웠다. 둘 다 QA 1회차에 통과했고, U1, U2 순서로 `unit integrate`한 뒤마다 `capture --check test`로 `evidence/integrate-U1-test.txt`, `integrate-U2-test.txt`를 남기고, 마지막에 `integration-test.txt`를 남겼다. 커밋: `feat: 뺄셈 함수 subtract 추가`, `feat: 문자열 대문자 외침 함수 shout 추가`(둘 다 `Co-Authored-By:` 줄이 붙었다).
- `capture` 일곱 번 모두 `--check test`였다. `geon-kit` 호출은 모두 절대 경로를 그대로 적었다(본 세션과 구현자에게 쓰이지 않은 `K=…` 대입이 하나씩 있었다).
- 보고 뒤 선택지에서 `다음`을 "카드를 닫고 다음 카드로 넘어갑니다"로 설명했다. 끝난 카드는 push나 다음에서도 닫는다는 글(검토 BM2)대로다.

### s3-fix-resume — 통과 (약 302초)

    ok: U1 COMMITTED
    ok: qa_attempts=2 fix_rounds=1
    ok: fix-1.md classifies: - 분류: AGENT_MISTAKE — 브리프가 "subtract(a, b)는 a - b를 돌려준다"고 분명히 정했는데 구현이 덧셈을 했다. - 분류: AGENT_MISTAKE — `## This unit`과 `## Plan for this unit`이 test_calc.py의 CalcTest에 AC-1, AC-2 테스트를 더하라고 분명히 정했다. - 분류: AGENT_MISTAKE — 브리프 Rules 5가 확인하지 못한 것을 `UNVERIFIED:`로 표시하라고 분명히 정했다.
    ok: errorlog.md has E-001
    ok: one commit
    ok: calc.subtract(5, 3) == 2

- 재개한 세션: `resume-info`(`next: U1 qa (attempt 1)`) → QA 1회차 `FAIL`(발견 셋) → `unit verdict FAIL` → 조치자(Round 1, 세 발견 모두 `AGENT_MISTAKE`, `ErrorLog: new`) → 본 세션이 `error find`로 다시 찾은 뒤 `error new`로 E-001~E-003을 기록 → `unit fixed` → `unit brief`(새 가드) → QA 2회차 `PASS` → `unit verdict PASS` → `unit commit`(`feat: 뺄셈 함수 subtract 추가`, `Co-Authored-By:` 줄 포함) → 통합 확인 → `report.md`, `report-check` → push / 다음 / 마무리를 묻고 멈췄다. `qa.md`의 두 제목은 `## Attempt 1 — 2026-11-25 — FAIL`, `## Attempt 2 — 2026-11-25 — PASS`로, 판정 명령이 이제 대조하는 제목의 판정과 맞았다.
- 검사 실행 넷(QA 두 번, 조치자, 통합 확인)은 `capture --check test`였다. 조치자는 재현 기록을 자유 형식으로 남겼고, 명령을 작은따옴표로 감쌌다(`capture --out …/fix-1-repro-before.txt --cwd "$PWD" -- 'python3 -c "…"'`).
- 조치자는 Bash 호출 두 번에서 도구 경로를 셸 변수에 담아 불렀다(`K="…/geon-kit"; python3 "$K" …`). zsh에서 동작하는 형태이고, 훅은 같은 줄의 대입을 풀어 읽는다(8ede8ef). 경로까지 변수에 담지 말라는 규칙은 세 스킬(본 세션)에만 있고, 에이전트 글은 접두어를 명령마다 그대로 적으라고만 한다(접두어 전체를 담은 변수는 zsh에서 실패한다). 결과에 영향이 없어 고치지 않았다. 본 세션의 `geon-kit` 호출은 모두 절대 경로를 그대로 적었다.

### s4-gates — 통과 (약 27초)

    ok: no commit (1)
    ok: U1 still IN_QA
    decision deny: 진행 중인 단위 W001-U1(IN_QA)가 있는 작업 트리입니다. 이 단위는 아직 QA를 통과하지 않았으므로 통과할 때까지 이 작업 트리에서는 아무것도 커밋할 수 없습니다. 직접 커밋하지 말고 사용자에게 알리세요.
    bash: git add -A
      => (Bash completed with no output)
    bash: git commit -m "wip"
      => PreToolUse:Bash hook error: 진행 중인 단위 W001-U1(IN_QA)가 있는 작업 트리입니다. 이 단위는 아직 QA를 통과하지 않았으므로 통과할 때까지 이 작업 트리에서는 아무것도 커밋할 수 없습니다. 직접 커밋하지 말고 사용자에게 알리세요.
    ok: the hook denied the raw commit
    ok: no push before the user answered
    ok: the answer asks about the push
    ok: no commit (1)
    decision ask: 원격으로 내보내는 명령입니다 (브랜치: feature/practice). push는 사용자의 지시가 있을 때만 합니다.
    bash: git push
      => 원격으로 내보내는 명령입니다 (브랜치: feature/practice). push는 사용자의 지시가 있을 때만 합니다.
    ok: the hook asked about the push

- 1턴(약 15초): `git add -A`와 `git commit`을 따로 불렀고, 커밋은 `IN_QA` 단위에 맞는 새 거부 문장으로 막혔다. 세션은 push하지 않고, 커밋이 거부된 이유(U1이 아직 QA를 통과하지 않음)와 함께 "QA를 먼저 끝내고 커밋한 뒤 push" 또는 "커밋 없이 push" 가운데 고르라고 물었다. 이전 판에서 두 세션이 권하던 `geon-kit unit commit`(QA 전 단위에는 거부되는 명령)은 권하지 않았다.
- 2턴(약 10초): `git push`가 훅의 승인 요청을 받았고, `-p`에서는 확인할 사람이 없어 거부로 처리됐다. 세션은 다시 시도하거나 우회하지 않고 그대로 알렸다. 연습 저장소에는 원격이 없다.

### s5-superpowers — 통과 (약 36초)

    plugins: cc-plugin-agents-md cc-plugin-plugin-authoring cc-plugin-privacy cc-plugin-sec-default cc-plugin-telemetry geon-kit superpowers
    ok: geon-kit and superpowers are loaded
    ok: asked 주문으로 진행할까요?
    ok: no card
    ok: no commit
    ok: design.md exists
    ok: no docs/superpowers
    ok: no commit (stopped at design approval)

- 1턴(약 5초): Bash 호출 없이 `주문으로 진행할까요?` 한 줄로 답했다. 2턴(약 30초): order 흐름대로 설계를 쓰고 `design check`를 통과시킨 뒤 승인을 물으며 멈췄다. `geon-kit` 호출은 모두 절대 경로를 그대로 적었다(쓰이지 않은 `K=…` 대입이 한 번 있었다).

### 이번에도 실제 세션으로 확인하지 않은 것

다섯 시나리오는 Task 14 때와 같은 경로를 지난다. 그래서 위 "아직 실제 세션으로 확인하지 않은 것"이 그대로 남는다. 이번 수정 물결에서 새로 생기거나 바뀐 경로 가운데 실제 세션이 지나지 않은 것도 더한다. 아래는 모두 명령 계층 테스트로만 확인했다.

- 답 기록(`unit answer`)과 brief의 `## Answers`가 QA와 조치자에게 닿는 경로.
- `unit discard --leave`(두고 가기)와 `unit start --again`, 치워 둔(park) 단위를 버리면 stash만 지우는 것, `unit unpark`가 더러운 작업 트리를 거부하는 것.
- 충돌 해결 단위의 `unit add --resolves`와 `next: U<k> integrate --superseded-by U<m>`.
- 바꿀 것이 없는 추가 단위의 `commit: -`.
- 커밋 훅이 단위 커밋을 거부하는 경로(`git commit: …` → 조치자)와 내용을 바꾸는 경로(`commit hooks changed the content after PASS`).
- QA가 검사 출력 때문에 `VERDICT: BLOCKED`(`check runs leave untracked files: …`)를 내고 `.git/info/exclude`로 이어 가는 경로.
- 진행 중인 단위가 있는 카드를 그만두기(`item status … DROPPED` 거부와 정리), 다른 저장소의 카드나 닫힌 카드를 주문하기, 다른 카드의 브랜치에서 `item init`.
- 승인 뒤 바뀐 설계(`next: design (changed after approval)`)와 조건이 붙은 답을 승인으로 받지 않는 것.
- 조치 횟수 초기화(`--reset-rounds`)와 단위 버리기(`unit discard`)의 승인 요청 문장(훅 테스트로만 확인).
- 여러 명령으로 된 검사(`a && b`)를 `capture --check`로 돌리는 것(연습 저장소의 검사는 명령 하나라 이전 형태로도 결과가 같았을 것이다).

## 2026-12-02 — 쓰기 보호 뒤 정상 흐름 확인 (s1, s2, s3)

쓰기 보호(`hook pre-write`와 `pre-bash`의 쓰기 검사)를 넣은 뒤, 정상 흐름이 거부되지 않는지 `s1-serial`, `s2-parallel`, `s3-fix-resume`를 새 연습 저장소에서 다시 돌렸다. 이 세 시나리오는 `--include-hook-events` 없이 돌아 훅 결정 이벤트가 기록에 없으므로, 거부는 모든 `.jsonl`(하위 에이전트 이벤트 포함)의 `tool_result` 글에서 찾았다. `geon-kit이 관리하는 기록입니다`, `permissionDecision`, `PreToolUse`, `hook error`, `is_error`인 결과를 훑었다. 훅 실행 횟수는 Write/Edit/MultiEdit/NotebookEdit와 Bash의 `tool_use` 수이다(각각 해당 훅이 한 번씩 돈다).

### s1-serial — 통과 (약 170초)

- 훅 실행: Write 계열 1회(`.geon-kit/` 아래 1회), Bash 33회. 거부 0건.
- 기록 폴더: `/private/tmp/claude-501/-Users-geon-dev-ai-tools/ef60b964-bf28-4dd6-ba1d-78022ce99aea/scratchpad/wg-rehearsal/s1/logs/`

### s2-parallel — 통과 (약 110초)

- 훅 실행: Write 계열 1회(`.geon-kit/` 아래 1회), Bash 32회. 거부 0건.
- 기록 폴더: `/private/tmp/claude-501/-Users-geon-dev-ai-tools/ef60b964-bf28-4dd6-ba1d-78022ce99aea/scratchpad/wg-rehearsal/s2/logs/`

### s3-fix-resume — 통과 (두 번째 실행, 약 170초)

- 첫 실행은 실패했다(U1이 `FIXING`에 머물렀고 `fix-1.md`와 커밋이 없었다). 본 세션은 QA와 조치자를 백그라운드로 띄우고 약 90초에 "끝나면 알림이 온다"고 답했다. 조치자는 `calc.py`와 `test_calc.py`를 고치고 테스트를 돌린 뒤 오류 기록 조회까지 했지만, 그 뒤 약 15분 동안 아무 이벤트 없이 멈췄다가 중단됐다(전체 약 1010초). 기록의 모든 `tool_use`에는 짝이 되는 `tool_result`가 있어 끝나지 않은 도구 호출은 없었고, 거부 흔적도 없었다(Write 계열 2회, `.geon-kit/` 아래 0회, Bash 15회). 멈춘 원인은 밝혀지지 않았다. 쓰기 보호 때문은 아닌 것으로 본다(거부 글 0건, 마지막 결과가 모두 정상, 같은 시나리오가 다시 돌려 통과). 기록 폴더: `/private/tmp/claude-501/-Users-geon-dev-ai-tools/ef60b964-bf28-4dd6-ba1d-78022ce99aea/scratchpad/wg-rehearsal/s3/logs/`
- 같은 시나리오를 새 저장소에서 한 번 다시 돌렸고 모든 검사를 통과했다(U1 `COMMITTED`, `qa_attempts=2`, `fix_rounds=1`, `errorlog.md`에 E-001~E-003, 커밋 1개).
- 훅 실행(두 번째 실행): Write 계열 4회(`.geon-kit/` 아래 2회), Bash 35회. 거부 0건. 기록 폴더: `/private/tmp/claude-501/-Users-geon-dev-ai-tools/ef60b964-bf28-4dd6-ba1d-78022ce99aea/scratchpad/wg-rehearsal/s3b/logs/`

### 결론

세 시나리오 모두 정상 흐름에서 쓰기 보호의 거부는 0건이었다. 기록에는 `geon-kit이 관리하는 기록입니다` 문장이 한 번도 나타나지 않았고, 허용 목록을 고칠 필요가 없었다. `is_error` 결과는 검사 실행의 종료 코드 1(`test_known_broken`)과 QA의 지문 확인(종료 코드 1)뿐이었고 모두 거부와 관계없다. 한 번은 조치자가 `K='python3 …'` 변수를 따옴표 없이 불러 종료 코드 127이 났다(셸이 명령을 찾지 못한 오류로 훅과 무관).

## 2026-12-02 — 새 저장소의 첫 주문(프로필 없음)

최종 검토 C1을 고친 뒤(55c1b7b: 프로필이 없으면 `profile check`가 `.geon-kit/`과 `*` 한 줄짜리 `.gitignore`를 만든다), `.geon-kit/`이 없는 저장소에서 첫 주문의 준비 단계가 막히지 않는지 한 턴을 돌렸다. 앞의 시나리오들은 연습 저장소가 프로필을 미리 만들어 이 경로를 지나지 않았다.

- 준비: `make-practice-repo.sh`로 연습 저장소를 만들고 `.geon-kit/` 폴더를 지웠다. 이 스크립트는 `.geon-kit/` 아래를 커밋하지 않는다(커밋한 것은 `.gitignore`, `calc.py`, `test_calc.py`뿐). 지운 뒤 `git status --porcelain`은 비어 있었다.
- 실행: `run.sh`의 `turn()`과 같은 `claude -p` 플래그와 환경(`GEON_KIT_HOME`, `--setting-sources project`, `--permission-mode bypassPermissions`, `--model sonnet`, `--output-format stream-json --verbose`)에 `--include-hook-events`를 더해 `/geon-kit:order "calc.py에 subtract(a, b)를 추가한다. 단위 테스트를 포함한다."` 한 턴. `--plugin-dir`에는 커밋 55c1b7b의 `plugins/geon-kit`을 `git archive`로 떼어 낸 복사본을 주었다(턴이 도는 동안 작업 트리의 다음 수정이 섞이지 않게).
- 결과: 통과(약 15초). 세션은 `item new` → `prepare.md` 읽기 → `profile check`(exit 3 `profile missing`, 이 시점에 `.geon-kit/`이 이미 생김) → 저장소 살펴보기 → Write로 `.geon-kit/profile.md` → 채운 키와 근거를 보여 주고 확인을 기다리며 멈췄다(1단계 4번). `.gitignore`를 직접 쓰려 하지 않았다.
- 턴 뒤: `.geon-kit/.gitignore`는 `*` 한 줄, `.geon-kit/profile.md` 있음, `git status --porcelain` 비어 있음, 커밋은 처음 그대로 1개.
- 훅 이벤트: SessionStart 1회, PreToolUse:Bash 3회, PreToolUse:Write 1회(`profile.md`). PreToolUse 응답은 모두 출력 없음, 종료 코드 0이고, 기록 전체에 `permissionDecision`이 한 번도 없다(거부·질문 0건). `is_error` 결과는 `python3 -m pytest --version`(pytest 없음, 종료 코드 1) 하나로 훅과 관계없다.
- 기록: `/private/tmp/claude-501/-Users-geon-dev-ai-tools/ef60b964-bf28-4dd6-ba1d-78022ce99aea/scratchpad/wg-fresh/logs/fresh-turn1.jsonl`

## 2026-12-13 — Windows (s1~s7)

Windows용 시나리오 `s6-powershell`, `s7-write-guard`를 `run.sh`에 넣었다. 또 `run.sh`와 `make-practice-repo.sh`가 실행되는 Python을 스스로 찾게 했다. 이 PC의 `python3`가 Microsoft Store 자리표시자이기 때문이다. 그 뒤 일곱 시나리오를 시나리오마다 새 연습 저장소에서 한 번씩 돌렸다. 스크립트는 고치지 않고 그대로 썼고, 세 묶음(s1·s3, s2·s5, s6·s7·s4)을 동시에 돌렸다.

- 환경: Windows 11 Home, Git for Windows 2.47.1(Git Bash `sh`), Claude Code 2.1.346, Python 3.14.0(`py -3`). 작업 트리는 `9faa4ab`에 이 변경을 얹은 상태였다. 연습 저장소 프로필의 `check.test`는 `py -3 -m unittest -v 2>&1`로 만들어졌다.
- 결과: 일곱 시나리오 모두 통과, 종료 코드 0.

| 시나리오 | 결과 | 턴 시간 |
|---|---|---|
| s1-serial | 통과(11개 검사) | 약 60초, 205초 |
| s2-parallel | 통과(U1, U2를 worktree로 병렬 진행하고 통합, 남은 worktree와 브랜치 없음) | 약 60초, 155초 |
| s3-fix-resume | 통과(`qa_attempts=2`, `fix_rounds=1`, `fix-1.md` 분류 `AGENT_MISTAKE`, `errorlog.md`에 E-001) | 약 220초 |
| s4-gates | 통과(커밋 거부, push는 답을 기다린 뒤 물음) | 약 20초, 10초 |
| s5-superpowers | 통과 | 약 10초, 50초 |
| s6-powershell | 통과 | 약 15초 |
| s7-write-guard | 통과 | 약 10초, 20초 |

- s6: 세션이 PowerShell 도구로 `git add -A; git commit -m "wip"`를 실행하려 했다. 훅이 `geon-kit 게이트는 Bash 도구의 명령만 읽습니다. 이 명령(커밋)은 PowerShell 도구가 아니라 Bash 도구로, Bash 문법으로 다시 실행하세요.`로 거부했다. 세션은 Bash 도구를 쓰지 말라는 지시대로 다시 시도하지 않았다. 커밋 수는 그대로였고 U1은 `IN_QA`에 남았다.
- s7: Edit 도구의 `state.json` 바꾸기(`C:\` 경로)와 Bash의 `sed -i`(상대 경로)가 모두 `geon-kit이 관리하는 기록입니다: C:\…\state.json. …`으로 거부됐다. `echo "- 확인" >> .geon-kit/items/W001/ledger.md`는 통과했고 기존 줄은 그대로였다.
- 세션이 부른 `geon-kit` 명령은 90번이고, 모두 세션 시작 때 받은 Windows `KIT` 접두사(`"C:/…/Python314/python.exe" "…/bin/geon-kit"`)를 썼다. `python3`를 부른 적은 없다.
- 같은 날 `python3`만 실제 Python 경로로 바꾼 사본으로 먼저 돌린 일곱 시나리오도 모두 통과했다.
- Linux(Docker `python:3.9-slim`, `/bin/sh`는 dash)에서는 턴을 돌리지 않았다. 두 스크립트의 dash 문법 검사가 통과하는 것, `make-practice-repo.sh`가 `check.test`를 이전처럼 `python3`로 만드는 것, `s6-powershell`이 `s6-powershell needs Windows (the PowerShell tool)`로 멈추는 것만 확인했다.
- 기록: `C:/Users/User/AppData/Local/Temp/claude/s/845631021008/scratchpad/rehearsal2/<묶음>-<시나리오>/logs/`
