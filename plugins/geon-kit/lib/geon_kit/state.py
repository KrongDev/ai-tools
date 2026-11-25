from __future__ import annotations

import json
import os
import re
from contextlib import contextmanager
from pathlib import Path
from typing import Optional

from . import GeonKitError, gitutil, items, limits, locking, paths, profile

IN_FLIGHT = {"IMPLEMENTING", "IN_QA", "FIXING", "PASSED"}
TRANSITIONS = {
    "TODO": {"IMPLEMENTING"},
    "IMPLEMENTING": {"IN_QA", "BLOCKED"},
    "IN_QA": {"PASSED", "FIXING", "BLOCKED"},
    "FIXING": {"IN_QA", "BLOCKED"},
    "PASSED": {"COMMITTED", "IN_QA", "BLOCKED"},
    "COMMITTED": set(),
    "BLOCKED": {"IMPLEMENTING", "IN_QA", "FIXING", "TODO"},
}
UNBLOCK_TARGETS = ["IMPLEMENTING", "IN_QA", "FIXING"]
_UNIT = {"title": "", "status": "TODO", "extra": False, "location": None, "worktree": False,
         "branch": None, "start_sha": None, "submitted_fp": None, "qa_fp": None,
         "qa_attempts": 0, "fix_rounds": 0, "commit": None, "integrated": None,
         "parked": None, "block_reason": None, "left": False, "resolves": None}
_VERDICT_WORD = re.compile(r"\b(PASS|FAIL)\b")


def load(item_dir: Path) -> dict:
    return json.loads((Path(item_dir) / "state.json").read_text(encoding="utf-8"))


def save(item_dir: Path, data: dict) -> None:
    path = Path(item_dir) / "state.json"
    tmp = path.with_name("state.json.tmp.%d" % os.getpid())
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    os.replace(str(tmp), str(path))


@contextmanager
def locked(item_dir: Path):
    with locking.locked(Path(item_dir) / ".lock"):
        yield


def find_item_dir(cwd: Path, item_id: str) -> Path:
    folder = paths.item_dir(cwd, item_id)
    if not (folder / "state.json").is_file():
        raise GeonKitError("%s is not initialized in this repository" % item_id)
    return folder


def _append_ledger(item_dir: Path, line: str) -> None:
    with (Path(item_dir) / "ledger.md").open("a", encoding="utf-8") as handle:
        handle.write(line + "\n")


def register_units(item_dir: Path, units: list[tuple[str, str]]) -> None:
    with locked(item_dir):
        data = load(item_dir)
        for unit_id, title in units:
            record = data["units"].setdefault(unit_id, dict(_UNIT))
            record["title"] = title
        save(item_dir, data)


def unit_record(data: dict, unit_id: str) -> dict:
    if unit_id not in data["units"]:
        raise GeonKitError("unknown unit: %s" % unit_id)
    return data["units"][unit_id]


def resolver_of(data: dict, unit_id: str) -> Optional[str]:
    """The extra unit that carried `unit_id`'s conflicted change onto the work branch
    (`unit add --resolves`), once it is committed; None otherwise."""
    for other_id, other in data["units"].items():
        if other.get("resolves") == unit_id and other["status"] == "COMMITTED" and other["commit"]:
            return other_id
    return None


def _may_move(record: dict, to: str) -> bool:
    current = record["status"]
    if to in TRANSITIONS.get(current, set()):
        return True
    return current == "TODO" and to == "FIXING" and bool(record.get("extra"))


def expect(unit_id: str, record: dict, allowed: set, to: str) -> None:
    """Refuse unless the unit is in one of `allowed` and the table allows the move."""
    current = record["status"]
    if current not in allowed or not _may_move(record, to):
        raise GeonKitError("illegal transition for %s: %s -> %s" % (unit_id, current, to))


def apply_transition(item_dir: Path, data: dict, unit_id: str, to: str,
                     note: str = "", **fields) -> dict:
    """Caller must hold the lock. Validates, mutates and saves; nothing changes on refusal."""
    record = unit_record(data, unit_id)
    current = record["status"]
    if not _may_move(record, to):
        raise GeonKitError("illegal transition for %s: %s -> %s" % (unit_id, current, to))
    record.update(fields)
    record["status"] = to
    save(item_dir, data)
    line = "- %s %s %s -> %s" % (paths.now(), unit_id, current, to)
    _append_ledger(item_dir, line + (": " + note if note else ""))
    return record


def transition(item_dir: Path, unit_id: str, to: str, note: str = "", **fields) -> dict:
    with locked(item_dir):
        return apply_transition(item_dir, load(item_dir), unit_id, to, note, **fields)


# ---- commands ----

def _require_no_unit_in_flight(top: Path, exclude: Optional[tuple] = None) -> None:
    from . import gate
    gate.require_no_unit_in_flight(top, exclude)


def _init(args) -> int:
    home = paths.home(args.home)
    meta, _ = items.load(home, args.id)
    main_root = paths.repo_main_root(args.repo)
    if meta.get("status") in items.HIDDEN:
        raise GeonKitError("%s is %s" % (args.id, meta["status"]), 3)
    project = meta.get("project")
    if project and Path(project).resolve() != main_root:
        raise GeonKitError("%s belongs to %s" % (args.id, project), 3)
    if (paths.item_dir(args.repo, args.id) / "state.json").is_file():
        raise GeonKitError("%s is already initialized" % args.id)
    _require_no_unit_in_flight(gitutil.toplevel(args.repo))
    if not gitutil.is_clean(args.repo):
        raise GeonKitError("working tree has uncommitted changes", 3)
    branch = gitutil.current_branch(args.repo)
    if branch == "HEAD":
        raise GeonKitError("HEAD is detached", 3)
    if branch in profile.protected(args.repo) + [args.base_branch]:
        raise GeonKitError("on protected branch: %s" % branch, 3)
    for other in items.ALL(home):
        if (other.get("id") != args.id and other.get("branch") == branch
                and other.get("project") == str(main_root)):
            raise GeonKitError("branch %s belongs to %s (%s)"
                               % (branch, other["id"], other.get("status", "")), 3)
    paths.project_space(args.repo, create=True)
    folder = paths.item_dir(args.repo, args.id)
    with locked(folder):
        if (folder / "state.json").is_file():
            raise GeonKitError("%s is already initialized" % args.id)
        data = {"id": args.id, "branch": branch, "base_branch": args.base_branch,
                "base_sha": gitutil.head_sha(args.repo),
                "design": {"approved_at": None, "sha256": None},
                "batches": [], "units": {}, "baseline": None, "waivers": [], "guards_added": 0}
        (folder / "units").mkdir(exist_ok=True)
        (folder / "ledger.md").write_text("# 진행 기록 — %s\n\n" % args.id, encoding="utf-8")
        save(folder, data)
    items.set_fields(home, args.id, project=str(main_root), branch=branch)
    print("item: %s\nbranch: %s\ndir: %s" % (args.id, branch, folder))
    return 0


def _open(args):
    folder = find_item_dir(args.repo, args.id)
    return folder


def _located(record: dict, unit_id: str) -> Path:
    if not record["location"]:
        raise GeonKitError("%s has not started" % unit_id)
    return Path(record["location"])


def _require_clean(cwd: Path) -> None:
    if not gitutil.is_clean(cwd):
        raise GeonKitError("working tree has uncommitted changes", 3)


def _start(args) -> int:
    from . import design
    folder = _open(args)
    with locked(folder):
        data = load(folder)
        record = unit_record(data, args.unit)
        target = "FIXING" if record.get("extra") else "IMPLEMENTING"
        expect(args.unit, record, {"TODO"}, target)
        if record.get("left") and not args.again:
            raise GeonKitError("%s was left by the user; pass --again to run it" % args.unit)
        design.require_approved(folder, data)
        design.require_startable(data, args.unit)
        fields = {"left": False}
        if args.worktree:
            from . import gate
            path = gate.new_worktree(paths.repo_main_root(args.repo), data, args.id, args.unit)
            _require_clean(path)
            location = str(path)
            fields.update(worktree=True, branch=gate.branch_name(args.id, args.unit))
        else:
            top = gitutil.toplevel(args.repo)
            here = gitutil.current_branch(top)
            if here != data["branch"]:
                raise GeonKitError("work tree is on %s, not the work branch %s"
                                   % (here, data["branch"]), 3)
            _require_no_unit_in_flight(top)
            _require_clean(top)
            location = str(top)
        apply_transition(folder, data, args.unit, target, location=location,
                         start_sha=gitutil.head_sha(Path(location)), **fields)
    print("location: %s" % location)
    return 0


def _add(args) -> int:
    try:
        note = Path(args.note_file).read_text(encoding="utf-8")
    except OSError as exc:
        raise GeonKitError("cannot read note file: %s" % exc)
    folder = _open(args)
    with locked(folder):
        data = load(folder)
        if not data["batches"]:
            raise GeonKitError("plan is not checked")
        if args.resolves:
            other = unit_record(data, args.resolves)
            if not (other["worktree"] and other["status"] == "COMMITTED"
                    and not other["integrated"]):
                raise GeonKitError("%s is not a committed worktree unit" % args.resolves)
        number = max([int(u[1:]) for u in data["units"] if u[1:].isdigit()], default=0) + 1
        unit_id = "U%d" % number
        unit_dir = folder / "units" / unit_id
        unit_dir.mkdir(parents=True, exist_ok=True)
        (unit_dir / "note.md").write_text(note, encoding="utf-8")
        data["units"][unit_id] = dict(_UNIT, title=args.title, extra=True, resolves=args.resolves)
        data["batches"].append([unit_id])
        save(folder, data)
        purpose = "integration fix" + (", resolves %s" % args.resolves if args.resolves else "")
        _append_ledger(folder, "- %s %s added (%s)" % (paths.now(), unit_id, purpose))
    print("unit: %s" % unit_id)
    return 0


def _fingerprint(args) -> int:
    data = load(_open(args))
    print("fingerprint: %s" % gitutil.fingerprint(_located(unit_record(data, args.unit), args.unit)))
    return 0


def _submit(args) -> int:
    folder = _open(args)
    with locked(folder):
        data = load(folder)
        record = unit_record(data, args.unit)
        expect(args.unit, record, {"IMPLEMENTING", "PASSED"}, "IN_QA")
        where = _located(record, args.unit)
        if not (folder / "units" / args.unit / "impl.md").is_file():
            raise GeonKitError("missing impl.md")
        apply_transition(folder, data, args.unit, "IN_QA",
                         submitted_fp=gitutil.fingerprint(where))
    return 0


def _verdict(args) -> int:
    folder = _open(args)
    with locked(folder):
        data = load(folder)
        record = unit_record(data, args.unit)
        passing = args.result == "PASS"
        expect(args.unit, record, {"IN_QA"}, "PASSED" if passing else "FIXING")
        where = _located(record, args.unit)
        attempt = record["qa_attempts"] + 1
        qa = folder / "units" / args.unit / "qa.md"
        prefix = "## Attempt %d " % attempt
        lines = qa.read_text(encoding="utf-8").splitlines() if qa.is_file() else []
        headings = [line for line in lines if line.startswith(prefix)]
        if not headings:
            raise GeonKitError('qa.md has no "## Attempt N" section')
        said = _heading_says(headings[-1][len(prefix):])
        if said != args.result:
            raise GeonKitError("qa.md Attempt %d says %s" % (attempt, said))
        if passing:
            if not args.fingerprint:
                raise GeonKitError("--fingerprint is required for PASS", 2)
            current = gitutil.fingerprint(where)
            if args.fingerprint != current:
                raise GeonKitError("content changed since QA")
            if current != record["submitted_fp"]:
                raise GeonKitError("work tree changed after submit")
            apply_transition(folder, data, args.unit, "PASSED",
                             qa_attempts=attempt, qa_fp=current)
            print("status: PASSED")
            return 0
        if record["fix_rounds"] >= limits.MAX_FIX_ROUNDS:
            reason = "%d fix rounds exhausted" % limits.MAX_FIX_ROUNDS
            apply_transition(folder, data, args.unit, "BLOCKED", note=reason,
                             qa_attempts=attempt, block_reason=reason)
            print("status: BLOCKED")
            return 3
        apply_transition(folder, data, args.unit, "FIXING", qa_attempts=attempt)
        print("status: FIXING\nfix_round: %d" % (record["fix_rounds"] + 1))
    return 0


def _heading_says(rest: str) -> str:
    """The verdict an `## Attempt n …` heading states: PASS, FAIL, or what is wrong."""
    words = set(_VERDICT_WORD.findall(rest))
    if len(words) == 1:
        return words.pop()
    return "both PASS and FAIL" if words else "neither PASS nor FAIL"


def _fixed(args) -> int:
    folder = _open(args)
    with locked(folder):
        data = load(folder)
        record = unit_record(data, args.unit)
        expect(args.unit, record, {"FIXING"}, "IN_QA")
        where = _located(record, args.unit)
        number = record["fix_rounds"] + 1
        name = "fix-%d.md" % number
        if not (folder / "units" / args.unit / name).is_file():
            raise GeonKitError("missing %s" % name)
        apply_transition(folder, data, args.unit, "IN_QA", fix_rounds=number,
                         submitted_fp=gitutil.fingerprint(where))
    return 0


def _block(args) -> int:
    folder = _open(args)
    with locked(folder):
        data = load(folder)
        expect(args.unit, unit_record(data, args.unit), IN_FLIGHT, "BLOCKED")
        apply_transition(folder, data, args.unit, "BLOCKED", note=args.reason,
                         block_reason=args.reason)
    return 0


def _unblock(args) -> int:
    folder = _open(args)
    with locked(folder):
        data = load(folder)
        record = unit_record(data, args.unit)
        expect(args.unit, record, {"BLOCKED"}, args.to)
        if record.get("parked"):
            raise GeonKitError("%s is parked; unpark it first" % args.unit)
        if record["location"] and not record["worktree"]:
            _require_no_unit_in_flight(Path(record["location"]), exclude=(data["id"], args.unit))
        fields = {"block_reason": None}
        note = ""
        if args.reset_rounds:
            fields["fix_rounds"] = 0
            note = _set_aside_fix_reports(folder / "units" / args.unit)
        apply_transition(folder, data, args.unit, args.to, note=note, **fields)
    return 0


def set_aside(unit_dir: Path, patterns: tuple, prefix: str) -> tuple:
    """Move the files and folders matching `patterns` into a new `<prefix>-<k>/`.

    Returns (count, folder name), or (0, "") when nothing matched. Used so that
    records of an earlier run cannot satisfy a later `unit fixed`, `submit` or
    `verdict` of the same unit, while staying readable for the report.
    """
    found = sorted({path for pattern in patterns for path in unit_dir.glob(pattern)})
    if not found:
        return 0, ""
    number = 1
    while (unit_dir / ("%s-%d" % (prefix, number))).exists():
        number += 1
    aside = unit_dir / ("%s-%d" % (prefix, number))
    aside.mkdir()
    for path in found:
        path.rename(aside / path.name)
    return len(found), aside.name


def _set_aside_fix_reports(unit_dir: Path) -> str:
    """After a round reset, `unit fixed` must not accept the old fix-1.md."""
    count, name = set_aside(unit_dir, ("fix-*.md",), "earlier-fixes")
    return "fix rounds reset; %d fix reports moved to %s/" % (count, name) if count else ""


def _brief(args) -> int:
    from . import brief
    print("brief: %s" % brief.write(args.repo, paths.home(args.home), args.id, args.unit))
    return 0


def _answer(args) -> int:
    """Record the user's answer to an agent's question; `unit brief` puts every answer
    under `## Answers`, so the implementer, QA and the fixer all read it."""
    question, answer = args.question.strip(), args.answer.strip()
    if not question or not answer:
        raise GeonKitError("--question and --answer must not be empty", 2)
    folder = _open(args)
    with locked(folder):
        unit_record(load(folder), args.unit)
        path = folder / "units" / args.unit / "answers.md"
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("a", encoding="utf-8") as handle:
            handle.write("- Q: %s\n  A: %s\n" % (_indented(question), _indented(answer)))
        _append_ledger(folder, "- %s %s answered: %s — %s" % (
            paths.now(), args.unit, " ".join(question.split()), " ".join(answer.split())))
        count = sum(1 for line in path.read_text(encoding="utf-8").splitlines()
                    if line.startswith("- Q: "))
    print("answers: %d" % count)
    return 0


def _indented(text: str) -> str:
    """Continuation lines of an answer entry, indented under it."""
    return "\n    ".join(text.splitlines())


def _gate_command(name: str):
    def run(args) -> int:
        from . import gate
        return getattr(gate, name)(args)
    return run


def register(subparsers) -> None:
    group = subparsers.add_parser("unit", help="unit state").add_subparsers(
        dest="cmd", metavar="COMMAND", required=True)
    p = group.add_parser("start")
    p.add_argument("id")
    p.add_argument("unit")
    p.add_argument("--worktree", action="store_true")
    p.add_argument("--again", action="store_true",
                   help="run a unit the user left (unit discard --leave) again")
    p.set_defaults(func=_start)
    p = group.add_parser("add")
    p.add_argument("id")
    p.add_argument("--title", required=True)
    p.add_argument("--note-file", required=True)
    p.add_argument("--resolves", metavar="UNIT",
                   help="the committed worktree unit whose conflict this unit resolves")
    p.set_defaults(func=_add)
    p = group.add_parser("answer")
    p.add_argument("id")
    p.add_argument("unit")
    p.add_argument("--question", required=True)
    p.add_argument("--answer", required=True)
    p.set_defaults(func=_answer)
    for name, func in (("fingerprint", _fingerprint),
                       ("submit", _submit), ("fixed", _fixed), ("brief", _brief)):
        p = group.add_parser(name)
        p.add_argument("id")
        p.add_argument("unit")
        p.set_defaults(func=func)
    p = group.add_parser("verdict")
    p.add_argument("id")
    p.add_argument("unit")
    p.add_argument("result", choices=["PASS", "FAIL"])
    p.add_argument("--fingerprint")
    p.set_defaults(func=_verdict)
    p = group.add_parser("block")
    p.add_argument("id")
    p.add_argument("unit")
    p.add_argument("--reason", required=True)
    p.set_defaults(func=_block)
    p = group.add_parser("unblock")
    p.add_argument("id")
    p.add_argument("unit")
    p.add_argument("--to", required=True, choices=UNBLOCK_TARGETS)
    p.add_argument("--reset-rounds", action="store_true")
    p.set_defaults(func=_unblock)
    p = group.add_parser("commit")
    p.add_argument("id")
    p.add_argument("unit")
    p.add_argument("-m", "--message", required=True)
    p.set_defaults(func=_gate_command("commit"))
    p = group.add_parser("integrate")
    p.add_argument("id")
    p.add_argument("unit")
    p.add_argument("--superseded-by")
    p.set_defaults(func=_gate_command("integrate"))
    for name in ("park", "unpark"):
        p = group.add_parser(name)
        p.add_argument("id")
        p.add_argument("unit")
        p.set_defaults(func=_gate_command(name))
    p = group.add_parser("discard")
    p.add_argument("id")
    p.add_argument("unit")
    p.add_argument("--yes", action="store_true")
    p.add_argument("--leave", action="store_true",
                   help="the user leaves the unit undone: later runs skip it until "
                        "unit start --again")
    p.set_defaults(func=_gate_command("discard"))
