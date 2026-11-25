# A batch with several units — parallel execution

Use this for a batch line in `plan.md` with two or three units. Every unit of such a batch starts with `--worktree`: it gets its own worktree and its own temporary branch, made by the tool from the work branch's current HEAD. A shared work tree holds one unit at a time, because a unit's single commit must hold only that unit's change: `unit start` without `--worktree` refuses a second unit there with `W001-U1 (IMPLEMENTING) is in flight in this work tree`. Do not use the Agent tool's own worktree isolation: the tool's worktree is the one the brief names, and every agent of the unit must work in it.

## 1. Start every unit of the batch

For each unit `<U>` of the batch:

    KIT unit start <ID> <U> --worktree
    KIT unit brief <ID> <U>

`unit start` prints `location: <worktree path>` (under `<main work tree>/.geon-kit/worktrees/`); the brief's `## Where to work` names that directory and the unit's own branch, `geon-kit/<ID>-<U>`. The other refusals of `unit start` are in `references/execute.md` step 1.

## 2. Implement in parallel

Dispatch one `geon-kit:implementer` per unit, all in a single message (several Agent tool calls in the same reply), so that they run at the same time. Each prompt is the usual lines plus one line naming its worktree:

    KIT: <absolute KIT prefix>
    Item: <ID>
    Unit: <U>
    Brief: <brief path>
    Work only inside <worktree path>; never touch the main work tree or another unit's worktree.

## 3. Each unit on its own track

From here every unit follows `references/execute.md` steps 3 to 8 separately: submit, QA, verdict, fix, and commit. Run each `KIT unit …` command for a unit as written there; the tool knows the unit's worktree. Add the same "Work only inside <worktree path>" line to every QA and fixer prompt of that unit. You may dispatch the QA or fixer agents of different units in one message as well. A unit that becomes blocked does not stop the others; handle it through `references/blocked.md` once the rest of the batch has reached a commit or a stop.

`unit commit` commits in the unit's worktree, on its temporary branch.

## 4. Integrate one unit at a time

Take the committed units in the order of the batch line. For each:

    KIT unit integrate <ID> <U>

It checks that the main work tree (the work branch) is clean and holds no unit in flight, cherry-picks the unit's single commit onto the work branch, removes the worktree and the temporary branch, and prints `integrated: <sha>`. After each integration run the test check from the main work tree:

    KIT capture --check test --out <dir>/evidence/integrate-<U>-test.txt --cwd <main work tree>

(When the profile has no `check.test`, use `--check build` and `integrate-<U>-build.txt`.) It exits with the check's own code. Compare its failures with `<dir>/baseline/test.txt`. A failure outside the baseline is handled like an integration check failure (`references/execute.md`, phase 5): an extra unit with a note, the fixer, QA, and a `fix:` commit. The extra unit starts right away: `unit start` of an extra unit does not wait for earlier batches, because it repairs what they left. It works in the main work tree, so finish it (through `unit commit`) before you integrate the next unit: until then `unit integrate` refuses with `W001-U<m> (FIXING) is in flight in this work tree`.

`unit integrate` also refuses:

- Exit 1 `<U> was resolved by U<m>; pass --superseded-by U<m>`: an extra unit already carried `<U>`'s conflicted change onto the work branch: run `KIT unit integrate <ID> <U> --superseded-by U<m>`.
- Exit 3 `work branch tree is dirty`, `work branch … is not checked out`, `cherry-pick conflict for <U>` or `branch geon-kit/<ID>-<U> has moved from what <U> recorded`: go to `references/blocked.md` ("Integration conflict or dirty work branch"). A conflict becomes an extra unit: after its `unit start` you run `git cherry-pick -n <the unit's commit>` in the main work tree yourself, and the fixer resolves the conflict markers it leaves.

## 5. Next batch

The next batch starts only when every unit of this one is committed and integrated (`unit start` refuses otherwise with `… waits for batch n`).
