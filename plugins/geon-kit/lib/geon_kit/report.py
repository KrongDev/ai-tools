from __future__ import annotations

from pathlib import Path
from typing import Optional

from . import GeonKitError, design, gitutil, items, paths, state

RESULTS = ("결과: 완료", "결과: 일부 완료", "결과: 중단")
SECTIONS = ["한 일", "해결한 문제", "검증 근거", "남은 이슈와 위험", "대응 방안",
            "진행 중 내린 결정", "다음"]
NONE = "(진행 중인 작업 없음)"


def report_problems(folder: Path, item_id: str) -> list[str]:
    path = folder / "report.md"
    if not path.is_file():
        return ["report.md: missing file"]
    text = path.read_text(encoding="utf-8")
    lines = text.splitlines()
    problems = []
    prefix = "# 보고 — %s" % item_id
    if not lines or not lines[0].startswith(prefix):
        problems.append("report.md: first line must start with '%s'" % prefix)
    lines = [line for line, markdown in design.marked_lines(text) if markdown]
    if not any(line.strip() in RESULTS for line in lines):
        problems.append("report.md: result line must be '결과: 완료|일부 완료|중단'")
    found = [line[3:].strip() for line in lines if line.startswith("## ")]
    missing = [name for name in SECTIONS if name not in found]
    problems += ["report.md: missing '## %s'" % name for name in missing]
    if not missing and [n for n in found if n in SECTIONS] != SECTIONS:
        problems.append("report.md: sections out of order")
    return problems


def _item_folder(meta: dict) -> Optional[Path]:
    if not meta.get("project"):
        return None
    folder = Path(meta["project"]) / ".geon-kit" / "items" / meta["id"]
    return folder if (folder / "state.json").is_file() else None


def done_problems(meta: dict) -> list[str]:
    folder = _item_folder(meta)
    if folder is None:
        return []
    data = state.load(folder)
    problems = []
    for unit_id, record in data["units"].items():
        if record["status"] != "COMMITTED":
            problems.append("%s is %s" % (unit_id, record["status"]))
        elif not design.finished(record):
            problems.append("%s is COMMITTED but not integrated" % unit_id)
    return problems + report_problems(folder, meta["id"])


def drop_problem(meta: dict) -> Optional[str]:
    """Why the card cannot be DROPPED yet: a unit of it still gates a work tree or
    still has its own worktree."""
    folder = _item_folder(meta)
    if folder is None:
        return None
    from . import gate
    data = state.load(folder)
    holding = gate.holding_units(data)
    if not holding:
        return None
    text = ("cannot drop %s while units hold a work tree: %s; first unit block, then "
            "unit discard --yes, or unit park" % (meta["id"], ", ".join(holding)))
    if any(r["status"] == "COMMITTED" and r["worktree"] and not r["integrated"]
           for r in data["units"].values()):
        text += "; a committed worktree unit needs unit integrate"
    return text


def cmd_check(args) -> int:
    folder = state.find_item_dir(args.repo, args.id)
    problems = report_problems(folder, args.id)
    if problems:
        import sys
        print("\n".join(problems), file=sys.stderr)
        return 1
    return 0


def _count(cwd: Path, spec: str) -> str:
    return gitutil.git(["rev-list", "--count", spec], cwd, check=False) or "0"


def cmd_summary(args) -> int:
    home = paths.home(args.home)
    meta, _ = items.load(home, args.id)
    folder = state.find_item_dir(args.repo, args.id)
    data = state.load(folder)
    branch = data["branch"]
    print("item: %s %s\nstatus: %s\nbranch: %s" % (args.id, meta.get("title", ""),
                                                   meta.get("status", ""), branch))
    for unit_id, record in data["units"].items():
        # The sha on the work branch: a worktree unit's own commit is replaced
        # there by its integration (a cherry-pick, or the superseding unit's commit).
        sha = record.get("integrated") or record["commit"]
        print("%s %s %s fix_rounds=%d qa_attempts=%d" % (
            unit_id, record["status"], sha[:7] if sha else "-",
            record["fix_rounds"], record["qa_attempts"]))
    upstream = gitutil.git(["rev-parse", "--abbrev-ref", branch + "@{upstream}"],
                           args.repo, check=False)
    print("unpushed: %s" % _count(args.repo, "%s..%s" % (upstream or data["base_sha"], branch)))
    print("waivers: %d" % len(data["waivers"]))
    failed = (data.get("baseline") or {}).get("failed") or []
    print("baseline_failed: %s" % (",".join(failed) if failed else "-"))
    return 0


def _next_lines(folder: Path, data: dict, item_id: str) -> list[str]:
    if not data["design"]["sha256"]:
        return ["next: design"]
    if design.changed_after_approval(folder, data):
        return ["next: design (changed after approval)"]
    if not data["batches"]:
        return ["next: plan"]
    lines = []
    earlier_done = True
    for batch in data["batches"]:
        for unit_id in batch:
            record = data["units"].get(unit_id)
            if record is None or record.get("left"):
                continue  # a unit the user left is settled; later batches still wait
            status = record["status"]
            if status == "TODO" and (earlier_done or record.get("extra")):
                lines.append("next: %s start" % unit_id)
            elif status == "IMPLEMENTING":
                lines.append("next: %s implement" % unit_id)
            elif status == "IN_QA":
                lines.append("next: %s qa (attempt %d)" % (unit_id, record["qa_attempts"] + 1))
            elif status == "FIXING":
                lines.append("next: %s fix (round %d)" % (unit_id, record["fix_rounds"] + 1))
            elif status == "PASSED":
                lines.append("next: %s commit" % unit_id)
            elif status == "COMMITTED" and record["worktree"] and not record["integrated"]:
                resolver = state.resolver_of(data, unit_id)
                lines.append("next: %s integrate" % unit_id
                             + (" --superseded-by %s" % resolver if resolver else ""))
            elif status == "BLOCKED":
                lines.append("next: %s blocked — %s" % (unit_id, record["block_reason"]))
        earlier_done = earlier_done and all(
            design.finished(data["units"][u]) for u in batch if u in data["units"])
    if lines:
        return lines
    return ["next: close" if (folder / "report.md").is_file() else "next: report"]


def resume_lines(cwd: Path, home: Path, item_id: Optional[str]) -> list[str]:
    """Listing mode (no id) never raises. With an id, an unknown item raises GeonKitError."""
    if item_id:
        folder = state.find_item_dir(cwd, item_id)
        return _next_lines(folder, state.load(folder), item_id)
    try:
        root = str(paths.repo_main_root(cwd))
        found = [m for m in items.ALL(home)
                 if m.get("project") == root and m.get("status") in ("IN_PROGRESS", "BLOCKED")]
    except (GeonKitError, OSError, ValueError):
        return [NONE]
    return ["%s %s %s" % (m["id"], m["status"], m.get("title", "")) for m in found] or [NONE]


def _resume(args) -> int:
    print("\n".join(resume_lines(args.repo, paths.home(args.home), args.id)))
    return 0


def register_resume(subparsers) -> None:
    p = subparsers.add_parser("resume-info", help="what to do next")
    p.add_argument("id", nargs="?")
    p.set_defaults(func=_resume)
