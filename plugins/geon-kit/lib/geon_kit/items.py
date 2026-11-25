from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path

from . import GeonKitError, locking, mdfront, paths

KEYS = ["id", "title", "status", "source", "project", "branch", "created", "updated"]
STATUSES = ["TODO", "ORDERED", "IN_PROGRESS", "BLOCKED", "DONE", "DROPPED"]
HIDDEN = ("DONE", "DROPPED")
TRANSITIONS = {
    "TODO": {"ORDERED", "IN_PROGRESS", "DROPPED"},
    "ORDERED": {"IN_PROGRESS", "DROPPED"},
    "IN_PROGRESS": {"BLOCKED", "DONE", "DROPPED"},
    "BLOCKED": {"IN_PROGRESS", "DROPPED"},
    "DONE": set(),
    "DROPPED": {"TODO"},
}
_ID = re.compile(r"^W(\d{3,})$")


def _dir(home: Path) -> Path:
    return Path(home) / "items"


def ALL(home: Path) -> list[dict]:
    found = []
    folder = _dir(home)
    if folder.is_dir():
        for path in folder.glob("W*.md"):
            if _ID.match(path.stem):
                found.append((int(path.stem[1:]), mdfront.read(path)[0]))
    return [meta for _, meta in sorted(found, key=lambda pair: pair[0])]


def new(home: Path, title: str, request: str = "", source: str = "manual") -> str:
    with locking.locked(Path(home) / ".lock"):
        numbers = [int(m["id"][1:]) for m in ALL(home) if _ID.match(m.get("id", ""))]
        item_id = "W%03d" % (max(numbers, default=0) + 1)
        stamp = paths.now()
        meta = {"id": item_id, "title": title, "status": "TODO", "source": source,
                "project": "", "branch": "", "created": stamp, "updated": stamp}
        _dir(home).mkdir(parents=True, exist_ok=True)
        mdfront.write(_dir(home) / (item_id + ".md"), meta, "## 요청\n\n%s\n" % request)
    return item_id


def _card(home: Path, item_id: str) -> Path:
    path = _dir(home) / (item_id + ".md")
    if not _ID.match(item_id) or not path.is_file():
        raise GeonKitError("unknown item: %s" % item_id)
    return path


def load(home: Path, item_id: str) -> tuple[dict, str]:
    return mdfront.read(_card(home, item_id))


def set_fields(home: Path, item_id: str, **fields: str) -> None:
    path = _card(home, item_id)
    meta, body = mdfront.read(path)
    meta.update(fields)
    meta["updated"] = paths.now()
    mdfront.write(path, meta, body)


def change_status(home: Path, item_id: str, status: str) -> None:
    with locking.locked(Path(home) / ".lock"):
        meta, _ = load(home, item_id)
        current = meta.get("status", "")
        if status not in TRANSITIONS.get(current, set()):
            raise GeonKitError("illegal transition: %s -> %s" % (current, status))
        set_fields(home, item_id, status=status)


def _new(args) -> int:
    if args.request is not None and args.request_file is not None:
        raise GeonKitError("--request and --request-file are mutually exclusive", 2)
    request = args.request or ""
    if args.request_file is not None:
        try:
            request = Path(args.request_file).read_text(encoding="utf-8")
        except OSError as exc:
            raise GeonKitError("cannot read request file: %s" % exc)
    request = request.rstrip("\n")
    print("id: %s" % new(paths.home(args.home), args.title, request, args.source))
    return 0


def _list(args) -> int:
    lines = []
    for meta in ALL(paths.home(args.home)):
        status = meta.get("status", "")
        if args.status and status != args.status:
            continue
        if not args.all and not args.status and status in HIDDEN:
            continue
        project = Path(meta["project"]).name if meta.get("project") else "-"
        lines.append("%s  %s  %s  [%s]" % (meta.get("id", ""), status, meta.get("title", ""), project))
    print("\n".join(lines) if lines else "(작업 없음)")
    return 0


def _init(args) -> int:
    from . import state
    return state._init(args)


def _show(args) -> int:
    path = _card(paths.home(args.home), args.id)
    print(path.read_text(encoding="utf-8"), end="")
    return 0


def _status(args) -> int:
    home = paths.home(args.home)
    if args.status in ("DONE", "DROPPED"):
        meta, _ = load(home, args.id)
        if args.status in TRANSITIONS.get(meta.get("status", ""), set()):
            from . import report
            if args.status == "DONE":
                problems = report.done_problems(meta)
                if problems:
                    print("\n".join(problems), file=sys.stderr)
                    return 1
            else:
                problem = report.drop_problem(meta)
                if problem:
                    raise GeonKitError(problem, 3)
    change_status(home, args.id, args.status)
    return 0


def _report_check(args) -> int:
    from . import report
    return report.cmd_check(args)


def _summary(args) -> int:
    from . import report
    return report.cmd_summary(args)


def register(subparsers) -> None:
    group = subparsers.add_parser("item", help="work cards").add_subparsers(dest="cmd", metavar="COMMAND", required=True)
    p = group.add_parser("new")
    p.add_argument("--title", required=True)
    p.add_argument("--request")
    p.add_argument("--request-file")
    p.add_argument("--source", default="manual")
    p.set_defaults(func=_new)
    p = group.add_parser("list")
    p.add_argument("--status", choices=STATUSES)
    p.add_argument("--all", action="store_true")
    p.set_defaults(func=_list)
    p = group.add_parser("init")
    p.add_argument("id")
    p.add_argument("--base-branch", required=True)
    p.set_defaults(func=_init)
    p = group.add_parser("show")
    p.add_argument("id")
    p.set_defaults(func=_show)
    p = group.add_parser("status")
    p.add_argument("id")
    p.add_argument("status", choices=STATUSES)
    p.set_defaults(func=_status)
    for name, func in (("report-check", _report_check), ("summary", _summary)):
        p = group.add_parser(name)
        p.add_argument("id")
        p.set_defaults(func=func)
