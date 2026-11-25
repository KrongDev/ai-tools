from __future__ import annotations

from pathlib import Path

from . import GeonKitError, design, errors, gitutil, limits, paths, profile, state

RULES = [
    "- Do not commit or push. The orchestrator commits after QA passes.",
    "- Code and its tests go together. Do not delete or weaken a test to make it pass.",
    "- Stay inside this unit. Do not change anything the unit does not need.",
    "- If something is unclear, stop and ask instead of guessing.",
    "- Mark what you could not check as UNVERIFIED:, what stopped you as BLOCKED:, "
    "what you assumed as ASSUMPTION:.",
]


def _where(cwd: Path, data: dict, record: dict) -> str:
    directory = record["location"] or str(gitutil.toplevel(cwd))
    branch = record["branch"] if record.get("worktree") else data["branch"]
    return "- Directory: %s\n- Branch: %s" % (directory, branch)


def _answers(unit_dir: Path) -> str:
    """The user's answers to this unit's questions (`unit answer`); they bind like the
    rest of the brief."""
    path = unit_dir / "answers.md"
    text = path.read_text(encoding="utf-8").strip() if path.is_file() else ""
    return text or "(none)"


def _guards(cwd: Path, home: Path, unit_text: str) -> str:
    found = errors.guards_for(home, paths.project_name(cwd), unit_text, limits.BRIEF_MAX_GUARDS)
    if not found:
        return "(none)"
    return "\n".join("- %s [%s] %s" % (g["guard_id"], g["scope"], g["guard"]) for g in found)


def _checks(cwd: Path) -> str:
    if not profile.path(cwd).is_file():
        return "(profile missing)"
    meta = profile.load(cwd)
    lines = ["- check.%s: %s" % (name, command) for name, command in profile.checks(meta)]
    integration = meta.get("check.integration", "").strip()
    if integration:
        lines.append("- check.integration: %s" % integration)
    conventions = meta.get("conventions", "").strip()
    if conventions:
        lines.append("- conventions: %s" % conventions)
    return "\n".join(lines) if lines else "(none)"


def _records(item_dir: Path, unit_dir: Path) -> str:
    return "\n".join(["- impl: %s" % (unit_dir / "impl.md"),
                      "- qa: %s" % (unit_dir / "qa.md"),
                      "- fix: %s" % (unit_dir / "fix-<n>.md"),
                      "- evidence: %s/" % (unit_dir / "evidence"),
                      "- baseline: %s/" % (item_dir / "baseline"),
                      "- waivers: %s" % (item_dir / "waivers.md")])


def _compose(title: str, parts: list[tuple[str, str]]) -> str:
    body = "".join("\n## %s\n\n%s\n" % (name, text) for name, text in parts)
    return "%s\n%s" % (title, body)


def write(cwd: Path, home: Path, item_id: str, unit_id: str) -> Path:
    folder = state.find_item_dir(cwd, item_id)
    with state.locked(folder):
        data = state.load(folder)
        design.require_approved(folder, data)
        if not data["batches"]:
            raise GeonKitError("plan is not checked")
        record = state.unit_record(data, unit_id)
        design_text = (folder / "design.md").read_text(encoding="utf-8")
        plan_text = (folder / "plan.md").read_text(encoding="utf-8")
        unit_text = design.unit_section(design_text, unit_id) if not record.get("extra") else ""
        unit_dir = folder / "units" / unit_id
        plan_part = design.unit_section(plan_text, unit_id)
        if record.get("extra"):
            note = unit_dir / "note.md"
            unit_text = note.read_text(encoding="utf-8").strip() if note.is_file() else ""
            plan_part = "(integration fix: see This unit)"
        (unit_dir / "evidence").mkdir(parents=True, exist_ok=True)
        text = _compose("# Brief — %s %s %s" % (item_id, unit_id, record["title"]), [
            ("Where to work", _where(cwd, data, record)),
            ("Scope", design.sections(design_text).get("범위", "")),
            ("This unit", unit_text),
            ("Plan for this unit", plan_part),
            ("Answers", _answers(unit_dir)),
            ("Guards", _guards(cwd, home, unit_text)),
            ("Checks", _checks(cwd)),
            ("Records", _records(folder, unit_dir)),
            ("Rules", "\n".join(RULES)),
        ])
        target = unit_dir / "brief.md"
        target.write_text(text, encoding="utf-8")
    return target
