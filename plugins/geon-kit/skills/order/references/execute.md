# Phases 4 and 5 — Execute and integration check

Take the batches from `plan check` in order. A batch with one unit runs in the main work tree with the steps below. A batch with several units always follows `references/parallel.md`: every unit of it starts with `--worktree` and runs the same steps inside its own worktree, because a shared work tree holds one unit at a time. Go from unit to unit and from batch to batch without stopping: every step ends with the next command.

## One unit

Below, `<ID>` is the item, `<U>` the unit, `<dir>` the item folder, and `<unit dir>` is `<dir>/units/<U>/`.

### 1. Start

    KIT unit start <ID> <U>

It prints `location: <path>` (the directory the unit works in) and moves the unit to `IMPLEMENTING`. It refuses:

- Exit 1 `… waits for batch n`: an earlier unit is not finished: finish that one first.
- Exit 1 `<U> was left by the user; pass --again to run it`: the user decided to leave this unit (`ledger.md` says so). Do not start it; only when the user now asks to run it after all, use `KIT unit start <ID> <U> --again`.
- Exit 3 `W00n-U<k> (<status>) is in flight in this work tree`: another unit is still in flight in the main work tree. Its single commit must hold only its own change, so the tree takes no second unit: finish that unit first (through its `unit commit`, or `references/blocked.md` if it is blocked). If it belongs to another item, stop and ask.
- Exit 3 `work tree is on <branch>, not the work branch <work branch>`: the main work tree was switched to another branch. Stop: show `git status --porcelain` and ask the user before you switch back, because the other branch may hold their work.
- Exit 3 `working tree has uncommitted changes`: something else changed the tree. Stop: show `git status --porcelain` and ask.

### 2. Brief

    KIT unit brief <ID> <U>

It prints `brief: <path>`. That file is the unit's whole requirement; the agents read it. Its `## Answers` holds the answers recorded for this unit's questions (`unit answer`), and its `## Records` lists the paths of `impl.md`, `qa.md`, `fix-<n>.md`, `evidence/`, `baseline/` and `waivers.md`.

### 3. Implement

Dispatch `geon-kit:implementer` with the Agent tool. The prompt is these lines and nothing else:

    KIT: <absolute KIT prefix>
    Item: <ID>
    Unit: <U>
    Brief: <brief path>

It returns `STATUS: DONE|BLOCKED`, `IMPL:`, `TESTS:`, `CONCERNS:`.

- `STATUS: BLOCKED`: open `impl.md` and read the question or the reason, then go to `references/blocked.md` ("The implementer asks or is blocked").
- `STATUS: DONE`: open `impl.md`. Confirm it lists the changed files, the tests and the check runs, and read its `## 확인하지 못한 것`. Then go on.

### 4. Submit

    KIT unit submit <ID> <U>

It records the content fingerprint and moves the unit to `IN_QA`. Exit 1 `missing impl.md` means the implementer did not write its record: dispatch it again with the same prompt.

### 5. QA

Dispatch `geon-kit:qa`:

    KIT: <absolute KIT prefix>
    Item: <ID>
    Unit: <U>
    Attempt: <n>
    Brief: <brief path>

`<n>` is 1 for the first QA of the unit and one more for each later QA (`KIT resume-info <ID>` shows it as `next: <U> qa (attempt n)`). It returns `VERDICT: PASS|FAIL|BLOCKED`, `FINGERPRINT:`, `QA:`, `FINDINGS:`, and for `BLOCKED` a fifth line `REASON:`.

Open `qa.md` and read its last section, `## Attempt <n> — <date> — PASS|FAIL`. The verdict you act on is the one in that section's heading; it must match the returned line.

- `VERDICT: PASS`:

      KIT unit verdict <ID> <U> PASS --fingerprint <FINGERPRINT>

  It prints `status: PASSED`. Go to step 6. Exit 1 `content changed since QA` or `work tree changed after submit` means files changed after submission, most often check output that git does not ignore: run `git status --porcelain` in the unit's directory. If it lists files the checks wrote (`__pycache__/`, caches, build output) besides the unit's own changes, block the unit (`KIT unit block <ID> <U> --reason "check runs leave untracked files: <files>"`) and go to `references/blocked.md` ("Check runs leave files that git does not ignore"): it is a stop for the user, not a fix inside the unit, because ignore rules are outside the unit's scope. If it lists anything else, block the unit with the message and ask the user what changed the tree.
- `VERDICT: FAIL`:

      KIT unit verdict <ID> <U> FAIL

  It prints `status: FIXING` and `fix_round: <r>`: go to step 7. If it prints `status: BLOCKED` and exits 3, the unit used up its three fix rounds: go to `references/blocked.md`.
- `VERDICT: BLOCKED`: QA wrote no attempt section, so run no verdict. Run `KIT unit block <ID> <U> --reason "<REASON>"` and go to `references/blocked.md` (a `REASON:` that starts `check runs leave untracked files:` goes to "Check runs leave files that git does not ignore").

`unit verdict` exits 1 `qa.md Attempt <n> says FAIL` (or `PASS`) when the heading of the newest `## Attempt <n>` section states the other verdict: act on the heading, as above. When it says `neither PASS nor FAIL` or `both PASS and FAIL`, QA left the heading unfinished: dispatch QA again with the same attempt number; it appends a complete section, and the newest one counts.

### 6. Commit

Read the convention with `KIT profile get commit_convention` (Conventional Commits when it is empty). Write one message for this unit that describes the behaviour it adds or changes, for example `feat: 뺄셈 함수 subtract 추가`. The message never contains harness details: no `.geon-kit` path, no item or unit id, no verdict words such as QA, PASS or fingerprint. End it with the trailer lines your Claude Code settings ask for on commits (for example a `Co-Authored-By:` line), exactly as you would for any other commit, and with none when they ask for none.

    KIT unit commit <ID> <U> -m "<message>"

It stages exactly this unit's changes, commits them and prints `commit: <sha>`. The unit is now `COMMITTED`. An extra unit whose fix needed no change at all (the failure it was added for did not come back) prints `commit: -`: it is `COMMITTED` without a commit of its own, and it counts as finished. Other results:

- Exit 1 `content changed after PASS; submit again for QA`: the tree changed after the verdict. A planned unit: run `KIT unit submit <ID> <U>` and go back to step 5 with the next attempt number. An extra unit has no `impl.md`, so `unit submit` refuses it, and a `PASSED` unit reaches `FIXING` only through `BLOCKED`; its fixer looks at the change instead:
  1. `KIT unit block <ID> <U> --reason "content changed after PASS"`, then `KIT unit unblock <ID> <U> --to FIXING`.
  2. Take the round `<r>` from `KIT resume-info <ID>` (`next: <U> fix (round r)`) and write a note `<unit dir>/recheck-<r>.md` in Korean: the command you ran, its message and `git status --porcelain` of the main work tree, with the finding that the tree changed after QA's PASS; the task is to check the change against the brief, re-run the checks and record the result.
  3. Dispatch the fixer (step 7) with `Round: <r>` and `QA: <the note>`, then step 8 (`unit fixed`) and QA with the next attempt number, and `unit commit` again.
- Exit 1 `git commit: <message>`: a commit hook of the repository refused the commit (the message is the first line of its output). Nothing was committed; the unit is still `PASSED`, and its changes are now staged, which is fine (`unit commit` stages everything again). The hook's verdict is a finding like QA's, and the fixer resolves it:
  1. `KIT unit block <ID> <U> --reason "commit hook: <message>"`, then `KIT unit unblock <ID> <U> --to FIXING`.
  2. Take the round `<r>` from `KIT resume-info <ID>` (`next: <U> fix (round r)`) and write a note `<unit dir>/commit-hook-<r>.md` in Korean: the command you ran, the message, the hook file and the command it runs (read `.husky/pre-commit`, `.pre-commit-config.yaml`, `lefthook.yml` or `.git/hooks/pre-commit`), as the way to reproduce it.
  3. Dispatch the fixer (step 7) with `Round: <r>` and `QA: <the note>`, then step 8 and QA, and `unit commit` again. Write one `ledger.md` line naming the hook and the check it runs, so that the report can propose adding that check to the profile (`references/prepare.md` step 1), where QA runs it before the commit.
- Exit 3 `commit hooks changed the content after PASS: <files>`: the commit was made (`commit: <sha>`, then a `changed: <file>` line per file) and the unit is `COMMITTED`, but a commit hook rewrote those files after QA passed, so the commit holds content QA never saw. Stop: show the user the commit (`git show --stat <sha>`) and the changed files, say that QA did not see those changes, and ask whether to go on. Write their answer into `ledger.md`; the report names the files under `## 남은 이슈와 위험`. Until the profile runs that hook's check (`references/prepare.md` step 1), every unit commit can stop here again.
- Exit 3 `<U> work tree is not on branch <work branch>`, `<U> work tree is not the unit's own` or `<path> is not a work tree of this repository`: the unit's tree was switched to another branch or moved; nothing was committed. Stop: show `git branch --show-current` and `git status --porcelain` in that directory and ask the user to switch it back (or to let you). Then run `unit commit` again.
- Exit 3 `design.md changed after approval` or `design is not approved`: `design.md` was edited after its approval; nothing was committed. Finish the new approval first (`references/blocked.md`, "The design is wrong"), then run `unit commit` again.

Then start the next unit of the batch, or the next batch, in the same turn. After the last batch go to phase 5.

### 7. Fix

Dispatch `geon-kit:fixer`:

    KIT: <absolute KIT prefix>
    Item: <ID>
    Unit: <U>
    Round: <r>
    Brief: <brief path>
    QA: <unit dir>/qa.md

It returns `STATUS: FIXED|NEEDS_USER`, `FIX:`, `CAUSES:` (one classification per finding, for example `1=AGENT_MISTAKE, 2=SPEC_GAP`) and `ERRORLOG:`. Open `fix-<r>.md` and read every `## 발견 <k>` section.

First record every `AGENT_MISTAKE` finding in the ErrorLog, as described below, whatever the status: a mistake found in a round that ends `NEEDS_USER` is still a mistake that can recur. Then:

- `STATUS: NEEDS_USER`: run `KIT unit block <ID> <U> --reason "<one line from fix-<r>.md>"` and go to `references/blocked.md`. This covers an `ENVIRONMENT` cause, a `PRE_EXISTING` cause that is not in the baseline, a `NOT_REPRODUCED` finding with a check still failing, and a design that is wrong.
- `STATUS: FIXED`: handle the other findings by their classification, then step 8.

Handling by classification:

- `AGENT_MISTAKE`, with `- ErrorLog: new` followed by the fields the fixer proposes in the fix report (title, symptom, root cause, fix, guard, scope, keywords, in whatever layout it wrote them): record the entry yourself (the fixer never does). First look once more for an existing entry, since another unit may have recorded one since the fixer looked:

      KIT error find --keywords <a,b,c> [--error-text-file <evidence file>]

  It prints candidate lines (`E-<n>  score=…  <title>  [G-<n>: <guard>]`, or `[guard: none]`) or `(후보 없음)`. If a candidate has the same root cause, treat the finding as a recurrence of that entry (next bullet). Otherwise:

      KIT error new --item <ID> --unit <U> --stage implement|fix --title "<title>" --symptom "<symptom>" --cause "<cause>" --fix "<fix>" --guard "<guard>" --scope global|project --keywords <a,b,c> [--error-text-file <evidence file with the error text>]

  `--stage implement` when the mistake was in the implementer's work, `fix` when an earlier fix round made it. It prints `error: E-<n>` and `guard: G-<n>`. Exit 1 `guard is not checkable`: rewrite the guard as one concrete sentence an agent can check (what to do, before or after what) and run it again. When the item already added five guards, it prints `guard: none (cap reached for <ID>)`: the entry is recorded without a guard, so the mistake is still counted when it recurs; write the proposed guard into `ledger.md` so that the report can name it.
- `AGENT_MISTAKE`, with `- ErrorLog: E-<n>` (an existing entry): this is a recurrence.

      KIT error recur E-<n> --item <ID> --unit <U> --why "<why the existing guard did not prevent it>" --guard "<the rewritten guard>"

  It prints `count: <N>`. Exit 1 `guard is not checkable`: rewrite the guard as for `error new` and run it again. Note the recurrence for the report: `## 해결한 문제` lists it separately as a recurrence (재발) with the entry number. Exit 3 (with `escalate: …`) means the third occurrence: record the round's other `AGENT_MISTAKE` findings first, then go to `references/blocked.md`. Exit 1 `same unit: not a recurrence` means the entry was made in this very unit: nothing to record.
- `SPEC_GAP` that the fixer filled (a detail the design was silent on): write the choice and the reason into `ledger.md` and continue.
- `PRE_EXISTING` present in the baseline: nothing to do; QA excuses it.
- `ENVIRONMENT`, `PRE_EXISTING` not in the baseline, or `NOT_REPRODUCED` with `STATUS: FIXED`: nothing failed because of them; write one `ledger.md` line.

After you recorded a new or rewritten guard, run `KIT unit brief <ID> <U>` again, so that the next QA reads the brief with that guard.

### 8. Back to QA

    KIT unit fixed <ID> <U>

It requires `fix-<r>.md`, counts the round and moves the unit to `IN_QA`. Go back to step 5 with the next attempt number. QA runs from scratch every time.

## Phase 5 — Integration check

When every unit of every batch is `COMMITTED` (and, for worktree units, integrated), run the build and the tests once on the work branch, from the main work tree. For each of `check.build` and `check.test` that is set (`KIT profile get check.build`, `KIT profile get check.test`), with `<name>` `build` or `test`:

    KIT capture --check <name> --out <dir>/evidence/integration-<name>.txt --cwd <main work tree>

It reads the command from the profile, runs it whole, writes it as the first line of the file, prints the tail of the output and `EXIT_CODE=<n>`, and exits with the check's own code. Never type the check's command yourself: an unquoted `a && b` would record only its first part. Compare every failure with `<dir>/baseline/<name>.txt`: a failure that is also there (the same test or the same error) is pre-existing and stays in the report. Any other failure needs an integration fix, done as an extra unit without an implementer:

1. Write a note file, for example `<dir>/integration-<k>.md`, in Korean: which check failed, the failing tests or errors copied from the output, the evidence file, and which unit's commit most likely caused it.
2. `KIT unit add <ID> --title "<short Korean title>" --note-file <note file>` prints `unit: U<m>`.
3. `KIT unit start <ID> U<m>` (it goes straight to `FIXING`; an extra unit does not wait for earlier batches), then `KIT unit brief <ID> U<m>`. The extra unit holds the main work tree until it is committed: no other unit starts there and no worktree unit is integrated meanwhile (both refuse with `W001-U<m> (FIXING) is in flight in this work tree`).
4. Dispatch `geon-kit:fixer` with `Round: 1` and, as `QA:`, the note file (there is no QA attempt yet; the note is the finding). Handle its result as in step 7.
5. `KIT unit fixed <ID> U<m>`, then QA (step 5, attempt 1), then `KIT unit commit <ID> U<m> -m "fix: <…>"`. The message names the behaviour of the unit it repairs, for example `fix: 곱셈 함수 multiply가 음수에서 틀리던 문제 수정`, under the same rules as step 6: no harness paths, no item or unit ids, no verdict words. When the fixer changed nothing (the failure did not come back), `unit commit` prints `commit: -`: the extra unit is finished without a commit.
6. Run the integration check again.

Earlier commits are never rewritten; the fix is its own commit. When no failure outside the baseline remains, go to phase 6: open `references/report.md`.
