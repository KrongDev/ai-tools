# Blocked — when a person has to decide

You come here when a `KIT` command exits with code 3, an agent returns `BLOCKED` or `NEEDS_USER`, or a stop condition from SKILL.md holds. Find the situation below and do what it says.

Common form of a stop: the unit is recorded as blocked first (if it is in flight and not yet `BLOCKED`, run `KIT unit block <ID> <U> --reason "<one line>"`), so that `resume-info` shows it. Then show the user, in Korean, what happened, the evidence (file paths and the lines that matter), and the choices, and end your turn. Write the user's decision into `ledger.md` with the reason before you act on it.

Resuming: a `BLOCKED` unit accepts no `fixed`, `submit` or `verdict` until it is unblocked, so every section below ends with the exact `KIT unit unblock <ID> <U> --to <state>` that fits where the unit stopped, and the step of `references/execute.md` to continue from. Three rules hold for every resume:

- Before you dispatch any agent for the unit again, run `KIT unit brief <ID> <U>` once more if the design was re-approved or a guard was recorded or rewritten while it was blocked: the brief is a copy made when the command ran, and an agent would otherwise work against the old `## This unit` or `## Guards`.
- Take QA's attempt number from `KIT resume-info <ID>` once the unit is `IN_QA` again: it prints `next: <U> qa (attempt n)`, the number `unit verdict` will look for in `qa.md` (one more than the verdicts recorded so far). Do not count it yourself.
- After a new turn or a compaction, `KIT resume-info <ID>` shows the unit as `next: <U> blocked — <reason>`; the reason and the last lines of `ledger.md` tell you which section below you are in.

You never make an exception yourself. A failure outside the baseline passes only through a waiver the user granted.

## Three fix rounds used up

`KIT unit verdict … FAIL` printed `status: BLOCKED` and exited 3. Show the findings of the last `## Attempt` in `qa.md` and, for each of `fix-1.md` to `fix-3.md`, what was tried and why it did not hold. Offer these choices:

- Try again: `KIT unit unblock <ID> <U> --to FIXING --reset-rounds`. It sets the round count to 0 and moves `fix-1.md` to `fix-3.md` into `units/<U>/earlier-fixes-<k>/` (the ledger line names the folder), so that the new rounds cannot be confused with the old reports. Then follow `references/execute.md` step 7 with `Round: 1` and `QA: <unit dir>/qa.md` (its last `## Attempt` holds the findings to fix), and step 8: `unit fixed` accepts only the new `fix-1.md`. QA follows with the attempt number from `resume-info`.
- Put it aside: for a unit in the main work tree, `KIT unit park <ID> <U>` stores the unit's changes and empties the work tree (it prints `parked: <sha>`). A worktree unit needs no parking, because its changes stay in its own worktree. The unit stays `BLOCKED`, and units of later batches cannot start while it is unfinished, so go on to the report with `결과: 일부 완료` or `결과: 중단`.
- Throw it away: `KIT unit discard <ID> <U> --yes` deletes the unit's changes and returns it to `TODO`; the user is asked to approve the command. Run it only after the user chose it. Then do what the user chose with it:
  - run it again: its old `impl.md`, `qa.md` and `fix-*.md` are still in `units/<U>/`, and the tool would accept them as the new run's records, so first move them into a new folder `units/<U>/discarded-<k>/` (`mkdir` and `mv`; `<k>` is the first unused number). Then start from `references/execute.md` step 1 (`unit start`, a new brief, the implementer, QA attempt 1);
  - leave it: write it into `ledger.md`; the report lists the unit as not done under `## 남은 이슈와 위험`, and units of later batches cannot start, so go on as for "Put it aside".
- Change the design: see "The design is wrong" below.

## A required check cannot run, or a failure is environmental or pre-existing

QA returned `VERDICT: BLOCKED` (no runnable check, or a required check cannot run), or the fixer returned `NEEDS_USER` because a cause is `ENVIRONMENT`, `PRE_EXISTING` but not in the baseline, or `NOT_REPRODUCED` while a required check still fails. Show the evidence: the evidence file and the failing lines, and for a pre-existing claim the run that shows the failure without the change. Ask whether to allow it as an exception, for this unit or for the whole item.

- The user allows it: record their words as the reason,

      KIT waiver add <ID> --target "<the check or the test>" --reason "<the user's reason>" [--unit <U>]

  (the user is asked to approve the command; leave out `--unit` for the whole item). The brief only names `waivers.md`, so it is not stale. Then send the unit back to QA:
  - after QA's `BLOCKED`: `KIT unit unblock <ID> <U> --to IN_QA`, then QA (`references/execute.md` step 5) with the same attempt number `n` that was blocked: the blocked QA wrote no `## Attempt n` section and no verdict was recorded, so `unit verdict` still looks for `## Attempt n`;
  - after the fixer's `NEEDS_USER`: `KIT unit unblock <ID> <U> --to FIXING`, then `KIT unit fixed <ID> <U>` (the fixer's `fix-<r>.md` of that round exists, and this records the current content for QA), then QA with the attempt number from `resume-info`, which is one more than the `FAIL` that led to the fix.
- The user fixes the environment instead: after they say it is done, unblock and continue exactly as above, without the waiver.
- The user refuses: offer "Put it aside", "Throw it away" or "Change the design" from "Three fix rounds used up". ("Try again" does not fit: the fixer already said it cannot clear this failure.)

## Check runs leave files that git does not ignore

`KIT unit verdict … PASS` exited 1 with `content changed since QA` or `work tree changed after submit`, and `git status --porcelain` in the unit's directory lists files that the checks wrote (`__pycache__/`, caches, build output) besides the unit's own changes. Adding ignore rules is outside the unit's scope (a unit commit would carry the ignore-file edit), so this is the user's decision, not a fix inside the unit. The unit is `IN_QA`: block it, show the files, and ask the user to add ignore rules for them (they may also tell you another way, such as `.git/info/exclude`). Do not delete the files and do not edit an ignore file unless the user asks you to.

When the user says it is handled (the ignore change committed, or done their way), run `git status --porcelain` in the unit's directory: only the unit's own changes may remain. Then the content differs from what was submitted, so submit it again: `KIT unit unblock <ID> <U> --to IMPLEMENTING`, `KIT unit submit <ID> <U>` (it records the new fingerprint; `impl.md` exists), and QA (`references/execute.md` step 5) with the attempt number from `resume-info`. The brief is not stale.

## The design is wrong

The fixer reported a `SPEC_GAP` where the design is wrong or contradicts itself, an agent showed that an acceptance criterion cannot hold, or you found it yourself. Stop (block the unit first if it is not `BLOCKED` yet). Show what contradicts what, with `file:line`. Tell the user that `design.md` is frozen by the approval and that changing it needs a new approval. If they agree on a change: edit `design.md`, `KIT design check <ID>`, show the changed units, and stop for approval again; on approval `KIT design approve <ID>`, then update `plan.md` and run `KIT plan check <ID>`. Committed units stay as they are (`design check` refuses to remove a unit that has started).

Then resume the blocked unit, always with a new brief, since its `## This unit` comes from the design: run `KIT unit brief <ID> <U>`, then by where it stopped:

- it stopped after three fix rounds: `KIT unit unblock <ID> <U> --to FIXING --reset-rounds` and continue as in "Try again" of "Three fix rounds used up";
- it stopped at the fixer's `NEEDS_USER` (a `fix-<r>.md` of that round exists): `KIT unit unblock <ID> <U> --to FIXING`, dispatch the fixer again with the same `Round: <r>` and `QA: <unit dir>/qa.md` (it rewrites `fix-<r>.md` against the new brief), handle it as in `references/execute.md` step 7, then step 8 (`unit fixed`) and QA with the attempt number from `resume-info`;
- it stopped at QA (QA returned `BLOCKED` because a criterion cannot hold): `KIT unit unblock <ID> <U> --to IN_QA`, then QA with the attempt number from `resume-info` (a `FAIL` then leads into the usual fix loop);
- it stopped in implementation (the implementer's question, or before submit): `KIT unit unblock <ID> <U> --to IMPLEMENTING`, dispatch the implementer again, and continue from `references/execute.md` step 3;
- the new design changes the unit so much that its present work does not fit: throw it away and run it again, as in "Three fix rounds used up".

If the user keeps the design as it is, offer the choices of "Three fix rounds used up" instead.

## The same mistake a third time

`KIT error recur …` printed `escalate: …` and exited 3. A guard sentence has failed to prevent this mistake twice. Show the entry (its number, title, the units where it occurred, and the guard). Ask whether the plugin itself (the skill and agent texts) should be changed, which is done in the plugin's own repository, not in this work. The recurrence and its rewritten guard are already recorded (the command saves them before it exits 3), and the unit was `FIXING` with the fixer's `fix-<r>.md` written when you blocked it. Then continue the unit as the user says, normally: `KIT unit unblock <ID> <U> --to FIXING`, `KIT unit brief <ID> <U>` (the guard changed), `KIT unit fixed <ID> <U>`, and QA with the attempt number from `resume-info`.

## Integration conflict or dirty work branch

`KIT unit integrate <ID> <U>` exited 3.

- `work branch tree is dirty`: show `git status --porcelain` of the main work tree and ask. Something wrote into the main work tree while the unit ran in its worktree.
- `work branch … is not checked out`: ask the user to check out the work branch, or to allow you to.
- `cherry-pick conflict for <U>` (the tool already aborted the cherry-pick, so the main work tree is clean): resolve it on the work branch as an extra unit, without asking. No unit is blocked: `<U>` stays `COMMITTED` in its worktree until step 9. An extra unit does not wait for earlier batches, so it can start at once. Finish this sequence before you integrate any other unit, because `unit integrate` needs a clean main work tree.
  1. Write a note file `<dir>/conflict-<U>.md` in Korean: `<U>`'s commit (`KIT item summary <ID>` shows it), the files it changes (`git show --stat <commit>`), that `<U>`'s acceptance criteria are those of `### <U>` in `design.md`, and the task: the work tree already holds `<U>`'s change with conflict markers; resolve every conflict so that both the work branch's behaviour and `<U>`'s acceptance criteria hold, and run the checks.
  2. `KIT unit add <ID> --title "<U> 충돌 해결" --note-file <note file>` prints `unit: U<m>`.
  3. `KIT unit start <ID> U<m>`: the unit goes straight to `FIXING` in the main work tree.
  4. In the main work tree, run `git cherry-pick -n <commit>` yourself. It brings `<U>`'s change into the tree without creating a commit and stops with `CONFLICT` lines; the conflicted files now hold the markers. You run it, not the fixer, because the fixer never stages or switches anything. Run no other git command on the tree: `unit commit` stages everything later.
  5. `KIT unit brief <ID> U<m>` (its `## This unit` is the note).
  6. Dispatch `geon-kit:fixer` with `Round: 1` and the note file as `QA:`; resolving the markers is its fix. Handle its result as in `references/execute.md` step 7.
  7. `KIT unit fixed <ID> U<m>`, then QA (attempt 1, and the usual fix loop).
  8. `KIT unit commit <ID> U<m> -m "<message>"`, with the message of `<U>`'s own commit (`git log -1 --format=%s <commit>`), since this commit carries `<U>`'s change onto the work branch.
  9. `KIT unit integrate <ID> <U> --superseded-by U<m>`: it records that `U<m>` carried the unit onto the work branch, removes `<U>`'s worktree and prints `integrated: <sha>`.
  10. Run the test check as after any integration (`references/parallel.md` step 4), then integrate the next committed unit.

## The implementer asks or is blocked

The implementer returned `STATUS: BLOCKED`; `impl.md` and `CONCERNS:` hold the question or the reason.

- You can answer from the request, the approved design, the plan or the code, without guessing: dispatch the implementer again with the same prompt plus one line `Answer: <the answer>`, and write the question and the answer into `ledger.md`. The unit is still `IMPLEMENTING`.
- The requirement splits, or the work needs a new dependency, a structural change, or something irreversible: `KIT unit block <ID> <U> --reason "<one line>"` and ask the user. On the answer, `KIT unit unblock <ID> <U> --to IMPLEMENTING`, dispatch the implementer again with the same prompt plus the `Answer:` line, and continue from `references/execute.md` step 3. If the answer changes the approved design, go to "The design is wrong" instead.
- No runnable check: the profile lacks it. Block the unit as above and ask the user to complete the profile (`references/prepare.md` step 1). Then `KIT unit unblock <ID> <U> --to IMPLEMENTING`, `KIT unit brief <ID> <U>` (the brief's `## Checks` comes from the profile, so the old one still lacks the check), dispatch the implementer again, and continue from `references/execute.md` step 3.

## Any other exit 3

Exit 3 from `item init` (dirty tree, protected branch, another card's branch) is handled in `references/prepare.md`. For anything else, show the message and the command that printed it, and ask.
