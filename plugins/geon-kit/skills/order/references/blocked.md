# Blocked — when a person has to decide

You come here when a `KIT` command exits with code 3 (not `KIT capture`, whose exit code is the check's own), an agent returns `BLOCKED` or `NEEDS_USER`, or a stop condition from SKILL.md holds. Find the situation below and do what it says.

Common form of a stop: the unit is recorded as blocked first (if it is in flight and not yet `BLOCKED`, run `KIT unit block <ID> <U> --reason "<one line>"`), so that `resume-info` shows it. Then show the user, in Korean, what happened, the evidence (file paths and the lines that matter), and the choices, and end your turn. Write the user's decision into `ledger.md` with the reason before you act on it.

Resuming: a `BLOCKED` unit accepts no `fixed`, `submit` or `verdict` until it is unblocked, so every section below ends with the exact `KIT unit unblock <ID> <U> --to <state>` that fits where the unit stopped, and the step of `references/execute.md` to continue from. These rules hold for every resume:

- A parked unit comes back first. If `ledger.md` shows the unit parked (`<U> parked: <sha>` with no `<U> unparked` after it), run `git status --porcelain` in the main work tree, then `KIT unit unpark <ID> <U>`, then the section's `unit unblock`, which refuses a parked unit (`<U> is parked; unpark it first`). `unit unpark` puts the change back only into a clean tree, because whatever the user did there while the unit was parked must not end up in the unit's commit: when `git status --porcelain` lists anything (or `unit unpark` exits 3 `working tree has uncommitted changes: …`), show the list, ask the user to commit or move those changes, and run it again.
- `unit unblock` and `unit unpark` exit 3 `W00n-U<k> (<status>) is in flight in this work tree` when another unit is in flight in the unit's work tree, which holds one unit at a time: finish that unit first, or ask the user which one goes on when both are blocked.
- Before you dispatch any agent for the unit again, run `KIT unit brief <ID> <U>` once more if the design was re-approved, an answer was recorded, or a guard was recorded or rewritten while it was blocked: the brief is a copy made when the command ran, and an agent would otherwise work against the old `## This unit`, `## Answers` or `## Guards`.
- Take QA's attempt number from `KIT resume-info <ID>` once the unit is `IN_QA` again: it prints `next: <U> qa (attempt n)`, the number `unit verdict` will look for in `qa.md` (one more than the verdicts recorded so far). Do not count it yourself.
- After a new turn or a compaction, `KIT resume-info <ID>` shows the unit as `next: <U> blocked — <reason>`; the reason and the last lines of `ledger.md` tell you which section below you are in.

You never make an exception yourself. A failure outside the baseline passes only through a waiver the user granted.

## Three fix rounds used up

`KIT unit verdict … FAIL` printed `status: BLOCKED` and exited 3. Show the findings of the last `## Attempt` in `qa.md` and, for each of `fix-1.md` to `fix-3.md`, what was tried and why it did not hold. Offer these choices:

- Try again: `KIT unit unblock <ID> <U> --to FIXING --reset-rounds`. It reopens the three-round limit, so the user is asked once more at a permission prompt that names the unit: run it only after the user chose this, and tell them the prompt will come. It sets the round count to 0 and moves `fix-1.md` to `fix-3.md` into `units/<U>/earlier-fixes-<k>/` (the ledger line names the folder), so that the new rounds cannot be confused with the old reports. Then follow `references/execute.md` step 7 with `Round: 1` and `QA: <unit dir>/qa.md` (its last `## Attempt` holds the findings to fix), and step 8: `unit fixed` accepts only the new `fix-1.md`. QA follows with the attempt number from `resume-info`.
- Put it aside: for a unit in the main work tree, `KIT unit park <ID> <U>` stores the unit's changes in a stash entry and empties the work tree, so that the user can use the tree (it prints `parked: <sha>`, and `ledger.md` gets `<U> parked: <sha>`). A worktree unit needs no parking, because its changes stay in its own worktree. The unit stays `BLOCKED`, and units of later batches cannot start while it is unfinished, so go on to the report with `결과: 일부 완료` or `결과: 중단`. A later resume brings it back by the first rule above.
- Throw it away: what `unit discard` deletes depends on the unit, so before the user decides, tell them exactly what goes and ask them to confirm that:
  - a parked unit: only the stored change (the stash entry `<sha>`) is dropped; the work tree is not touched, and whatever the user did there stays;
  - a unit in the main work tree that is not parked: every uncommitted change and every untracked file git does not ignore in the main work tree is deleted (`git reset --hard`, `git clean -fd`), whoever made it. Run `git status --porcelain` there and show the list: that is what goes;
  - a worktree unit: its worktree (`<main work tree>/.geon-kit/worktrees/<ID>-<U>`) and its branch `geon-kit/<ID>-<U>` are removed.

  The command also asks the user at a permission prompt that names the same things. It returns the unit to `TODO` and moves its old `impl.md`, `qa.md`, `fix-*.md` and `evidence/` into `units/<U>/discarded-<k>/` (the ledger line names the folder), so that a new run writes fresh records; the report reads the old ones there. The command depends on what the user wants next:
  - run it again: `KIT unit discard <ID> <U> --yes`. The unit starts only in a clean tree; after a parked unit was discarded, the main work tree may hold the user's own work, so run `git status --porcelain` and, if it lists anything, ask the user to commit or move it. Then start it as it was started before: a unit of a one-unit batch from `references/execute.md` step 1; a unit of a batch with several units with `KIT unit start <ID> <U> --worktree`, then `references/parallel.md` from step 1 for that unit (brief, implementer, QA attempt 1);
  - leave it: `KIT unit discard <ID> <U> --yes --leave`. The unit is marked as left by the user: `resume-info` skips it, so a later session does not start it again, and `unit start` refuses it unless `--again` is given. Units of later batches still cannot start. The report lists it as not done under `## 남은 이슈와 위험`; go on as for "Put it aside". If the user later wants it run after all: `KIT unit start <ID> <U> --again` (add `--worktree` for a unit of a batch with several units).
- Change the design: see "The design is wrong" below.

## A required check cannot run, or a failure is environmental or pre-existing

QA returned `VERDICT: BLOCKED` (no runnable check, or a required check cannot run), the fixer returned `NEEDS_USER` because a cause is `ENVIRONMENT`, `PRE_EXISTING` but not in the baseline, or `NOT_REPRODUCED` while a required check still fails, or the implementer returned `BLOCKED` because a check fails for a reason outside the unit. Show the evidence: the evidence file and the failing lines, and for a pre-existing claim the run that shows the failure without the change. Ask whether to allow it as an exception, for this unit or for the whole item.

- The user allows it: record their words as the reason,

      KIT waiver add <ID> --target "<the check or the test>" --reason "<the user's reason>" [--unit <U>]

  (the user is asked to approve the command; leave out `--unit` for the whole item). The brief only names `waivers.md`, so it is not stale. Then send the unit back:
  - after QA's `BLOCKED`: `KIT unit unblock <ID> <U> --to IN_QA`, then QA (`references/execute.md` step 5) with the same attempt number `n` that was blocked: the blocked QA wrote no `## Attempt n` section and no verdict was recorded, so `unit verdict` still looks for `## Attempt n`;
  - after the fixer's `NEEDS_USER`: `KIT unit unblock <ID> <U> --to FIXING`, then `KIT unit fixed <ID> <U>` (the fixer's `fix-<r>.md` of that round exists, and this records the current content for QA), then QA with the attempt number from `resume-info`, which is one more than the `FAIL` that led to the fix;
  - after the implementer's `BLOCKED`: `KIT unit unblock <ID> <U> --to IMPLEMENTING`. If `impl.md` says the code and the tests are complete and only that check could not pass, `KIT unit submit <ID> <U>` and QA (`references/execute.md` step 5); otherwise dispatch the implementer again (step 3).

  An extra unit whose fixer changed nothing (the failure did not come back) then ends with `unit commit` printing `commit: -`: it is finished without a commit of its own.
- The user fixes the environment instead: after they say it is done, unblock and continue exactly as above, without the waiver.
- The user refuses: offer "Put it aside", "Throw it away" or "Change the design" from "Three fix rounds used up". ("Try again" does not fit: the fixer already said it cannot clear this failure.)

## Check runs leave files that git does not ignore

You come here from one of three entries, with the unit already blocked (`references/execute.md` steps 5 and 7):

- QA returned `VERDICT: BLOCKED` with `REASON: check runs leave untracked files: <list>` (it wrote no Attempt section);
- `KIT unit verdict … PASS` exited 1 with `content changed since QA` or `work tree changed after submit`, and `git status --porcelain` in the unit's directory lists files that the checks wrote (`__pycache__/`, caches, build output) besides the unit's own changes;
- the fixer returned `STATUS: NEEDS_USER` because a finding is such check output. It classifies that finding `ENVIRONMENT`, but a waiver would leave the files in the tree, so this section covers it, not "A required check cannot run, or a failure is environmental or pre-existing".

Ignore rules are the user's decision, not a fix inside the unit: an ignore-file edit would be committed with the unit, and files left as they are would be committed with it too, because `unit commit` stages every file in the tree. Show the files and offer, the first one first:

- `.git/info/exclude`: patterns there ignore the files in this clone and in every worktree of it, with no commit. It is the file `info/exclude` in the folder `git rev-parse --git-common-dir` prints (in the main work tree, `.git/info/exclude`). When the user agrees, append the patterns there yourself; this is the one ignore file you edit, and only on the user's yes. It is the only way for a worktree unit (its worktree was branched before any new commit).
- A rule in a tracked file such as `.gitignore`, for a planned unit in the main work tree: only the user can make that commit, from their own terminal, because while the unit's changes are in the tree the commit gate refuses every commit you would run there. Write their commit (`git log -1 --format='%h %s'`) into `ledger.md`, so that a later resume can account for it.

Do not delete the files. When the user says it is done, run `git status --porcelain` in the unit's directory: only the unit's own changes may remain. Then record the unit's content again before QA instead of resuming with `--to IN_QA`, because `unit verdict … PASS` compares QA's fingerprint with the one recorded at `unit submit` or `unit fixed`, which still counted the files git now ignores (the implementer and the fixer run every check before those commands), and would refuse with `work tree changed after submit`:

- A planned unit: `KIT unit unblock <ID> <U> --to IMPLEMENTING`, then `KIT unit submit <ID> <U>` (it takes the unit from `IMPLEMENTING`, and its `impl.md` is still there, so no implementer runs), then QA (`references/execute.md` step 5) with the attempt number from `resume-info`.
- An extra unit (it has no `impl.md`, so `unit submit` refuses it): `KIT unit unblock <ID> <U> --to FIXING`, then `KIT resume-info <ID>`, whose `next: <U> fix (round r)` gives the round `<r>` (after the fixer's `NEEDS_USER` it is that same round, and the fixer rewrites its `fix-<r>.md`). Write a note `<unit dir>/recheck-<r>.md` in Korean with the finding: the user excluded the leftover check output (the files), so git now ignores it; re-run the checks and record the result. Dispatch the fixer (`references/execute.md` step 7) with `Round: <r>` and `QA: <the note>`, then step 8 (`KIT unit fixed <ID> <U>`, which records the fingerprint) and QA with the attempt number from `resume-info`.

After a refused PASS, `qa.md` already has a `## Attempt` section with that attempt number: it is stale. Dispatch QA anyway; it appends a new section, and `unit verdict` reads the newest one. The brief is not stale.

## The design is wrong

The fixer reported a `SPEC_GAP` where the design is wrong or contradicts itself, an agent showed that an acceptance criterion cannot hold, or you found it yourself. Stop (block the unit first if it is not `BLOCKED` yet). Show what contradicts what, with `file:line`. Tell the user that `design.md` is frozen by the approval and that changing it needs a new approval. If they agree on a change: edit `design.md`, `KIT design check <ID>`, show the changed units, and stop for approval again. The approval follows `references/design.md` ("The answer": an unconditional yes, the user's words into `ledger.md`, then `KIT design approve <ID>`); then update `plan.md` and run `KIT plan check <ID>`.

A unit that is already `COMMITTED` keeps its section as approved, because it was checked against those criteria: a change to its behaviour or criteria becomes a new unit, a new `### U<n>` section with the next number and its own batch line in `plan.md`. (`design check` refuses to remove a unit that has started.)

Then resume the blocked unit, always with a new brief, since its `## This unit` comes from the design: run `KIT unit brief <ID> <U>`, then by where it stopped:

- it stopped after three fix rounds: `KIT unit unblock <ID> <U> --to FIXING --reset-rounds` (the user approves it at the prompt) and continue as in "Try again" of "Three fix rounds used up";
- it stopped at the fixer's `NEEDS_USER` (a `fix-<r>.md` of that round exists): `KIT unit unblock <ID> <U> --to FIXING`, dispatch the fixer again with the same `Round: <r>` and `QA: <unit dir>/qa.md` (it rewrites `fix-<r>.md` against the new brief), handle it as in `references/execute.md` step 7, then step 8 (`unit fixed`) and QA with the attempt number from `resume-info`;
- it stopped at QA (QA returned `BLOCKED` because a criterion cannot hold): `KIT unit unblock <ID> <U> --to IN_QA`, then QA with the attempt number from `resume-info` (a `FAIL` then leads into the usual fix loop);
- it stopped in implementation (the implementer's question, or before submit): `KIT unit unblock <ID> <U> --to IMPLEMENTING`, dispatch the implementer again, and continue from `references/execute.md` step 3;
- the new design changes the unit so much that its present work does not fit: throw it away and run it again, as in "Three fix rounds used up".

If the user keeps the design as it is, offer the choices of "Three fix rounds used up" instead.

## The same mistake a third time

`KIT error recur …` printed `escalate: …` and exited 3. A guard sentence has failed to prevent this mistake twice. If the fixer reported other `AGENT_MISTAKE` findings in that round, record them first (`references/execute.md` step 7): the escalation does not cancel them. Show the entry (its number, title, the units where it occurred, and the guard). Ask whether the plugin itself (the skill and agent texts) should be changed, which is done in the plugin's own repository, not in this work. The recurrence and its rewritten guard are already recorded (the command saves them before it exits 3), and the unit was `FIXING` with the fixer's `fix-<r>.md` written when you blocked it. Then continue the unit as the user says, normally: `KIT unit unblock <ID> <U> --to FIXING`, `KIT unit brief <ID> <U>` (the guard changed), `KIT unit fixed <ID> <U>`, and QA with the attempt number from `resume-info`.

## Integration conflict or dirty work branch

`KIT unit integrate <ID> <U>` exited 3.

- `work branch tree is dirty`: show `git status --porcelain` of the main work tree and ask. Something wrote into the main work tree while the unit ran in its worktree.
- `W00n-U<k> (<status>) is in flight in this work tree`: a unit is open in the main work tree. If it is an extra unit of this item, finish it first (through its `unit commit`) and integrate afterwards, without asking; otherwise ask.
- `work branch … is not checked out`: ask the user to check out the work branch, or to allow you to.
- `branch geon-kit/<ID>-<U> has moved from what <U> recorded`: a commit was made on the unit's branch after its `unit commit` (for example an amend in its worktree), and integrating would lose it or carry a change QA never saw. Stop: show `git log --oneline -3 geon-kit/<ID>-<U>` and the commit `KIT item summary <ID>` shows for `<U>`, and ask. (`unit discard` of a worktree unit refuses the same way.)
- `cherry-pick conflict for <U>` (the tool already aborted the cherry-pick, so the main work tree is clean): resolve it on the work branch as an extra unit, without asking. No unit is blocked: `<U>` stays `COMMITTED` in its worktree until step 9. An extra unit does not wait for earlier batches, so it can start at once. Finish this sequence before you integrate any other unit, because `unit integrate` needs a clean main work tree with no unit in flight.
  1. Write a note file `<dir>/conflict-<U>.md` in Korean: `<U>`'s commit (`KIT item summary <ID>` shows it), the files it changes (`git show --stat <commit>`), `<U>`'s acceptance criteria copied word for word from `### <U>` in `design.md` (every `- AC-<n>:` line; the note becomes the whole `## This unit` of the extra unit's brief, and QA judges against the brief), and the task: the work tree already holds `<U>`'s change with conflict markers; resolve every conflict so that both the work branch's behaviour and `<U>`'s acceptance criteria hold, and run the checks.
  2. `KIT unit add <ID> --title "<U> 충돌 해결" --note-file <note file> --resolves <U>` prints `unit: U<m>`. `--resolves` records which unit's change it carries: once `U<m>` is committed, `resume-info` prints `next: <U> integrate --superseded-by U<m>`, and a plain `unit integrate <ID> <U>` refuses.
  3. `KIT unit start <ID> U<m>`: the unit goes straight to `FIXING` in the main work tree.
  4. In the main work tree, run `git cherry-pick -n <commit>` yourself. It brings `<U>`'s change into the tree without creating a commit and stops with `CONFLICT` lines; the conflicted files now hold the markers. You run it, not the fixer, because the fixer never stages or switches anything. Run no other git command on the tree: `unit commit` stages everything later.
  5. `KIT unit brief <ID> U<m>` (its `## This unit` is the note).
  6. Dispatch `geon-kit:fixer` with `Round: 1` and the note file as `QA:`; resolving the markers is its fix. Handle its result as in `references/execute.md` step 7.
  7. `KIT unit fixed <ID> U<m>`, then QA (attempt 1, and the usual fix loop).
  8. `KIT unit commit <ID> U<m> -m "<message>"`, with the whole message of `<U>`'s own commit, trailer lines included (`git log -1 --format=%B <commit>`), since this commit carries `<U>`'s change onto the work branch.
  9. `KIT unit integrate <ID> <U> --superseded-by U<m>`: it records that `U<m>` carried the unit onto the work branch, removes `<U>`'s worktree and prints `integrated: <sha>`.
  10. Run the test check as after any integration (`references/parallel.md` step 4), then integrate the next committed unit.

## The implementer asks or is blocked

The implementer returned `STATUS: BLOCKED`; `impl.md` and `CONCERNS:` hold the question or the reason. An answer reaches the agents only through the brief: `KIT unit answer` records it in `units/<U>/answers.md` (and a ledger line), and `KIT unit brief` puts every recorded answer under `## Answers`, which the implementer, QA and the fixer all read and follow like the rest of the brief.

- You can answer from the request, the approved design, the plan or the code, without guessing: `KIT unit answer <ID> <U> --question "<the question>" --answer "<the answer, and where it comes from>"` (it prints `answers: <n>`), then `KIT unit brief <ID> <U>`, then dispatch the implementer again with the same prompt. The unit is still `IMPLEMENTING`.
- The requirement splits, or the work needs a new dependency, a structural change, or something irreversible: `KIT unit block <ID> <U> --reason "<one line>"` and ask the user. On the answer: `KIT unit answer <ID> <U> --question "<the question>" --answer "<the user's answer, in their words>"`, `KIT unit unblock <ID> <U> --to IMPLEMENTING`, `KIT unit brief <ID> <U>`, dispatch the implementer again with the same prompt, and continue from `references/execute.md` step 3. If the answer changes the approved design, go to "The design is wrong" instead.
- No runnable check: the profile lacks it. Block the unit as above and ask the user to complete the profile (`references/prepare.md` step 1). Then `KIT unit unblock <ID> <U> --to IMPLEMENTING`, `KIT unit brief <ID> <U>` (the brief's `## Checks` comes from the profile, so the old one still lacks the check), dispatch the implementer again, and continue from `references/execute.md` step 3.
- A check fails for a reason outside the unit (the environment lacks a service or a tool, or the failure is there without the change but not in the baseline): block the unit as above and go to "A required check cannot run, or a failure is environmental or pre-existing".

## Any other exit 3

Exit 3 from `item init` is handled in `references/prepare.md` step 4, and the exits 3 of `unit start` and `unit commit` (a commit hook that changed the content after PASS, a tree off its branch, a design changed after approval) in `references/execute.md` steps 1 and 6. `cannot read <…>/state.json: …` means a record of the tool is damaged: show the path and the message and ask; never edit or delete `state.json` yourself. For anything else, show the message and the command that printed it, and ask.
