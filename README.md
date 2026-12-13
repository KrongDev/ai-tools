# geon-tools

Claude Code 플러그인 마켓플레이스다. 지금은 플러그인 `geon-kit` 하나가 들어 있다.

`geon-kit`은 Claude Code에서 기능 개발을 정해진 순서로 진행하게 하는 작업 흐름 도구다. 주문한 작업 하나를 설계 → 사용자 승인 → 계획 → 기능 단위별 구현·독립 QA·조치 → 단위별 커밋 → 보고까지 끌고 가고, 진행 상태와 근거를 파일로 남긴다.
상태 변경, 횟수 세기, 커밋 가능 여부처럼 기억에 맡기면 안 되는 일은 스킬의 글이 아니라 `geon-kit` 명령과 훅이 맡는다. 같은 실수가 되풀이되면 ErrorLog와 재발 방지 규칙으로 다음 작업에 넘긴다.

## 요구 사항

- Python 3.9 이상(표준 라이브러리만 쓴다. 설치할 패키지는 없다)
- git 2.25 이상
- macOS, Linux 또는 Windows
- Claude Code

Windows에서는 Git for Windows가 있어야 한다(Claude Code의 Bash 도구와 훅이 그 안의 Git Bash로 돈다). 훅은 `python3`, `py -3`, `python` 순으로 실제로 실행되는 Python을 찾는다. Windows의 `python3`는 Microsoft Store 자리표시자라서 실행되지 않는 경우가 많기 때문이다. 찾은 Python의 경로는 사용자 임시 폴더의 `geon-kit-python` 파일에 적어 두고 다음 훅부터 그대로 쓴다. Python을 바꿨으면 이 파일을 지운다. 셋 다 안 되면 환경 변수 `GEON_KIT_PYTHON`에 `python.exe` 경로를 준다.

## 설치

Claude Code 세션 안에서:

    /plugin marketplace add <이 저장소 경로>
    /plugin install geon-kit@geon-tools

`<이 저장소 경로>`는 이 저장소를 받아 둔 로컬 폴더(예: `~/dev/ai-tools`, Windows는 `C:\Users\<나>\dev\ai-tools`)다. 설치한 뒤 새 세션을 열면 세션 시작 때 작업 규칙이 들어온다. 터미널에서는 `claude plugin marketplace add <이 저장소 경로>`와 `claude plugin install geon-kit@geon-tools --scope user`로 같은 일을 한다.

로컬 폴더로 추가한 마켓플레이스는 그 폴더의 플러그인(`plugins/geon-kit/`)을 세션마다 그대로 읽는다. 그래서 저장소의 작업 트리를 고치거나 브랜치를 바꾸면 다음 세션부터 그대로 반영되고, 저장소를 옮기거나 지우면 플러그인이 동작하지 않는다.

## 명령

| 명령 | 쓰임 |
|---|---|
| `/geon-kit:tasks` | 작업 목록을 본다. `/geon-kit:tasks add <제목>`으로 작업 카드를 추가하고, `/geon-kit:tasks W003`으로 한 건을 본다. 카드를 "다음에 할 것"(`ORDERED`)이나 "그만둠"(`DROPPED`)으로 바꿀 수도 있다. 여기서는 작업을 시작하지 않는다. |
| `/geon-kit:order` | 작업을 주문한다. `/geon-kit:order W003`처럼 카드를 가리키거나 `/geon-kit:order "요청 문장"`으로 카드를 만들면서 시작한다. "W003 진행해 줘"라고 말로 해도 된다. 준비 → 설계(승인을 받을 때까지 멈춤) → 계획 → 실행 → 통합 확인 → 보고의 여섯 단계를 거친다. |
| `/geon-kit:resume` | 끊긴 작업을 이어 간다. 새 세션, 대화 압축 뒤, 막힌 단위에 대해 결정을 내린 뒤에 쓴다. 번호 없이 부르면 이 저장소에서 진행 중인 작업을 보여 주고, `/geon-kit:resume W003`은 기록을 읽어 멈춘 지점부터 계속한다. 대화 기억보다 `ledger.md`와 `git log`를 믿는다. |
| `/geon-kit:working-rules` | 작업 규칙 한 장(주문받은 일만 한다, 커밋은 스스로 하고 push는 지시가 있을 때만 한다, 근거 없이 완료를 말하지 않는다 등). 세션을 시작할 때마다 자동으로 들어오므로 직접 부를 일은 거의 없다. |

설계 승인과 push 두 곳에서는 항상 멈추고 사용자에게 묻는다. 설계 승인은 대화에서 멈추는 지점이다. 세션이 설계를 보여 주고 턴을 끝내며, 사용자가 설계 전체를 조건 없이 승인했을 때만 그 말을 `ledger.md`에 적고 다음으로 간다. 조건이나 고칠 점이 붙은 답은 승인이 아니다. 권한 프롬프트로 묻지는 않는다. push는 권한 프롬프트로도 묻는다(아래 훅).

그 밖에 이럴 때도 멈추고 묻는다.

1. 요구가 여러 갈래로 읽혀 추측이 필요할 때
2. 시작할 때 작업 트리에 커밋하지 않은 변경이 있을 때
3. 프로필이 없거나 검사 명령이 실행되지 않아 검증할 수단이 없을 때
4. 승인한 설계가 틀린 것으로 드러났을 때
5. 조치를 세 번 하고도 QA가 실패할 때
6. 같은 실수가 세 번째 나올 때
7. 필요한 검사를 돌릴 수 없거나, 기준선에 없는 실패를 예외로 넘겨야 할 때
8. 새 의존성, 구조 변경, 데이터 삭제처럼 되돌릴 수 없거나 구조적인 변경이 필요할 때

## 기록이 놓이는 곳

기록은 두 곳에 나뉜다.

**개인 공간** — 기본 `~/.geon-kit/`. 환경 변수 `GEON_KIT_HOME`을 주면 그 경로를 쓴다. 프로젝트를 넘나드는 내 것이다.

- `items/W001.md`: 작업 카드(제목, 요청 원문, 프로젝트 경로, 상태, 날짜)
- `errorlog.md`, `errors/`: ErrorLog(에이전트가 한 실수의 기록과 색인)
- `guards.md`: 재발 방지 규칙(다음 작업의 구현 지시에 들어간다)

**프로젝트 공간** — `<저장소의 주 작업 트리>/.geon-kit/`. 그 저장소 작업의 산출물이다. 안에 `*` 한 줄짜리 `.gitignore`를 두어 스스로를 무시하므로 `git status`와 이력에 나타나지 않고, 저장소의 추적 파일은 건드리지 않는다.

- `profile.md`: 프로젝트 프로필(빌드·테스트 명령, 브랜치 규칙, 커밋 규칙). 첫 주문 때 초안을 만들고 사용자가 확인한다.
- `items/W001/`: `design.md`, `plan.md`, `ledger.md`(진행 기록), `state.json`, `baseline/`(시작 커밋의 검사 결과), `units/U1/`(구현 지시, 구현 보고, QA 판정, 조치 보고, 명령 출력), `report.md`
- `worktrees/`: 병렬로 진행하는 단위의 임시 worktree

`git clean -fdx`는 프로젝트 공간을 지운다. 그때 남는 것은 개인 공간의 작업 카드와 git 이력뿐이다.

## 훅이 하는 일

| 장치 | 걸리는 때 | 하는 일 |
|---|---|---|
| 세션 주입 | 세션 시작, 재개, `/clear`, 압축 직후 | 작업 규칙, 이 프로젝트의 재발 방지 규칙 요약, 이 저장소에 진행 중인 작업이 있으면 그 번호와 `/geon-kit:resume <번호>`를 세션에 넣는다. Windows에서는 이 컴퓨터에서 쓸 `KIT` 접두사(훅을 실행한 Python의 경로와 `bin/geon-kit`)와, git·gh·`KIT` 명령은 Bash 도구로만 실행하라는 안내도 넣는다. |
| commit 게이트 | Claude가 `git commit`을 실행하기 직전 | 그 작업 트리에 진행 중인 기능 단위가 있으면 Claude가 직접 하는 `git commit`을 거부한다. 거부 이유는 단위의 상태에 따라 다르다. QA를 통과한 단위(`PASSED`)면 단위 커밋 명령(`geon-kit unit commit`)을 쓰라고, 아직 QA를 통과하지 않은 단위면 통과할 때까지 그 작업 트리에서는 아무것도 커밋할 수 없다고, 변경이 남은 막힌 단위면 이어서 할지, 치워 둘지(park), 버릴지(discard)는 사용자가 정한다고 알린다. 명령이 어느 작업 트리에서 커밋하는지 알 수 없으면(변수에 담긴 경로 등) 승인을 요청하고, 단위 기록(`state.json`)을 읽지 못하면 `geon-kit 게이트 오류: …`로 승인을 요청한다. 진행 중인 단위가 없으면 관여하지 않는다. |
| push 승인 | Claude가 `git push`, `gh pr create`, `gh pr merge`, `gh release create`를 실행하기 직전 | 항상 사용자 승인을 요청하고(`원격으로 내보내는 명령입니다 (브랜치: …)`), 내보내는 브랜치를 refspec에서 읽어 모두 보여 준다. 그중에 main, master, 프로필의 기준 브랜치(`base_branch`)나 프로필에 적은 보호 브랜치(`protected_branches`)가 있거나, `--all`, `--mirror`처럼 브랜치를 하나로 이름 댈 수 없으면 `경고: 보호 브랜치입니다.`를 붙인다. |
| 쓰기 보호 | Claude가 Write·Edit·MultiEdit·NotebookEdit 도구로 쓰기 직전, 그리고 Bash의 `>`, `>>`, `tee`, `sed -i`, `cp`, `mv`, `rm` 실행 직전 | 명령이 쓰는 기록(`state.json`, `waivers.md`, 기준선, 구현 지시, 사용자 답, 검사 근거, 작업 카드, ErrorLog, 개인 공간 전체)을 고치려 하면 거부하고 `geon-kit이 관리하는 기록입니다: <경로>. …`로 대신 쓸 명령을 알려 준다. `ledger.md`와 `qa.md`는 덧붙이기만 되어서, 앞의 내용을 그대로 두고 끝에 붙이는 쓰기만 통과한다(Bash에서는 `>>`, `tee -a`; `>`는 파일이 아직 없을 때만, 지우기는 항상 거부). 세션과 에이전트가 쓰는 기록(`profile.md`, `design.md`, `plan.md`, `report.md`, `conflict-<U>.md`, `integration-<k>.md`, `impl.md`, `fix-<r>.md` 등)과 worktree 안은 그대로 둔다. Bash의 대상 경로는 `cd` 위치를 기준으로 풀고, 변수에 담긴 경로는 `.geon-kit`(또는 개인 공간)이 글자에 들어 있을 때만 확인한다. 파이썬 같은 프로그램 안의 파일 쓰기와 그 밖의 파일 쓰기 명령(`truncate`, `dd`, `ln`, `touch`, `install`, `perl -pi`, `find -delete`, `find … -exec`, `xargs rm` 등)은 보지 못한다. `env`, `sudo`, `nohup`, `command`, `exec`, `time` 뒤의 쓰기는 보지만, `timeout`, `nice`, `stdbuf`로 감싼 쓰기는 보지 못한다. |
| PowerShell 돌려보내기 | Windows에서 Claude가 PowerShell 도구로 명령을 실행하기 직전 | 게이트는 Bash 명령만 읽는다. 그래서 PowerShell 명령에 커밋, push, 사용자 승인 명령, `geon-kit` 명령이 들어 있거나 기록 공간(`.geon-kit`, 개인 공간)이 적혀 있으면 거부하고 `geon-kit 게이트는 Bash 도구의 명령만 읽습니다. …`로 Bash 도구에서 다시 실행하라고 알린다. 읽기만 하는 명령(`git status`, `git log`)과 그 밖의 명령은 그대로 둔다. |

같은 훅은 사용자만 정할 수 있는 세 가지에도 승인을 요청한다.

- 예외 허용 `waiver add`: `예외 허용은 사용자만 할 수 있습니다: <대상> — <이유>`
- 막힌 단위의 변경 버리기 `unit discard`: `막힌 단위의 변경을 버립니다(되돌릴 수 없음): <작업> <단위> — …` 뒤에 무엇이 지워지는지 적는다. 주 작업 트리의 단위면 그 작업 트리에서 지워질 파일 목록(`git status --porcelain`, 20개까지, 그 뒤는 "외 N개"), worktree 단위면 그 worktree와 브랜치, 치워 둔(park) 단위면 치워 둔 변경만 버리고 작업 트리는 건드리지 않는다는 것.
- 조치 3회 한도 다시 열기 `unit unblock … --reset-rounds`: `조치 3회 한도를 다시 엽니다(조치 횟수를 0으로 되돌림): <작업> <단위>. 사용자가 다시 시도하기로 정했을 때만 승인하세요.`

훅은 `git commit`, push와 이 세 명령을 명령 줄 어디에 있든 찾는다: `&&`나 `;` 뒤, `\` 줄 이음 뒤, `bash -c '…'`나 `$(…)` 안, `timeout`, `env` 같은 감싼 명령 뒤, 도구 경로를 변수에 담은 형태. 명령을 끝까지 읽지 못했는데(닫히지 않은 따옴표나 here-document) 그 안에 이런 것이 들어 있을 수 있으면 `geon-kit이 이 명령을 끝까지 읽지 못했습니다 …`로 승인을 요청한다. 설계 승인(`design approve`)은 훅이 묻지 않는다. 위에 적은 대화의 멈춤이 그 자리다.

### 막지 않는 것

- 훅은 Claude가 실행하는 명령에만 걸린다. 사람이 자기 터미널에서 하는 커밋과 push는 막지 않는다.
- 에이전트가 얼마나 묻지 않고 명령을 실행하는지는 세션의 권한 모드가 정한다. 플러그인은 권한 모드를 바꿀 수 없다.
- 플러그인은 사용자 설정(`~/.claude/settings.json`)을 스스로 고치지 않는다.
- `profile.md`는 준비 단계에서 세션이 초안을 쓰는 파일이라 쓰기 보호가 막지 않는다. 그래서 에이전트가 QA가 돌릴 검사 명령(`check.*`)을 바꿀 수 있다.
- PowerShell 명령은 셸 문법으로 대강 읽는다. 기록 공간을 글자로 적지 않은 PowerShell 쓰기(변수에 담은 경로 등)와 PowerShell 안에서 부르는 다른 프로그램의 파일 쓰기는 보지 못한다.

## 예전 전역 git 훅 걷어 내기

`~/.claude/settings.json`에 `git commit`이나 `git push` 앞에서 승인을 묻는 `PreToolUse` 훅을 걸어 두었다면(예: `git_add.sh`, `git_commit.sh`, `git_push.sh`를 부르는 항목) 설치한 뒤 직접 정리한다.

- **commit 승인 훅(`git_commit.sh`)은 걷어 낸다.** 이 플러그인에서는 QA를 통과한 단위를 에이전트가 스스로 커밋한다. 커밋마다 승인을 묻는 훅이 있으면 그 흐름과 어긋나고 단위마다 작업이 멈춘다. 커밋의 안전장치는 commit 게이트와 단위 커밋 명령이 맡는다.
- **push 승인 훅(`git_push.sh`)도 걷어 낸다.** 이 플러그인의 push 승인 훅과 같은 일을 하므로 남겨 두면 push 때 두 번 묻는다.
- **`git_add.sh`** 같은 다른 git 훅은 하는 일을 보고 정한다. 단위 커밋 명령은 스스로 그 단위의 변경을 stage하므로, `git add`마다 승인을 묻는 훅이라면 걷어 낸다.

방법: `~/.claude/settings.json`을 열어 `hooks.PreToolUse` 아래에서 그 스크립트를 부르는 항목을 지우고(스크립트 파일은 남겨 둬도 된다), 새 세션을 연다. `/hooks`로 남은 훅을 확인할 수 있다.

## 개발

저장소 구조:

    .claude-plugin/marketplace.json   마켓플레이스(geon-tools)
    plugins/geon-kit/                 플러그인
      skills/                         tasks, order, resume, working-rules
      agents/                         implementer, qa, fixer
      hooks/                          세션 주입, Bash 명령 게이트, 쓰기 보호
      bin/geon-kit, lib/geon_kit/     상태와 검사를 맡는 명령
      templates/                      설계, 계획, 보고, 프로필, 에이전트 기록 양식
    tests/                            명령·훅·레이아웃 테스트
    tests/rehearsal/                  실제 세션으로 주문 흐름을 돌려 보는 리허설
    docs/                             설계 문서와 계획

테스트(저장소 루트에서, Python 3.9 하한을 지키는지 시스템 Python으로도 돌린다):

    python3 -m unittest discover -s tests -v
    /usr/bin/python3 -m unittest discover -s tests -v

Windows에서는 Git Bash에서 `py -3 -m unittest discover -s tests -v`로 돌린다. 저장소의 `.gitattributes`가 모든 텍스트 파일을 LF로 받게 한다. Git for Windows는 기본으로 CRLF로 받는데, 그러면 `sh` 훅이 깨진다.

매니페스트 검사:

    claude plugin validate . < /dev/null
    claude plugin validate ./plugins/geon-kit < /dev/null

설치하지 않고 이 작업 트리의 플러그인으로 세션 열기(바뀐 스킬과 훅을 바로 확인할 때):

    claude --plugin-dir ./plugins/geon-kit

개인 공간을 건드리지 않으려면 `GEON_KIT_HOME=<임시 폴더>`를 함께 준다. 리허설은 `sh tests/rehearsal/make-practice-repo.sh <빈 폴더>`로 연습 저장소를 만들고 `sh tests/rehearsal/run.sh s1-serial <연습 저장소>`로 돌린다. 시나리오는 `s1-serial`, `s2-parallel`, `s3-fix-resume`, `s4-gates`, `s5-superpowers`, `s6-powershell`(Windows에서만), `s7-write-guard`다. 두 스크립트는 `python3`, `py -3`, `python` 가운데 실행되는 첫 Python을 쓰고, `run.sh`의 Python은 `REHEARSAL_PYTHON`으로 정할 수도 있다. 결과는 `tests/rehearsal/RESULTS.md`에 적는다.

### Windows에서 확인한 것

2026-12-13, 0.3.0. Windows 11 Home, Git for Windows 2.47.1, Claude Code 2.1.346, Python 3.14.0. 이 PC는 `python3`가 Microsoft Store 자리표시자이고 Git의 `core.autocrlf`가 `true`다.

| 확인 | 결과 |
|---|---|
| 단위 테스트, Windows | Python 3.14.0, 3.12.10, 3.11.13에서 265개 모두 통과 |
| 단위 테스트, Linux | Docker `python:3.9-slim`(Debian, `/bin/sh`는 dash, Python 3.9.25)에서 265개 통과, Windows 전용 2개는 건너뜀. 이 확인에서 Linux와 macOS에서만 실패하던 테스트 하나를 찾아 고쳤다(`bfed916`) |
| 명령 전 과정 | 공백과 한글이 든 저장소 경로에서 실제 프로세스로 실행: `item new`, 프로필·설계·계획 검사, 기준선, 단위 시작·제출·판정·커밋, worktree 단위 통합, `error new`·`error find`, `report-check`. 출력은 UTF-8이고 기록 파일에 CR이 없다 |
| 훅 판정 | `hooks.json`과 같은 형태(`sh "<플러그인>/hooks/…"`)로 Claude Code 형식 입력을 넣었다. Bash 29건, Write 계열 9건, PowerShell 9건, 세션 시작 2건이 모두 기대한 판정을 냈다. 기록 경로를 `/c/…`, `C:\…`, `C:/…`, `~/.geon-kit`, `cd` 뒤 상대 경로, `.GEON-KIT` 중 어느 것으로 적어도 막힌다 |
| 동시 쓰기 | 12개 프로세스가 동시에 `item new`나 `error new`를 해도 번호가 겹치지 않았다(W002~W013, E-002~E-013). 재발 방지 규칙 개수 한도도 지켜졌다 |
| Python 찾기 | `geon-kit-python` 캐시가 없어진 Python을 가리키거나 비어 있으면 다시 찾아 고쳐 쓴다. 공백과 한글이 든 경로에 설치해도 훅 넷과 세션 시작이 돈다 |
| 리허설 | 저장소의 `run.sh`를 고치지 않고 돌려 일곱 시나리오가 모두 통과했다. Windows용 `s6-powershell`은 PowerShell 도구로 한 커밋이 Bash 도구로 돌려보내지는지, `s7-write-guard`는 Edit와 `sed -i`로 `state.json`을 고치면 거부되고 `ledger.md` 덧붙이기는 통과하는지 본다. 세션이 부른 `geon-kit` 명령 90번이 모두 세션 시작 때 받은 Windows `KIT` 접두사를 썼다. 자세한 기록은 `tests/rehearsal/RESULTS.md`에 있다 |
| 설치본 | `claude plugin list`에 0.3.0, user 범위, 이 작업 트리에서 읽음으로 나온다. 설치본으로 연 세션에서 `/geon-kit:tasks`가 Windows `KIT`로 목록을 읽었다 |

확인하지 못한 것과 한계:

- macOS에서는 돌리지 않았다. 같은 POSIX 경로는 Linux(dash)에서 확인했다.
- Python을 하나도 찾지 못하면 훅이 종료 코드 1과 안내 글로 끝난다. Claude Code는 이때 도구 실행을 막지 않으므로 게이트 없이 진행된다. Windows 지원 전 `python3`로 바로 실행하던 때도 같았다.
- 훅은 git·gh·`geon-kit` 명령이나 geon-kit 공간이 적힌 호출만 Python으로 넘겨 판정한다. 이 판정이 이 PC에서 한 번에 0.6초 안팎, 부하가 있을 때 1~1.5초 걸린다. 그 밖의 호출은 셸에서 바로 끝난다.
