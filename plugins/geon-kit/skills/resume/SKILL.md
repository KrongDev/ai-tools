---
name: resume
description: Use when work under an order was interrupted — a new session, a compaction, or a blocked unit the user has now decided about
argument-hint: "[W001]"
---

# resume — continue an interrupted order from its records

You continue an order (see the `order` skill) exactly where its records say it stopped: no finished unit is redone, no step such as QA is skipped. Your memory of the conversation is not a source; the tool's state, `ledger.md` and `git log` are. Once you know the step, the `order` skill and its references (`${CLAUDE_PLUGIN_ROOT}/skills/order/references/`) are your instructions, from that step on; this skill does not repeat them.

`KIT` below means `python3 "${CLAUDE_PLUGIN_ROOT}/bin/geon-kit"`. If `${CLAUDE_PLUGIN_ROOT}` is not replaced by a real path in this text, the plugin root is the folder two levels above this skill's base directory. Write every command out in full with the absolute prefix, never through a shell variable such as `$KIT` (zsh does not split a variable into words), and use the same absolute prefix in every agent prompt. Run `KIT` from the repository's main work tree.

## 1. Find the item

- No card number: run `KIT resume-info`. It prints one line per item of this repository whose card is `IN_PROGRESS` or `BLOCKED` (`W001 IN_PROGRESS <title>`), or `(진행 중인 작업 없음)`. Show the lines, ask in Korean which one to continue, and stop. With nothing in progress, say so and point to `/geon-kit:tasks`.
- A card number: run `KIT item show <ID>`. If `status:` is `TODO` or `ORDERED`, this is not a resumption: the user starts it with `/geon-kit:order <ID>`. If it is `DONE` or `DROPPED`, there is nothing to continue. If it is `BLOCKED` and you are about to continue, run `KIT item status <ID> IN_PROGRESS` first.

## 2. Read where it stands

1. `KIT item summary <ID>`: the card's status, the work `branch:`, and one line per unit (`U1 COMMITTED <sha> fix_rounds=<n> qa_attempts=<n>`).
2. `git branch --show-current` and `git status --porcelain` in the main work tree. If the branch is not the work branch, stop and ask the user before switching.
3. The item folder `<repo>/.geon-kit/items/<ID>/`: read `ledger.md` to the end. The tool appends every unit transition there, and the conductor appended its decisions (`- <what> — <why>`) and the user's answers.
4. `KIT resume-info <ID>`: the `next:` lines. Exit 1 `… is not initialized in this repository` means you are in the wrong repository (the card's `project:` names the right one) or the project records were deleted: stop and ask.
5. Read `base_sha` and `branch` from the item's `state.json` and run `git log --format=%h <base_sha>..<branch>`. Every unit that `item summary` shows as `COMMITTED`, except one that `resume-info` lists as `next: U<n> integrate` (its commit is still on its own worktree branch), must have its sha in that log; the summary prints the sha that is on the work branch. A unit whose sha is missing, or a commit that no unit and no `ledger.md` line accounts for, is a contradiction: stop and show it to the user.

If anything you remember of the conversation differs from `ledger.md` or `git log`, believe `ledger.md` and `git log`.

## 3. Act on each `next:` line

Several lines can appear (a batch of units, or an extra unit next to others). Units of one batch run as in `references/parallel.md`; handle a `blocked` line after the others have reached a commit or a stop.

| `next:` line | Meaning | Where to go and what to do |
|---|---|---|
| `design` | design not approved yet | `references/design.md`. If `design.md` exists, run `KIT design check <ID>`, show it and ask for approval again; when the message you are answering is the user's approval of it, run `KIT design approve <ID>` instead. Without `design.md`, research and write it. |
| `plan` | design approved, no batches | `references/design.md`, phase 3: write `plan.md`, `KIT plan check <ID>`. |
| `U<n> start` | unit not started (batch ready) | An extra unit (`ledger.md` has `U<n> added (integration fix)`) goes straight to `FIXING` on `unit start` and never has an implementer: follow `references/execute.md` phase 5 steps 3–5, or for a conflict (a `conflict-U<k>.md` note, title `U<k> 충돌 해결`) `references/blocked.md` "Integration conflict" steps 3–7, which include the `git cherry-pick -n`. Any other unit: `references/execute.md` step 1; several units of one batch: `references/parallel.md` step 1 (`--worktree`). |
| `U<n> implement` | started, not submitted | See "Interrupted implementer or fixer" below. |
| `U<n> qa (attempt n)` | submitted, no verdict for attempt n | Open `units/U<n>/qa.md`. If it already has a complete `## Attempt n` section (ending with `fingerprint:`), QA finished: run `unit verdict` with that section's result and fingerprint (`references/execute.md` step 5). Otherwise dispatch `geon-kit:qa` with `Attempt: n`. |
| `U<n> fix (round r)` | fix round r open | See "Interrupted implementer or fixer" below: dispatch `geon-kit:fixer` again with `Round: r` (`references/execute.md` step 7). For an extra unit before its first QA, `QA:` is its note, copied to `units/U<n>/note.md`. |
| `U<n> commit` | QA passed | `references/execute.md` step 6. |
| `U<n> integrate` | worktree unit committed, not integrated | First look for a conflict on `U<n>`: a note `conflict-U<n>.md` in the item folder, and in `state.json` an extra unit `U<m>` titled `U<n> 충돌 해결` (its `units/U<m>/note.md` is that note); `ledger.md` shows when it was added. If `U<m>` is `COMMITTED`, run `KIT unit integrate <ID> U<n> --superseded-by U<m>`: a plain `unit integrate` would cherry-pick a change already on the branch. If `U<m>` is unfinished, finish it first. With no conflict note: `references/parallel.md` step 4. |
| `U<n> blocked — <reason>` | a person must decide | `references/blocked.md`: the reason and the last lines of `ledger.md` name the section. If the user has not decided, show the situation and stop. If they decided, write the decision into `ledger.md` and do what that section says. If the user decided to continue a parked unit (`ledger.md` shows `U<n> parked: <sha>` with no `unparked` after it), run `KIT unit unpark <ID> U<n>` first; otherwise leave it parked. While a unit is blocked or parked, `resume-info` never prints `report` or `close`: learn from `ledger.md` and whether `report.md` exists if the report was already written (`references/report.md`). |
| `report` | every unit done, no `report.md` | `references/execute.md` phase 5 if its integration evidence is missing, then `references/report.md`. |
| `close` | `report.md` exists | `references/report.md` steps 3–4: if the user has not chosen push / 다음 / 마무리 yet, show the summary and ask; otherwise do what they chose. |

### Interrupted implementer or fixer

A unit in `IMPLEMENTING` or `FIXING` keeps its changes in its work tree (the main work tree, or its worktree under `.geon-kit/worktrees/`): never reset, stash or delete them. Always dispatch the agent again, even when `impl.md` or `fix-<r>.md` exists: those files are also written when the agent returned `BLOCKED` or `NEEDS_USER`, or are left from an earlier run, so their presence does not mean the work finished. If `units/U<n>/brief.md` is missing, run `KIT unit brief <ID> U<n>`. Use the same brief and the usual prompt lines; for the implementer add the line `Note: an earlier run of this unit was interrupted; its changes are already in the work tree. Continue from them.`, and when `ledger.md` records an answer to an earlier question of this unit, add that `Answer: <the answer>` line again. Then handle the result as `references/execute.md` step 3 or step 7 says.

### Conflict unit before its cherry-pick

An extra unit for an integration conflict (title `U<k> 충돌 해결`) is `FIXING` from its `unit start`. Its fixer needs `U<k>`'s change in the main work tree with conflict markers. If the extra unit is in round 1, has no `fix-1.md`, and `git status --porcelain` of the main work tree shows no picked changes yet, run `git cherry-pick -n <commit>` there first, where `<commit>` is `U<k>`'s `commit` (named in `conflict-U<k>.md`, or `U<k>`'s record in `state.json`); see `references/blocked.md`, "Integration conflict", step 4.

## Old records

A discarded unit's earlier records are in `units/<U>/discarded-<k>/`, and fix reports from before a reset in `units/<U>/earlier-fixes-<k>/`. They are history for the report; the current run's records are the ones directly in `units/<U>/`.

Speak to the user in Korean, and write `ledger.md` lines in Korean. Then continue without stopping, as the `order` skill says.
