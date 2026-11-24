from __future__ import annotations

from pathlib import Path

from . import GeonKitError, paths, state

HEAD = "| 날짜 | 대상 | 범위 | 이유 |"
WHOLE = "작업 전체"


def _cell(text: str) -> str:
    return " ".join(text.replace("|", "\\|").split())


def _rows(folder: Path) -> list[str]:
    path = folder / "waivers.md"
    if not path.is_file():
        return []
    lines = [l for l in path.read_text(encoding="utf-8").splitlines() if l.startswith("|")]
    return lines[2:]


def _add(args) -> int:
    target, reason = _cell(args.target), _cell(args.reason)
    if not target or not reason:
        raise GeonKitError("--target and --reason must not be empty", 2)
    folder = state.find_item_dir(args.repo, args.id)
    with state.locked(folder):
        data = state.load(folder)
        if args.unit:
            state.unit_record(data, args.unit)
        scope = args.unit or WHOLE
        today = paths.today()
        path = folder / "waivers.md"
        if not path.is_file():
            path.write_text("# 허용된 예외 — %s\n\n%s\n| --- | --- | --- | --- |\n" % (args.id, HEAD),
                            encoding="utf-8")
        with path.open("a", encoding="utf-8") as handle:
            handle.write("| %s | %s | %s | %s |\n" % (today, target, scope, reason))
        data["waivers"].append({"date": today, "target": target, "scope": scope, "reason": reason})
        state.save(folder, data)
        count = len(data["waivers"])
    print("waiver: %d" % count)
    return 0


def _list(args) -> int:
    rows = _rows(state.find_item_dir(args.repo, args.id))
    print("\n".join(rows) if rows else "(예외 없음)")
    return 0


def register(subparsers) -> None:
    group = subparsers.add_parser("waiver", help="granted exceptions").add_subparsers(
        dest="cmd", metavar="COMMAND", required=True)
    p = group.add_parser("add")
    p.add_argument("id")
    p.add_argument("--target", required=True)
    p.add_argument("--reason", required=True)
    p.add_argument("--unit")
    p.set_defaults(func=_add)
    p = group.add_parser("list")
    p.add_argument("id")
    p.set_defaults(func=_list)
