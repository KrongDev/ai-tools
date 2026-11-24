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
