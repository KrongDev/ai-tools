# Phase 1 — Prepare

Goal: a complete profile, the right work branch, an initialized item, a recorded baseline, and a clean work tree. Do the steps in order.

## 1. Profile

Run `KIT profile check`.

- `profile: ok`: go on to step 2.
- Exit 3 (`profile missing` or `profile incomplete: …`): draft the profile.
  1. Look at the repository: build files (`package.json`, `pyproject.toml`, `setup.cfg`, `Makefile`, `build.gradle`, `pom.xml`, `go.mod`, `Cargo.toml` …), CI settings (`.github/workflows/`, `.gitlab-ci.yml` …), `git log -20 --format=%s` for the commit message style, and `git branch -a` for the branch naming style.
  2. If `<repo>/.geon-kit/.gitignore` does not exist, create it with exactly one line, `*`, before writing anything else there. Without it the profile would make the work tree dirty.
  3. Write `<repo>/.geon-kit/profile.md` from `${CLAUDE_PLUGIN_ROOT}/templates/profile.md`. Fill every key you found evidence for (`base_branch`, `protected_branches`, `branch_pattern`, `commit_convention`, the `check.*` commands, `conventions`); `check.build` or `check.test` is required. Leave a key empty rather than guess.
  4. Show the user the filled keys and where each value came from, and stop for confirmation. When the user confirms (or corrects), apply the corrections and run `KIT profile check` again.

## 2. Clean tree

Run `git status --porcelain`. If it prints anything, stop: show the user the files and ask how to proceed (commit them themselves, stash them, or something else). Unit commits must contain only this work's changes, so you never stash, commit or delete someone else's changes on your own.

## 3. Branch

Read `git branch --show-current`, `KIT profile get base_branch`, `KIT profile get protected_branches` (comma-separated) and `KIT profile get branch_pattern`. Then exactly one of these applies:

1. The current branch is protected (or is the base branch): create the work branch by the profile's pattern, filling `{slug}` with a short lowercase English slug of the card title (for example `feature/w001-subtract-multiply`): `git checkout -b <name>`. If the pattern is empty or you cannot form a name, stop and ask for one.
2. The current branch is not protected and belongs to no other open card: use it as this item's work branch as it is.
3. The current branch belongs to an earlier card (`item init` in step 4 says `branch … belongs to W00n`, or you just finished that card and the user said "다음"): `git checkout <base_branch>` and create a new branch from it as in case 1. Only when this card depends on the earlier card's changes that are not merged yet, branch from the earlier card's branch instead, and tell the user that you did so and why.
4. A branch cannot be created or switched to (the command fails): stop and ask.

Write the branch decision into `ledger.md` after step 4 (the item folder exists only then).

## 4. Initialize the item

Run `KIT item init <ID> --base-branch <base_branch>`. It prints:

    item: W001
    branch: feature/...
    dir: <repo>/.geon-kit/items/W001

Keep `dir:`: it is the item folder for every record. Exit 3 means a dirty tree, a protected branch, or a branch of another open card: go back to step 2 or 3 and handle it there (stop and ask when the step says so).

Then mark the card as in progress: `KIT item status <ID> IN_PROGRESS` (skip it if `item show` already says `IN_PROGRESS`).

## 5. Baseline

Run `KIT baseline run <ID>`. It runs every profile check once at the starting commit and prints one line such as `baseline: test=1` (exit code per check; `baseline: reused from W00n` when an earlier item already has a baseline of the same commit). The outputs are in `<dir>/baseline/<name>.txt`.

For every check whose exit code is not 0, tell the user in one Korean line which check already fails and which tests or errors fail in its output, for example: `기준선: test 검사가 시작 시점부터 실패합니다 — test_known_broken (baseline/test.txt).` These failures are pre-existing: QA does not hold them against any unit, and the report lists them under `## 남은 이슈와 위험`. Do not fix them; they are outside the order. Do not stop for them.

If a check could not run at all (its output shows the command was not found, or the tool exited 127), there is no means of verification: stop and ask.

## 6. Clean tree again

Run `git status --porcelain` once more. Check runs can leave files that git does not ignore (`__pycache__/`, caches, build output); such files change the content fingerprint, and then `unit verdict … PASS` refuses. If anything is listed, stop: show the files and ask the user to add ignore rules for them. Do not delete them and do not edit an ignore file unless the user asks you to.

When the user has added the rules and that change is committed (or the user tells you how to handle it instead), run `KIT baseline run <ID>` again, so that the baseline is taken at the commit the units will start from, and repeat this step. When `git status --porcelain` prints nothing, go on.

When the tree is clean, go to phase 2: open `references/design.md`.
