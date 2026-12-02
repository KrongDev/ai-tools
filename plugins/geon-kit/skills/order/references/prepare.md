# Phase 1 — Prepare

Goal: a complete profile, the right work branch, an initialized item, a recorded baseline, and a clean work tree. Do the steps in order.

## 1. Profile

Run `KIT profile check`.

- `profile: ok`: go on to step 2.
- Exit 3 (`profile missing` or `profile incomplete: …`): draft the profile.
  1. Look at the repository: build files (`package.json`, `pyproject.toml`, `setup.cfg`, `Makefile`, `build.gradle`, `pom.xml`, `go.mod`, `Cargo.toml` …), CI settings (`.github/workflows/`, `.gitlab-ci.yml` …), `git log -20 --format=%s` for the commit message style, and `git branch -a` for the branch naming style. Look also for commit hooks: `.husky/` (its `pre-commit` file), `.pre-commit-config.yaml`, `lefthook.yml`, an executable `.git/hooks/pre-commit` (not a `.sample`), and the `lint-staged` setting in `package.json` that such hooks often run. A commit hook runs when `unit commit` commits, after QA has passed; whatever it checks must already be a profile check, or QA passes a unit that the hook then refuses or rewrites.
  2. `profile check` has already created `.geon-kit/` in the main work tree (the first path `git worktree list` prints) and its `.gitignore` (one line, `*`), so the profile does not make the work tree dirty. Never write that `.gitignore` yourself: the write guard refuses it. Every `.geon-kit/` path below is in the main work tree, also when this session runs in a linked worktree, because that is where the tool looks.
  3. Write `.geon-kit/profile.md` from `${CLAUDE_PLUGIN_ROOT}/templates/profile.md`. Fill every key you found evidence for (`base_branch`, `protected_branches`, `branch_pattern`, `commit_convention`, the `check.*` commands, `conventions`); `check.build` or `check.test` is required. Put what the commit hooks run into `check.lint` (checks that only report) and `check.format` (formatters), each in the form that reports without rewriting files (for example `prettier --check .`, `eslint .` without `--fix`, `black --check .`): a check that rewrites files changes the tree QA fingerprints. Leave a key empty rather than guess.
  4. Show the user the filled keys and where each value came from, and stop for confirmation. When the user confirms (or corrects), apply the corrections and run `KIT profile check` again.

## 2. Clean tree

Run `git status --porcelain`. If it prints anything, stop: show the user the files and ask how to proceed (commit them themselves, stash them, or something else). Unit commits must contain only this work's changes, so you never stash, commit or delete someone else's changes on your own.

## 3. Branch

Read `git branch --show-current`, `KIT profile get base_branch`, `KIT profile get protected_branches` (comma-separated) and `KIT profile get branch_pattern`. Then exactly one of these applies:

1. The current branch is protected (or is the base branch, `main` or `master`): create the work branch by the profile's pattern, filling `{slug}` with a short lowercase English slug of the card title (for example `feature/w001-subtract-multiply`): `git checkout -b <name>`. If the pattern is empty or you cannot form a name, stop and ask for one.
2. The current branch is not protected: use it as this item's work branch as it is. If it was the work branch of any other card, `item init` in step 4 refuses it and case 3 applies.
3. The current branch is an earlier card's work branch, whatever that card's status (`item init` in step 4 says `branch <name> belongs to W00n (<status>)`, or you just finished that card and the user said "다음"): `git checkout <base_branch>` and create a new branch from it as in case 1. A closed card's branch may still carry its pull request, and this card's commits must not land there. Only when this card depends on the earlier card's changes that are not merged yet, branch from the earlier card's branch instead (still under a new name), and tell the user that you did so and why.
4. A branch cannot be created or switched to (the command fails), or `git branch --show-current` prints nothing (a detached HEAD): stop and ask.

Write the branch decision into `ledger.md` after step 4 (the item folder exists only then).

## 4. Initialize the item

Run `KIT item init <ID> --base-branch <base_branch>`. It prints:

    item: W001
    branch: feature/...
    dir: <main work tree>/.geon-kit/items/W001

Keep `dir:`: it is the item folder for every record. Then mark the card as in progress: `KIT item status <ID> IN_PROGRESS` (skip it if `item show` already says `IN_PROGRESS`).

`item init` refuses, without creating anything:

- Exit 1 `<ID> is already initialized`: an earlier run of this order stopped after `item init`. Do not initialize again: `dir:` is `<main work tree>/.geon-kit/items/<ID>`. Mark the card `IN_PROGRESS` as above if it is not, then go to step 5 if `<dir>/baseline/summary.json` does not exist; otherwise run `KIT resume-info <ID>` and continue from its `next:` lines.
- Exit 3 `working tree has uncommitted changes`: go back to step 2.
- Exit 3 `on protected branch: <name>`: step 3, case 1.
- Exit 3 `branch <name> belongs to W00n (<status>)`: step 3, case 3.
- Exit 3 `HEAD is detached`: step 3, case 4.
- Exit 3 `W00n-U<k> (<status>) is in flight in this work tree`: a unit of that item is still in flight in this work tree, and a shared work tree holds one unit at a time. Stop: tell the user, and that it is finished first (`/geon-kit:resume W00n`).
- Exit 3 `<ID> belongs to <path>`, `<ID> is DONE` or `<ID> is DROPPED`: see SKILL.md "Choosing the card"; stop and tell the user.

## 5. Baseline

Run `KIT baseline run <ID>`. It runs every profile check once at the starting commit and prints one line such as `baseline: test=1` (exit code per check; `baseline: reused from W00n` when an earlier item already has a baseline of the same commit). The outputs are in `<dir>/baseline/<name>.txt`.

For every check whose exit code is not 0, tell the user in one Korean line which check already fails and which tests or errors fail in its output, for example: `기준선: test 검사가 시작 시점부터 실패합니다 — test_known_broken (baseline/test.txt).` These failures are pre-existing: QA does not hold them against any unit, and the report lists them under `## 남은 이슈와 위험`. Do not fix them; they are outside the order. Do not stop for them.

If a check could not run at all (its output shows the command was not found, or the tool exited 127), there is no means of verification: stop and ask.

## 6. Clean tree again

Run `git status --porcelain` once more. Check runs can leave files that git does not ignore (`__pycache__/`, caches, build output); such files change the content fingerprint, so `unit verdict … PASS` would refuse, and `unit commit` stages every file in the tree, so they would be committed with a unit. If anything is listed, stop: show the files and offer the user two ways to ignore them, the first one first:

- `.git/info/exclude`: patterns there ignore the files in this clone and in every worktree of it, with no commit. It is the file `info/exclude` in the folder `git rev-parse --git-common-dir` prints (in the main work tree, `.git/info/exclude`). When the user agrees, append the patterns there yourself; this is the one ignore file you edit, and only on the user's yes.
- A rule in a tracked file such as `.gitignore`: the user edits and commits it themselves; you commit nothing outside `unit commit`. Write their commit (`git log -1 --format='%h %s'`) into `ledger.md`, so that a later resume can account for it, and run `KIT baseline run <ID>` again, so that the baseline is taken at the commit the units will start from.

Do not delete the files. When the user says it is done, repeat this step. When `git status --porcelain` prints nothing, go on.

When the tree is clean, go to phase 2: open `references/design.md`.
