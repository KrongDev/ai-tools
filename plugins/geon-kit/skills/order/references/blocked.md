# Blocked — when a person has to decide

You come here when a `KIT` command exits with code 3, an agent returns `BLOCKED` or `NEEDS_USER`, or a stop condition from SKILL.md holds. Find the situation below and do what it says.

Common form of a stop: the unit is recorded as blocked first (if it is in flight and not yet `BLOCKED`, run `KIT unit block <ID> <U> --reason "<one line>"`), so that `resume-info` shows it. Then show the user, in Korean, what happened, the evidence (file paths and the lines that matter), and the choices, and end your turn. Write the user's decision into `ledger.md` with the reason before you act on it. Then return to the step you came from.

You never make an exception yourself. A failure outside the baseline passes only through a waiver the user granted.

## Three fix rounds used up

`KIT unit verdict … FAIL` printed `status: BLOCKED` and exited 3. Show the findings of the last `## Attempt` in `qa.md` and, for each of `fix-1.md` to `fix-3.md`, what was tried and why it did not hold. Offer these choices:

- Try again: `KIT unit unblock <ID> <U> --to FIXING --reset-rounds`, then dispatch the fixer with `Round: 1` (it writes `fix-1.md` anew) and continue with `references/execute.md` step 7.
- Put it aside: `KIT unit park <ID> <U>` stores the unit's changes and empties the work tree (it prints `parked: <sha>`; it works for a unit in the main work tree). Units of later batches cannot start while it is unfinished, so go on to the report with `결과: 일부 완료` or `결과: 중단`.
- Throw it away: `KIT unit discard <ID> <U> --yes` deletes the unit's changes and returns it to `TODO`; the user is asked to approve the command. Run it only after the user chose it.
- Change the design: see "The design is wrong" below.

## A required check cannot run, or a failure is environmental or pre-existing

QA returned `VERDICT: BLOCKED` (no runnable check, or a required check cannot run), or the fixer returned `NEEDS_USER` because a cause is `ENVIRONMENT`, `PRE_EXISTING` but not in the baseline, or `NOT_REPRODUCED` while a required check still fails. Show the evidence: the evidence file and the failing lines, and for a pre-existing claim the run that shows the failure without the change. Ask whether to allow it as an exception, for this unit or for the whole item.

- The user allows it: record their words as the reason,

      KIT waiver add <ID> --target "<the check or the test>" --reason "<the user's reason>" [--unit <U>]

  (the user is asked to approve the command; leave out `--unit` for the whole item). Then send the unit back to QA:
  - after QA's `BLOCKED`: `KIT unit unblock <ID> <U> --to IN_QA`, then QA with the next attempt number;
  - after the fixer's `NEEDS_USER`: `KIT unit unblock <ID> <U> --to FIXING`, then `KIT unit fixed <ID> <U>` (the fixer's `fix-<r>.md` of that round exists, and this records the current content for QA), then QA with the next attempt number.
- The user fixes the environment instead: after they say it is done, unblock the same way without a waiver.
- The user refuses: offer the choices of "Three fix rounds used up".

## The design is wrong

The fixer reported a `SPEC_GAP` where the design is wrong or contradicts itself, an agent showed that an acceptance criterion cannot hold, or you found it yourself. Stop. Show what contradicts what, with `file:line`. Tell the user that `design.md` is frozen by the approval and that changing it needs a new approval. If they agree on a change: edit `design.md`, `KIT design check <ID>`, show the changed units, and stop for approval again; on approval `KIT design approve <ID>`, then update `plan.md` and run `KIT plan check <ID>`. Committed units stay as they are (`design check` refuses to remove a unit that has started); the blocked unit is unblocked, discarded or kept as the user decides.

## The same mistake a third time

`KIT error recur …` printed `escalate: …` and exited 3. A guard sentence has failed to prevent this mistake twice. Show the entry (its number, title, the units where it occurred, and the guard). Ask whether the plugin itself (the skill and agent texts) should be changed, which is done in the plugin's own repository, not in this work. Then continue the unit as the user says, normally with `KIT unit fixed <ID> <U>` and QA.

## Integration conflict or dirty work branch

`KIT unit integrate <ID> <U>` exited 3.

- `work branch tree is dirty`: show `git status --porcelain` of the main work tree and ask. Something wrote into the main work tree while the unit ran in its worktree.
- `work branch … is not checked out`: ask the user to check out the work branch, or to allow you to.
- `cherry-pick conflict for <U>` (the tool already aborted the cherry-pick): resolve it in the work branch as an extra unit, without asking.
  1. Write a note file `<dir>/conflict-<U>.md` in Korean: the unit's commit (`KIT item summary <ID>` shows it), the files it changes (`git show --stat <commit>`), and the instruction for the fixer: in the brief's directory, run `git cherry-pick -n <commit>` to bring the change in without committing, resolve every conflict so that both the work branch's behaviour and the unit's acceptance criteria hold, and run the checks.
  2. `KIT unit add <ID> --title "<U> 충돌 해결" --note-file <note file>` prints `unit: U<m>`.
  3. `KIT unit start <ID> U<m>`, `KIT unit brief <ID> U<m>`, then dispatch `geon-kit:fixer` with `Round: 1` and the note file as `QA:`.
  4. `KIT unit fixed <ID> U<m>`, QA (attempt 1, and the usual fix loop), then `KIT unit commit <ID> U<m> -m "<message describing <U>'s behaviour>"`.
  5. `KIT unit integrate <ID> <U> --superseded-by U<m>`: it records that `U<m>` carried the unit onto the work branch and removes the unit's worktree.

## The implementer asks or is blocked

The implementer returned `STATUS: BLOCKED`; `impl.md` and `CONCERNS:` hold the question or the reason.

- You can answer from the request, the approved design, the plan or the code, without guessing: dispatch the implementer again with the same prompt plus one line `Answer: <the answer>`, and write the question and the answer into `ledger.md`. The unit is still `IMPLEMENTING`.
- The requirement splits, or the work needs a new dependency, a structural change, or something irreversible: `KIT unit block <ID> <U> --reason "<one line>"`, ask the user, and on the answer `KIT unit unblock <ID> <U> --to IMPLEMENTING` and dispatch the implementer again with the answer.
- No runnable check: the profile lacks it; ask the user to complete the profile (`references/prepare.md` step 1), then unblock the same way.

## Any other exit 3

Exit 3 from `item init` (dirty tree, protected branch, another card's branch) is handled in `references/prepare.md`. For anything else, show the message and the command that printed it, and ask.
