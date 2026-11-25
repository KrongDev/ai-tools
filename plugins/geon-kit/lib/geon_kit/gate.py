from __future__ import annotations

import subprocess
from pathlib import Path
from typing import Optional

from . import GeonKitError, design, gitutil, paths, state

BASE_FIELDS = ("location", "worktree", "branch", "start_sha", "submitted_fp", "qa_fp",
               "qa_attempts", "fix_rounds", "commit", "integrated", "parked", "block_reason")
# A discarded unit is TODO again; these records of its old run must not satisfy
# the next `unit submit` or `unit verdict`. brief.md, note.md and answers.md stay.
DISCARDED_RECORDS = ("impl.md", "qa.md", "fix-*.md", "earlier-fixes-*", "evidence")
LISTED_MAX = 20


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

def holds_tree(record: dict) -> bool:
    """The unit must finish before its work tree may commit: it is in flight, or it is
    blocked with its changes still in that tree (not parked)."""
    status = record["status"]
    if status in state.IN_FLIGHT:
        return True
    if status != "BLOCKED" or record.get("parked") or not record.get("location"):
        return False
    location = Path(record["location"])
    return location.is_dir() and not gitutil.is_clean(location)


def blocking_unit(toplevel: Path, exclude: Optional[tuple] = None) -> Optional[tuple]:
    """(item, unit, status) of a unit that must finish before this work tree may commit;
    `exclude` (item, unit) is never named, so a unit can ask about the others.

    None outside a repository or without a project space. An item record that cannot be
    read raises, so that the hook asks instead of letting a commit through.
    """
    try:
        top = Path(toplevel).resolve()
        space = paths.project_space(top)
    except (GeonKitError, OSError):
        return None
    for state_file in sorted(space.glob("items/*/state.json")):
        try:
            data = state.load(state_file.parent)
            item_id = data["id"]
            here = []
            for unit_id, unit in data["units"].items():
                status, location = unit["status"], unit["location"]
                if status and location and Path(location).resolve() == top:
                    here.append((unit_id, unit))
        except Exception as exc:  # unreadable, not JSON, or not a state record
            raise GeonKitError("cannot read %s: %s" % (state_file, exc), 3)
        for unit_id, unit in here:
            if (item_id, unit_id) != exclude and holds_tree(unit):
                return (item_id, unit_id, unit["status"])
    return None


def require_no_unit_in_flight(top: Path, exclude: Optional[tuple] = None) -> None:
    """One unit at a time in a shared work tree: its single commit must hold only its
    own change."""
    found = blocking_unit(top, exclude)
    if found:
        raise GeonKitError("%s-%s (%s) is in flight in this work tree" % found, 3)


def holding_units(data: dict) -> list[str]:
    """`U1 (IN_QA)`, `U2 (BLOCKED, worktree)`: the units that gate a work tree or still
    have a worktree of their own."""
    found = []
    for unit_id, record in data["units"].items():
        has_worktree = bool(record.get("worktree") and not record.get("integrated"))
        if has_worktree or holds_tree(record):
            found.append("%s (%s%s)" % (unit_id, record["status"],
                                         ", worktree" if has_worktree else ""))
    return found


def listed(entries: list[str]) -> str:
    """At most LISTED_MAX entries on one line."""
    shown = ", ".join(entries[:LISTED_MAX])
    more = len(entries) - LISTED_MAX
    return shown + (" and %d more" % more if more > 0 else "")


# ---- safety checks for destructive commands ----

def _same_repo(location: Path, main_root: Path, code: int = 1) -> None:
    try:
        ok = (location.is_dir() and gitutil.toplevel(location).resolve() == location.resolve()
              and paths.repo_main_root(location) == main_root)
    except GeonKitError:
        ok = False
    if not ok:
        raise GeonKitError("%s is not a work tree of this repository" % location, code)


def _own_location(data: dict, record: dict, main_root: Path, item_id: str, unit_id: str,
                  code: int = 1) -> Path:
    """The unit's recorded work tree, on its expected branch: the unit's own branch and
    worktree for a worktree unit, the work branch for a unit in a shared work tree."""
    if not record["location"]:
        raise GeonKitError("%s has not started" % unit_id)
    location = Path(record["location"])
    _same_repo(location, main_root, code)
    here = gitutil.current_branch(location)
    if record["worktree"]:
        own = branch_name(item_id, unit_id)
        if (record["branch"] != own or here != own
                or location.resolve() != worktree_path(main_root, item_id, unit_id).resolve()):
            raise GeonKitError("%s work tree is not the unit's own" % unit_id, code)
    elif here != data["branch"]:
        raise GeonKitError("%s work tree is not on branch %s" % (unit_id, data["branch"]), code)
    return location


def _tip(main_root: Path, branch: str) -> Optional[str]:
    done = _run(["rev-parse", "--verify", "-q", "refs/heads/" + branch], main_root)
    return done.stdout.strip() if done.returncode == 0 else None


def _require_tip(tip: Optional[str], record: dict, unit_id: str, allowed: tuple) -> None:
    """The unit branch still ends at a commit the unit recorded; anything else was made
    outside the unit and must not be lost or carried along silently."""
    if tip not in [sha for sha in allowed if sha]:
        raise GeonKitError("branch %s has moved from what %s recorded"
                           % (record["branch"], unit_id), 3)


def _stash_index(cwd: Path, sha: str) -> Optional[int]:
    listing = _run(["stash", "list", "--format=%H"], cwd).stdout.split()
    return listing.index(sha) if sha in listing else None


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
    main_root = paths.repo_main_root(args.repo)
    with state.locked(folder):
        data = state.load(folder)
        record = state.unit_record(data, args.unit)
        if record["status"] != "PASSED":
            raise GeonKitError("%s is %s, not PASSED" % (args.unit, record["status"]))
        design.require_approved(folder, data, code=3)
        where = _own_location(data, record, main_root, args.id, args.unit, code=3)
        if gitutil.fingerprint(where) != record["qa_fp"]:
            raise GeonKitError("content changed after PASS; submit again for QA")
        if gitutil.is_clean(where):
            # An integration fix may need no change at all (a failure that did not
            # come back); it is finished without a commit of its own.
            if not (record.get("extra") and not record["worktree"]
                    and _head_tree(where) == record["qa_fp"]):
                raise GeonKitError("nothing to commit")
            state.apply_transition(folder, data, args.unit, "COMMITTED",
                                   note="no change needed", commit=None)
            print("commit: -")
            return 0
        for git_args in (["add", "-A"], ["commit", "-q", "-m", args.message]):
            done = _run(git_args, where)
            if done.returncode != 0:
                raise GeonKitError("git %s: %s" % (git_args[0], _first_line(done)))
        sha = gitutil.head_sha(where)
        changed = _changed_since(where, record["qa_fp"])
        note = "commit hooks changed the content after PASS: %s" % ", ".join(changed)
        state.apply_transition(folder, data, args.unit, "COMMITTED",
                               note=note if changed else "", commit=sha)
    print("commit: %s" % sha)
    if changed:
        for name in changed:
            print("changed: %s" % name)
        raise GeonKitError(note, 3)
    return 0


def _head_tree(where: Path) -> str:
    return gitutil.git(["rev-parse", "HEAD^{tree}"], where, check=False)


def _changed_since(where: Path, qa_fp: str) -> list[str]:
    """Files whose committed content differs from what QA passed (a repository commit
    hook rewrote them); empty when HEAD's tree is the QA fingerprint."""
    tree = _head_tree(where)
    if tree == qa_fp:
        return []
    names = gitutil.git(["-c", "core.quotePath=false", "diff", "--name-only", qa_fp, tree],
                        where, check=False).splitlines()
    return names or ["(HEAD^{tree} differs from the QA fingerprint)"]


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
        resolver = state.resolver_of(data, args.unit)
        if resolver and not args.superseded_by:
            raise GeonKitError("%s was resolved by %s; pass --superseded-by %s"
                               % (args.unit, resolver, resolver))
        location = _own_location(data, record, main_root, args.id, args.unit)
        _require_tip(_tip(main_root, record["branch"]), record, args.unit, (record["commit"],))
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
            # The pick moves the work branch: never under a unit in flight in that tree.
            require_no_unit_in_flight(target)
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
        if record["status"] != "BLOCKED":
            raise GeonKitError("%s is %s, not BLOCKED" % (args.unit, record["status"]))
        location = _own_location(data, record, main_root, args.id, args.unit)
        require_no_unit_in_flight(location)
        # The tree was emptied so the user could use it; their work there must not
        # become part of the unit.
        entries = gitutil.porcelain(location)
        if entries:
            raise GeonKitError("working tree has uncommitted changes: %s" % listed(entries), 3)
        done = _run(["stash", "apply", sha], location)
        if done.returncode != 0:
            raise GeonKitError("git stash: %s" % _first_line(done))
        number = _stash_index(location, sha)
        if number is not None:
            _run(["stash", "drop", "-q", "stash@{%d}" % number], location)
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
        notes = ["discarded"] + (["left by the user"] if args.leave else [])
        if record["parked"]:
            notes.append(_drop_parked(main_root, record["parked"]))
        elif record["worktree"]:
            _discard_worktree(data, record, main_root, args.id, args.unit)
        else:
            location = _own_location(data, record, main_root, args.id, args.unit)
            for git_args in (["reset", "-q", "--hard", "HEAD"], ["clean", "-fdq"]):
                done = _run(git_args, location)
                if done.returncode != 0:
                    raise GeonKitError("git %s: %s" % (git_args[0], _first_line(done)))
        count, aside = state.set_aside(folder / "units" / args.unit, DISCARDED_RECORDS,
                                       "discarded")
        if count:
            notes.append("%d records moved to %s/" % (count, aside))
        fresh = {key: state._UNIT[key] for key in BASE_FIELDS}
        state.apply_transition(folder, data, args.unit, "TODO", note="; ".join(notes),
                               left=bool(args.leave), **fresh)
    return 0


def _drop_parked(main_root: Path, sha: str) -> str:
    """A parked unit's change lives only in its stash entry: drop that entry (found by
    sha) and leave the work tree, which the user may be using, alone."""
    number = _stash_index(main_root, sha)
    if number is None:
        return "parked change %s was no longer in the stash" % sha[:12]
    done = _run(["stash", "drop", "-q", "stash@{%d}" % number], main_root)
    if done.returncode != 0:
        raise GeonKitError("git stash: %s" % _first_line(done))
    return "parked change %s dropped from the stash" % sha[:12]


def _discard_worktree(data: dict, record: dict, main_root: Path, item_id: str,
                      unit_id: str) -> None:
    """Remove the unit's worktree and branch, also when the folder was deleted by hand;
    never while the branch holds a commit the unit did not record."""
    allowed = (record["start_sha"], record["commit"])
    location = Path(record["location"])
    if location.exists():
        location = _own_location(data, record, main_root, item_id, unit_id)
        _require_tip(_tip(main_root, record["branch"]), record, unit_id, allowed)
        _remove_worktree(main_root, location, record["branch"])
        return
    own = branch_name(item_id, unit_id)
    if (record["branch"] != own
            or location.resolve() != worktree_path(main_root, item_id, unit_id).resolve()):
        raise GeonKitError("%s work tree is not the unit's own" % unit_id)
    tip = _tip(main_root, own)
    if tip is not None:
        _require_tip(tip, record, unit_id, allowed)
    steps = [["worktree", "prune"]] + ([["branch", "-D", own]] if tip is not None else [])
    for git_args in steps:
        done = _run(git_args, main_root)
        if done.returncode != 0:
            raise GeonKitError("git %s: %s" % (git_args[0], _first_line(done)))
