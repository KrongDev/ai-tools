from __future__ import annotations

import subprocess
from pathlib import Path
from typing import Optional

from . import GeonKitError, gitutil, paths, state

BASE_FIELDS = ("location", "worktree", "branch", "start_sha", "submitted_fp", "qa_fp",
               "qa_attempts", "fix_rounds", "commit", "integrated", "parked", "block_reason")
# A discarded unit is TODO again; these records of its old run must not satisfy
# the next `unit submit` or `unit verdict`. brief.md and note.md stay in place.
DISCARDED_RECORDS = ("impl.md", "qa.md", "fix-*.md", "earlier-fixes-*", "evidence")


def _run(args: list, cwd: Path) -> "subprocess.CompletedProcess":
    try:
        return subprocess.run(["git", *args], cwd=str(cwd), capture_output=True,
                              text=True, encoding="utf-8")
    except (OSError, NotADirectoryError) as exc:
        raise GeonKitError("cannot run git: %s" % exc)


def _first_line(done) -> str:
    text = (done.stderr.strip() or done.stdout.strip() or "failed")
    return text.splitlines()[0]


def branch_name(item_id: str, unit_id: str) -> str:
    return "geon-kit/%s-%s" % (item_id, unit_id)


def worktree_path(main_root: Path, item_id: str, unit_id: str) -> Path:
    return main_root / ".geon-kit" / "worktrees" / ("%s-%s" % (item_id, unit_id))


# ---- the gate ----

def blocking_unit(toplevel: Path) -> Optional[tuple]:
    """(item, unit, status) of a unit that must finish before this work tree may commit."""
    try:
        top = Path(toplevel).resolve()
        space = paths.project_space(top)
        for state_file in sorted(space.glob("items/*/state.json")):
            try:
                data = state.load(state_file.parent)
                for unit_id, unit in data["units"].items():
                    location = unit.get("location")
                    if not location or Path(location).resolve() != top:
                        continue
                    status = unit["status"]
                    if status in state.IN_FLIGHT:
                        return (data["id"], unit_id, status)
                    if (status == "BLOCKED" and not unit.get("parked")
                            and not gitutil.is_clean(top)):
                        return (data["id"], unit_id, status)
            except Exception:
                continue
    except Exception:
        return None
    return None


# ---- safety checks for destructive commands ----

def _same_repo(location: Path, main_root: Path) -> None:
    try:
        ok = (location.is_dir() and gitutil.toplevel(location).resolve() == location.resolve()
              and paths.repo_main_root(location) == main_root)
    except GeonKitError:
        ok = False
    if not ok:
        raise GeonKitError("%s is not a work tree of this repository" % location)


def _own_location(data: dict, record: dict, main_root: Path, item_id: str, unit_id: str) -> Path:
    """The unit's recorded work tree, verified safe to modify destructively."""
    if not record["location"]:
        raise GeonKitError("%s has not started" % unit_id)
    location = Path(record["location"])
    _same_repo(location, main_root)
    here = gitutil.current_branch(location)
    if record["worktree"]:
        own = branch_name(item_id, unit_id)
        if (record["branch"] != own or here != own
                or location.resolve() != worktree_path(main_root, item_id, unit_id).resolve()):
            raise GeonKitError("%s work tree is not the unit's own" % unit_id)
    elif here != data["branch"]:
        raise GeonKitError("%s work tree is not on branch %s" % (unit_id, data["branch"]))
    return location


def _remove_worktree(main_root: Path, location: Path, branch: str) -> None:
    for args in (["worktree", "remove", "--force", str(location)], ["branch", "-D", branch]):
        done = _run(args, main_root)
        if done.returncode != 0:
            raise GeonKitError("git %s: %s" % (args[0], _first_line(done)))


# ---- commands ----

def new_worktree(main_root: Path, data: dict, item_id: str, unit_id: str) -> Path:
    path = worktree_path(main_root, item_id, unit_id)
    branch = branch_name(item_id, unit_id)
    if path.exists():
        raise GeonKitError("worktree already exists: %s" % path)
    if _run(["rev-parse", "--verify", "-q", "refs/heads/" + branch], main_root).returncode == 0:
        raise GeonKitError("branch already exists: %s" % branch)
    done = _run(["worktree", "add", "-b", branch, str(path), data["branch"]], main_root)
    if done.returncode != 0:
        raise GeonKitError("git worktree: %s" % _first_line(done))
    return path


def commit(args) -> int:
    folder = state.find_item_dir(args.repo, args.id)
    with state.locked(folder):
        data = state.load(folder)
        record = state.unit_record(data, args.unit)
        if record["status"] != "PASSED":
            raise GeonKitError("%s is %s, not PASSED" % (args.unit, record["status"]))
        where = state._located(record, args.unit)
        if gitutil.fingerprint(where) != record["qa_fp"]:
            raise GeonKitError("content changed after PASS; submit again for QA")
        if gitutil.is_clean(where):
            raise GeonKitError("nothing to commit")
        for git_args in (["add", "-A"], ["commit", "-q", "-m", args.message]):
            done = _run(git_args, where)
            if done.returncode != 0:
                raise GeonKitError("git %s: %s" % (git_args[0], _first_line(done)))
        sha = gitutil.head_sha(where)
        state.apply_transition(folder, data, args.unit, "COMMITTED", commit=sha)
    print("commit: %s" % sha)
    return 0


def _worktree_holding(branch: str, cwd: Path) -> Optional[Path]:
    out = _run(["worktree", "list", "--porcelain"], cwd).stdout
    current = None
    for line in out.splitlines():
        if line.startswith("worktree "):
            current = Path(line[len("worktree "):])
        elif line == "branch refs/heads/" + branch and current is not None:
            return current
    return None


def integrate(args) -> int:
    folder = state.find_item_dir(args.repo, args.id)
    main_root = paths.repo_main_root(args.repo)
    with state.locked(folder):
        data = state.load(folder)
        record = state.unit_record(data, args.unit)
        if not (record["worktree"] and record["status"] == "COMMITTED"
                and not record["integrated"]):
            raise GeonKitError("%s is not a committed worktree unit" % args.unit)
        location = _own_location(data, record, main_root, args.id, args.unit)
        if args.superseded_by:
            if args.superseded_by == args.unit:
                raise GeonKitError("%s cannot supersede itself" % args.unit)
            other = state.unit_record(data, args.superseded_by)
            if other["status"] != "COMMITTED" or not other["commit"]:
                raise GeonKitError("%s is not committed" % args.superseded_by)
            result = other["integrated"] if other["worktree"] else other["commit"]
            if not result or _run(["merge-base", "--is-ancestor", result, data["branch"]],
                                  main_root).returncode != 0:
                raise GeonKitError("%s's commit is not on the work branch" % args.superseded_by)
        else:
            target = _worktree_holding(data["branch"], main_root)
            if target is None:
                raise GeonKitError("work branch %s is not checked out" % data["branch"], 3)
            if not gitutil.is_clean(target):
                raise GeonKitError("work branch tree is dirty", 3)
            done = _run(["cherry-pick", record["commit"]], target)
            if done.returncode != 0:
                _run(["cherry-pick", "--abort"], target)
                raise GeonKitError("cherry-pick conflict for %s" % args.unit, 3)
            result = gitutil.head_sha(target)
        record["integrated"] = result
        state.save(folder, data)
        state._append_ledger(folder, "- %s %s integrated: %s" % (paths.now(), args.unit, result))
        _remove_worktree(main_root, location, record["branch"])
    print("integrated: %s" % result)
    return 0


def park(args) -> int:
    folder = state.find_item_dir(args.repo, args.id)
    main_root = paths.repo_main_root(args.repo)
    with state.locked(folder):
        data = state.load(folder)
        record = state.unit_record(data, args.unit)
        if record["status"] != "BLOCKED" or record["worktree"]:
            raise GeonKitError("%s is not a blocked unit in a shared work tree" % args.unit)
        if record["parked"]:
            raise GeonKitError("%s is already parked" % args.unit)
        location = _own_location(data, record, main_root, args.id, args.unit)
        if gitutil.is_clean(location):
            raise GeonKitError("nothing to park")
        done = _run(["stash", "push", "--include-untracked", "-m",
                     "geon-kit %s-%s" % (args.id, args.unit)], location)
        if done.returncode != 0:
            raise GeonKitError("git stash: %s" % _first_line(done))
        sha = gitutil.git(["rev-parse", "stash@{0}"], location)
        record["parked"] = sha
        state.save(folder, data)
        state._append_ledger(folder, "- %s %s parked: %s" % (paths.now(), args.unit, sha))
    print("parked: %s" % sha)
    return 0


def unpark(args) -> int:
    folder = state.find_item_dir(args.repo, args.id)
    main_root = paths.repo_main_root(args.repo)
    with state.locked(folder):
        data = state.load(folder)
        record = state.unit_record(data, args.unit)
        sha = record["parked"]
        if not sha:
            raise GeonKitError("%s is not parked" % args.unit)
        location = _own_location(data, record, main_root, args.id, args.unit)
        done = _run(["stash", "apply", sha], location)
        if done.returncode != 0:
            raise GeonKitError("git stash: %s" % _first_line(done))
        listing = _run(["stash", "list", "--format=%H"], location).stdout.split()
        if sha in listing:
            _run(["stash", "drop", "stash@{%d}" % listing.index(sha)], location)
        record["parked"] = None
        state.save(folder, data)
        state._append_ledger(folder, "- %s %s unparked" % (paths.now(), args.unit))
    return 0


def discard(args) -> int:
    folder = state.find_item_dir(args.repo, args.id)
    main_root = paths.repo_main_root(args.repo)
    with state.locked(folder):
        data = state.load(folder)
        record = state.unit_record(data, args.unit)
        if record["status"] != "BLOCKED":
            raise GeonKitError("%s is %s, not BLOCKED" % (args.unit, record["status"]))
        if not args.yes:
            raise GeonKitError("discard is destructive; pass --yes after the user agrees")
        location = _own_location(data, record, main_root, args.id, args.unit)
        if record["worktree"]:
            _remove_worktree(main_root, location, record["branch"])
        else:
            for git_args in (["reset", "-q", "--hard", "HEAD"], ["clean", "-fdq"]):
                done = _run(git_args, location)
                if done.returncode != 0:
                    raise GeonKitError("git %s: %s" % (git_args[0], _first_line(done)))
        count, aside = state.set_aside(folder / "units" / args.unit, DISCARDED_RECORDS,
                                       "discarded")
        note = "discarded" + ("; %d records moved to %s/" % (count, aside) if count else "")
        fresh = {key: state._UNIT[key] for key in BASE_FIELDS}
        state.apply_transition(folder, data, args.unit, "TODO", note=note, **fresh)
    return 0
