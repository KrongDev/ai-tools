# Phases 2 and 3 — Design and plan

## Phase 2 — Design

### Research

Read the request on the card (`KIT item show <ID>`, section `## 요청`). Then read the code it touches and the code around it: the files, the functions, the existing tests and how they are laid out. Note every fact you will rely on with its `file:line`.

If the request can be read in two or more ways that lead to different behaviour, and the code does not settle it, stop and ask about exactly those points (in Korean, each with the readings you see). Ask nothing else: decide small things yourself and write them into `ledger.md` with the reason.

### design.md

Write `<dir>/design.md` from `${CLAUDE_PLUGIN_ROOT}/templates/design.md`, in Korean, keeping its headings exactly:

- `# 설계 — <ID>`
- `## 배경과 목적`: why, quoting the request verbatim.
- `## 범위`: `- 포함:` and `- 범위 밖:`.
- `## 현재 코드`: what exists now, each fact with its `file:line`.
- `## 변경 방식`: the approach and why it was chosen.
- `## 기능 단위`: one `### U<n> — <name>` section per unit, numbered U1, U2, … without gaps, each with `- 동작:`, at least one `- AC-<n>:` line (an acceptance criterion that can be checked objectively) and one `- 테스트:` line (unit tests are required; say whether integration tests are needed and why).
- `## 위험과 대응` and `## 열린 질문` (write `없음` when there is none).

A feature unit is one behaviour the user can check, with its acceptance criteria. Each unit must meet all three conditions:

1. It verifies on its own: with only this unit and the units before it applied, the build and the tests pass.
2. It carries its code and its tests together.
3. It does not half-change another unit's behaviour.

Each unit becomes exactly one commit. When two behaviours are both asked for, they are normally two units.

### Check

Run `KIT design check <ID>`. On success it prints `units: U1,U2`. On exit 1 it prints one `design.md: …` line per problem on stderr; fix each one in `design.md` and run the check again until it passes.

### Ask for approval

Show the user, in Korean, in the conversation:

- the path of `design.md`;
- every unit: its id, name, behaviour, every `AC-n` line and its test line;
- the files the change will touch;
- any open question.

End with one line asking for approval (for example `이 설계로 진행할까요? 승인하시면 "승인"이라고 답해 주세요. 고칠 점이 있으면 알려 주세요.`), and stop: end your turn. Do not run `design approve`, write `plan.md` or start anything else before the answer.

### The answer

`design approve` is not held by any permission prompt, so this reading of the answer is what keeps the approval the user's.

- Approval is an unconditional yes to the whole design as shown (for example `승인`, `진행`, `좋아요`, `네, 이대로 해 주세요`). First write the user's words into `ledger.md`, verbatim: `- 설계 승인: "<the user's reply>"`. Then run `KIT design approve <ID>`; it prints `approved: <hash>`. From now on `design.md` is frozen: any edit to it makes `unit start` and `unit commit` refuse with `design.md changed after approval` and `resume-info` print `next: design (changed after approval)`, and changing the design needs a new approval (see `references/blocked.md`). Go straight on to phase 3 in the same turn.
- Anything else is not approval: a yes with a condition or a change (`좋아요, 근데 U2는 빼고`), a change request, a question, or an answer about only part of the design. Change `design.md` as asked (or answer the question), run `KIT design check <ID>` again, show the changed design the same way, and stop again.

## Phase 3 — Plan

Write `<dir>/plan.md` from `${CLAUDE_PLUGIN_ROOT}/templates/plan.md`, in Korean:

- `# 구현 계획 — <ID>`
- `## 실행 배치`: one line per batch, `- 1: U1`, `- 2: U2,U3`. Every unit is in exactly one batch; a batch has at most three units; a batch starts only after every earlier batch is finished.
- `## 단위별 계획`: one `### U<n> — <name>` section per unit, with `- 파일:` (files to touch or create, names and signatures of the interfaces) and `- 순서:` (the steps, the tests to write, how to check them).

Units go into the same batch (run in parallel) only when all three hold:

1. Neither uses what the other produces.
2. They touch no file in common.
3. They change no shared resource (migration numbers, a shared settings file, a lock file, generated code).

When in doubt, serial: one unit per batch, in dependency order. Write the reason for each batching decision into `ledger.md`.

Run `KIT plan check <ID>`. It prints `batches: U1 | U2,U3`. On exit 1, fix each `plan.md: …` line and run it again.

Then tell the user once, in one Korean line, how many units there are and how they are batched (for example `단위 2개를 U1 → U2 순서로 직렬 진행합니다.`), and go on without waiting for an answer: the units and their criteria are already approved. Open `references/execute.md` and start the first batch in the same turn.
