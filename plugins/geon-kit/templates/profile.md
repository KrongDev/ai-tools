---
name:
base_branch:
protected_branches:
branch_pattern:
commit_convention:
check.format:
check.lint:
check.build:
check.test:
check.integration:
conventions:
---
# 프로젝트 프로필

위 머리말의 각 키에 값을 적는다. 값은 한 줄로 쓴다. 이 파일은 프로젝트 공간(`.geon-kit/profile.md`)에 둔다.

- `name`: 프로젝트 이름.
- `base_branch`: 작업을 합칠 기준 브랜치. 예: `main`.
- `protected_branches`: 직접 작업하면 안 되는 브랜치. 쉼표로 구분한다. 예: `main,master`.
- `branch_pattern`: 작업 브랜치 이름 규칙. 예: `feature/{slug}`.
- `commit_convention`: 커밋 메시지 규칙. 예: `Conventional Commits, 한국어 설명`.
- `check.format`: 서식을 검사하는 명령. 파일을 고치지 않고 검사만 하는 형태로 적는다(예: `prettier --check .`). 커밋 훅이 서식기를 돌리면 그것을 여기에 적는다. 비워 두면 건너뛴다.
- `check.lint`: 정적 검사 명령. 커밋 훅이 돌리는 검사도 여기에 적는다(`--fix` 없이). 비워 두면 건너뛴다.
- `check.build`: 빌드 명령. `check.build`와 `check.test` 가운데 하나는 반드시 적는다.
- `check.test`: 테스트 명령.
- `check.integration`: 통합 검사 명령. 기준선에는 들어가지 않는다.
- `conventions`: 따라야 할 규약 문서의 경로. 쉼표로 구분한다.
