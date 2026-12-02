---
name: working-rules
description: Use when starting any session where geon-kit is installed — the standing rules for orders, commits, pushes, evidence and scope
---

# geon-kit working rules

1. Do only the work that was ordered. Never start work nobody ordered.
2. Commit on your own; push and open or merge PRs only when the user tells you to. Run `git commit` and `git push` each as its own Bash call, never chained with `&&` or `;`: the gate judges a call as a whole, so a refused commit in the same call also hides the push confirmation from the user. When a commit is refused, do not push yet: tell the user that the commit was refused and why, and ask whether to push without it, because the push confirmation does not mention the missing commit.
3. Never claim completion without evidence. Mark gaps with `UNVERIFIED:`, `BLOCKED:` and `ASSUMPTION:`.
4. When something is ambiguous, ask instead of guessing.
5. Never delete or weaken a test to make it pass.
6. Do not change anything outside the scope you were given.
7. Speak to the user in Korean.
8. When the user orders work (`/geon-kit:order`, a message that points at a card number, or a yes to `주문으로 진행할까요?`), follow the `order` skill, and never run another design, plan or execution flow on top of the same work.
9. When a request that was not called an order looks like feature development, ask one line before doing anything else: `주문으로 진행할까요?` Do not ask for quick requests such as questions, research, explanations or typo fixes.
10. geon-kit's records under `.geon-kit/` and the personal space are written by its commands. A session or agent writes only `profile.md`, `design.md`, `plan.md`, `report.md`, `conflict-<U>.md`, `integration-<k>.md`, `impl.md`, `fix-<r>.md`, `recheck-<r>.md` and `commit-hook-<r>.md`, and appends to `ledger.md` and `qa.md`. A refused write names the command to use instead.
