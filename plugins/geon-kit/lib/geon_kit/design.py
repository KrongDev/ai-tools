from __future__ import annotations

import hashlib
import re
from pathlib import Path

from . import GeonKitError, limits, paths, state

REQUIRED = ["배경과 목적", "범위", "현재 코드", "변경 방식", "기능 단위", "위험과 대응",
            "열린 질문"]
UNITS_SECTION = "기능 단위"
_UNIT_HEAD = re.compile(r"^###\s+(U(\d+))\s*(?:—|-)\s*(.*?)\s*$")
_BOUNDARY = re.compile(r"^#{2,3}\s")
_AC = re.compile(r"^-\s*AC-\d+\s*:")
_TEST = re.compile(r"^-\s*테스트\s*:")
_BATCH = re.compile(r"^-\s*(\d+)\s*:\s*(.*?)\s*$")
_FENCE = re.compile(r"^ {0,3}(`{3,}|~{3,})(.*)$")


def marked_lines(text: str) -> list[tuple[str, bool]]:
    """Each line with True when it is markdown text, False when it belongs to a fenced
    code block (``` or ~~~, the fence lines included). A fenced `## …` is no heading."""
    out: list[tuple[str, bool]] = []
    fence = ""
    for line in text.splitlines():
        match = _FENCE.match(line)
        if fence:
            if match and match.group(1)[0] == fence[0] and len(match.group(1)) >= len(fence) \
                    and not match.group(2).strip():
                fence = ""
            out.append((line, False))
        elif match and not (match.group(1)[0] == "`" and "`" in match.group(2)):
            fence = match.group(1)
            out.append((line, False))
        else:
            out.append((line, True))
    return out


def sections(text: str) -> dict[str, str]:
    """H2 title (without the leading '## ') -> the text below it."""
    found: dict[str, list[str]] = {}
    current = None
    for line, markdown in marked_lines(text):
        if markdown and line.startswith("## "):
            current = line[3:].strip()
            found.setdefault(current, [])
        elif current is not None:
            found[current].append(line)
    return {title: "\n".join(lines).strip("\n") for title, lines in found.items()}


def unit_section(text: str, unit_id: str) -> str:
    """From the `### <unit_id> ...` line up to the next `###` or `##` heading."""
    out: list[str] = []
    inside = False
    for line, markdown in marked_lines(text):
        if inside:
            if markdown and _BOUNDARY.match(line):
                break
            out.append(line)
        elif markdown:
            match = _UNIT_HEAD.match(line)
            if match and match.group(1) == unit_id:
                inside = True
                out.append(line)
    return "\n".join(out).rstrip("\n")


def _units(text: str, under: str | None = None) -> list[tuple[str, str]]:
    if under is not None:
        text = sections(text).get(under, "")
    found = []
    for line, markdown in marked_lines(text):
        match = _UNIT_HEAD.match(line) if markdown else None
        if match:
            found.append((match.group(1), match.group(3)))
    return found


def _read(folder: Path, name: str) -> str:
    path = folder / name
    if not path.is_file():
        raise _Problems(["%s: missing file" % name])
    return path.read_text(encoding="utf-8")


class _Problems(Exception):
    def __init__(self, lines):
        self.lines = lines


def _report(problems: list[str]) -> int:
    import sys
    for line in problems:
        print(line, file=sys.stderr)
    return 1


def _sha(folder: Path) -> str:
    return hashlib.sha256((folder / "design.md").read_bytes()).hexdigest()


def design_problems(text: str) -> list[str]:
    problems = []
    found = sections(text)
    for title in REQUIRED:
        if title not in found:
            problems.append("design.md: missing section '## %s'" % title)
    units = _units(text, UNITS_SECTION)
    if UNITS_SECTION in found and not units:
        problems.append("design.md: no units under '## %s'" % UNITS_SECTION)
    if [u for u, _ in units] != ["U%d" % i for i in range(1, len(units) + 1)]:
        problems.append("design.md: unit numbers must run U1, U2, ...")
    for unit_id, _ in units:
        lines = [line for line, markdown
                 in marked_lines(unit_section(found.get(UNITS_SECTION, ""), unit_id)) if markdown]
        if not any(_AC.match(line) for line in lines):
            problems.append("design.md: %s has no acceptance criterion (- AC-1: ...)" % unit_id)
        if not any(_TEST.match(line) for line in lines):
            problems.append("design.md: %s has no test line (- 테스트: ...)" % unit_id)
    return problems


def _check(folder: Path) -> list[tuple[str, str]]:
    """Validate design.md and register its units. Caller holds the lock."""
    text = _read(folder, "design.md")
    problems = design_problems(text)
    units = _units(text, UNITS_SECTION)
    data = state.load(folder)
    wanted = {unit_id for unit_id, _ in units}
    for unit_id, record in data["units"].items():
        if (not record.get("extra") and unit_id not in wanted
                and record["status"] != "TODO"):
            problems.append("design.md: %s is %s and cannot be removed"
                            % (unit_id, record["status"]))
    if problems:
        raise _Problems(problems)
    for unit_id in [u for u, r in data["units"].items()
                    if not r.get("extra") and u not in wanted]:
        del data["units"][unit_id]
    for unit_id, title in units:
        record = data["units"].setdefault(unit_id, dict(state._UNIT))
        record["title"] = title
    state.save(folder, data)
    return units


def changed_after_approval(folder: Path, data: dict) -> bool:
    """design.md is missing or no longer the text that was approved."""
    return not (folder / "design.md").is_file() or _sha(folder) != data["design"]["sha256"]


def require_approved(folder: Path, data: dict, code: int = 1) -> None:
    if not data["design"]["sha256"]:
        raise GeonKitError("design is not approved", code)
    if changed_after_approval(folder, data):
        raise GeonKitError("design.md changed after approval", code)


def finished(record: dict) -> bool:
    """Committed (with or without a commit of its own) and, for a worktree unit,
    integrated. A unit the user left is TODO, so later batches keep waiting for it."""
    return record["status"] == "COMMITTED" and not (record["worktree"] and not record["integrated"])


def require_startable(data: dict, unit_id: str) -> None:
    """Batches must exist and every earlier batch must be finished.

    An extra unit (an integration fix) does not wait: it repairs what an
    earlier batch left, so waiting for that batch could deadlock. `unit start`
    still refuses a shared work tree that holds a unit in flight
    (`gate.blocking_unit`), so two units never share one tree.
    """
    if not data["batches"]:
        raise GeonKitError("plan is not checked")
    if data["units"][unit_id].get("extra"):
        return
    for number, batch in enumerate(data["batches"], 1):
        if unit_id in batch:
            own = number
            break
    else:
        raise GeonKitError("plan is not checked")
    for number, batch in enumerate(data["batches"][:own - 1], 1):
        for other in batch:
            record = data["units"].get(other)
            if record is not None and not finished(record):
                raise GeonKitError("%s waits for batch %d (%s is %s)"
                                   % (unit_id, number, other, record["status"]))


def _design_check(args) -> int:
    folder = state.find_item_dir(args.repo, args.id)
    try:
        with state.locked(folder):
            units = _check(folder)
    except _Problems as exc:
        return _report(exc.lines)
    print("units: %s" % ",".join(u for u, _ in units))
    return 0


def _design_approve(args) -> int:
    folder = state.find_item_dir(args.repo, args.id)
    try:
        with state.locked(folder):
            _check(folder)
            data = state.load(folder)
            digest = _sha(folder)
            data["design"] = {"approved_at": paths.now(), "sha256": digest}
            state.save(folder, data)
    except _Problems as exc:
        return _report(exc.lines)
    print("approved: %s" % digest[:12])
    return 0


def _plan_check(args) -> int:
    folder = state.find_item_dir(args.repo, args.id)
    try:
        with state.locked(folder):
            data = state.load(folder)
            require_approved(folder, data)
            text = _read(folder, "plan.md")
            batches, problems = _plan(text, data)
            if problems:
                raise _Problems(problems)
            extra_only = [b for b in data["batches"]
                          if b and all(data["units"].get(u, {}).get("extra") for u in b)]
            data["batches"] = batches + extra_only
            state.save(folder, data)
    except _Problems as exc:
        return _report(exc.lines)
    print("batches: %s" % " | ".join(",".join(b) for b in batches))
    return 0


def _plan(text: str, data: dict):
    problems = []
    found = sections(text)
    known = [u for u, r in data["units"].items() if not r.get("extra")]
    for title in ("실행 배치", "단위별 계획"):
        if title not in found:
            problems.append("plan.md: missing section '## %s'" % title)
    batches: list[list[str]] = []
    numbers: list[str] = []
    for line in found.get("실행 배치", "").splitlines():
        match = _BATCH.match(line)
        if match:
            numbers.append(match.group(1))
            batches.append([u.strip() for u in match.group(2).split(",") if u.strip()])
    placed: dict[str, int] = {}
    for number, batch in zip(numbers, batches):
        if len(batch) > limits.MAX_PARALLEL_UNITS:
            problems.append("plan.md: batch %s has %d units (max %d)"
                            % (number, len(batch), limits.MAX_PARALLEL_UNITS))
        for unit_id in batch:
            if unit_id not in known:
                problems.append("plan.md: unknown unit %s in batch %s" % (unit_id, number))
            placed[unit_id] = placed.get(unit_id, 0) + 1
    planned = {u for u, _ in _units(found.get("단위별 계획", ""))}
    if "실행 배치" in found or "단위별 계획" in found:
        for unit_id in known:
            if "단위별 계획" in found and unit_id not in planned:
                problems.append("plan.md: %s has no plan section" % unit_id)
            if "실행 배치" in found:
                if unit_id not in placed:
                    problems.append("plan.md: %s is in no batch" % unit_id)
                elif placed[unit_id] > 1:
                    problems.append("plan.md: %s is in more than one batch" % unit_id)
    return batches, problems


def register_design(subparsers) -> None:
    group = subparsers.add_parser("design", help="design checks").add_subparsers(
        dest="cmd", metavar="COMMAND", required=True)
    for name, func in (("check", _design_check), ("approve", _design_approve)):
        p = group.add_parser(name)
        p.add_argument("id")
        p.set_defaults(func=func)


def register_plan(subparsers) -> None:
    group = subparsers.add_parser("plan", help="plan checks").add_subparsers(
        dest="cmd", metavar="COMMAND", required=True)
    p = group.add_parser("check")
    p.add_argument("id")
    p.set_defaults(func=_plan_check)
