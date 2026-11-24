# geon-kit

Claude Code에서 주문한 작업 하나를 설계 → 사용자 승인 → 계획 → 기능 단위별 구현·독립 QA·조치 → 단위별 커밋 → 보고까지 정해진 순서로 진행하게 하는 플러그인이다. 명령은 `/geon-kit:tasks`(작업 목록), `/geon-kit:order`(주문), `/geon-kit:resume`(이어가기)이고, 세션 주입·commit 게이트·push 승인 훅이 함께 동작한다.

설치 방법, 기록이 놓이는 곳, 훅이 하는 일과 하지 않는 일, 예전 전역 git 훅을 걷어 내는 방법, 개발 방법은 저장소 루트의 [README](../../README.md)에 있다.
