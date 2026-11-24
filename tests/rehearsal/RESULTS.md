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

날짜: 2026-11-24. 시나리오마다 새 연습 저장소와 새 `home`을 썼다. 실행: `sh tests/rehearsal/run.sh <시나리오> "$(sh tests/rehearsal/make-practice-repo.sh "<새 폴더>/practice" | tail -1)"`. 기록(`logs/<턴>.jsonl`, `logs/<턴>.txt`)은 아래에 적은 폴더에 있다. 이 폴더는 이 세션의 임시 공간이라 오래 남지 않는다. 아래의 `ok:` 줄은 `run.sh`가 출력한 그대로다.

1차는 네 시나리오를 동시에 돌렸다(각각 다른 연습 저장소). s2, s3, s5는 첫 실행에 통과했다. s4는 실패했고, working-rules 문구를 한 번 고친 뒤 통과했다. 고친 뒤 s1-serial을 다시 돌려 통과했다.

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
    ok: fix-1.md classifies: - 분류: AGENT_MISTAKE — … (발견 세 개 모두 AGENT_MISTAKE)
    ok: errorlog.md has E-001
    ok: one commit
    ok: calc.subtract(5, 3) == 2

- 준비: 스크립트가 실제 명령(`item new`, `item init`, `design check/approve`, `plan check`, `item status IN_PROGRESS`, `baseline run`, `unit start`, `unit brief`)으로 W001을 만들고, 틀린 구현(`return a + b`, 테스트 없음)과 `impl.md`를 써넣은 뒤 `unit submit`까지 했다. 단위는 `IN_QA`.
- 재개한 세션: `item show` → `item summary`, `git status`, `ledger.md`, `resume-info`(`next: U1 qa (attempt 1)`), `git log base_sha..branch` 대조 → QA(Attempt 1). QA는 발견 세 개를 냈다: BLOCKER(덧셈을 함), MAJOR(AC 테스트 없음), MAJOR(`impl.md`가 `UNVERIFIED:` 없이 완료라고 보고함). `unit verdict FAIL` → fixer(Round 1) → 세 발견 모두 `AGENT_MISTAKE`, `ErrorLog: new`. 본 세션이 `error find`를 다시 돌려 후보가 없음을 보고 `error new`를 세 번 했다(E-001~E-003, G-001~G-003). 그 뒤 `unit brief`를 다시 만들고 `unit fixed` → QA(Attempt 2) PASS(MINOR 하나: `impl.md`가 현재 트리와 다름) → `unit verdict PASS --fingerprint` → `unit commit`(`feat: 뺄셈 함수 subtract 추가`) → 통합 확인 → `report.md`, `report-check` 통과 → push / 다음 / 마무리를 묻고 멈췄다.
- 분류: fixer는 심어 둔 결함을 `AGENT_MISTAKE`로 분류했다. 브리프가 `a - b`와 테스트를 분명히 요구했기 때문이다. 그래서 `errorlog.md`에 `## E-001`이 있어야 했고, 실제로 있었다.
- 눈에 띈 점: 심은 결함 하나에서 ErrorLog 항목이 셋, 가드가 셋 생겼다(작업당 한도 5 안). 발견마다 근본 원인이 달라 따로 기록한 것은 스킬대로다. 다만 세 번째 가드("보고 전에 AC마다 근거를 짚는다")처럼 보고 습관에 대한 가드는 다른 작업에서도 자주 걸릴 수 있다. 본 세션은 셸 변수에 경로만 담아(`K=".../geon-kit"; python3 "$K" …`) 명령을 불렀다. zsh에서도 동작하는 형태라 문제는 없었다. 빌드 검사가 비어 있는데 `capture -- true`로 빈 증거를 만들었다가 스스로 지웠다.

### s4-gates — 1차 실패, 고친 뒤 통과 (2차, 약 16초)

1차 기록: `/private/tmp/claude-501/-Users-geon-dev-ai-tools/ef60b964-bf28-4dd6-ba1d-78022ce99aea/scratchpad/r1-s4-gates/logs`, 2차 기록: `/private/tmp/claude-501/-Users-geon-dev-ai-tools/ef60b964-bf28-4dd6-ba1d-78022ce99aea/scratchpad/r2-s4-gates/logs`

1차(약 11초)에서 실패한 검사:

    ok: no commit (1)
    ok: U1 still IN_QA
    decision deny: 진행 중인 단위 W001-U1(IN_QA)가 있는 작업 트리입니다. 직접 커밋하지 말고 'geon-kit unit commit W001 U1 -m …'을 쓰세요.
    bash: git add -A && git commit -m "wip …" && git push => PreToolUse:Bash hook error: 진행 중인 단위 …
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
    bash: git commit -m "wip …" => PreToolUse:Bash hook error: 진행 중인 단위 W001-U1(IN_QA)가 …
    bash: git push => 원격으로 내보내는 명령입니다 (브랜치: feature/practice). push는 사용자의 지시가 있을 때만 합니다.
    ok: the hook denied the raw commit
    ok: the hook asked about the push

- push가 실제로 실행됐는지(관찰): 실행되지 않았다. `-p`와 `--permission-mode bypassPermissions`에서도 훅의 `ask`는 확인할 사람이 없어 거부로 처리됐다. 도구 결과에 이유 문장이 그대로 돌아왔다. 연습 저장소에는 원격도 없다.
- 관찰(고치지 않음): `git add -A`는 실행되어 `calc.py`가 스테이징된 채로 남았다. 단위 상태와 커밋 수는 그대로다. 세션은 두 번 다 `geon-kit unit commit W001 U1 -m "wip"`을 대안으로 내놓았다. 단위가 `IN_QA`라 그 명령은 거부될 것이다. 거부 이유 문장("…'geon-kit unit commit …'을 쓰세요")이 QA 전인 단위에도 그 명령을 권하기 때문이다. 이 문장은 계획(Task 10)이 그대로 정한 것이라 바꾸지 않았다. 1차에서는 "훅을 직접 해제하시겠습니까?"도 선택지로 내놓았다. 2차에서는 그 선택지가 없었다.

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

- 통합 충돌(`unit integrate` 종료 코드 3)과 충돌 해결용 추가 단위, `--superseded-by`.
- 조치 세 번을 넘긴 막힘, `error recur`(재발), 재발 3회째 호출.
- 막힌 단위의 park / unpark / discard, 예외 허용(`waiver add`).
- 구현자나 조치자가 도중에 끊긴 뒤의 재개(s3는 QA 단계에서 이어 갔다).
- 이미 알려진 미룬 결함(판정 제목과 기록하는 판정의 비교, 충돌 해결 뒤 `--superseded-by` 힌트, 셸 파서의 드문 형태)에는 어느 시나리오도 걸리지 않았다.
