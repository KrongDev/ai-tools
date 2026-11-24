from __future__ import annotations

import json
import os
import sys
from pathlib import Path
from typing import Optional

from . import gate, gitutil, limits, mdfront, paths, profile, report, shellparse, errors

SKILL = Path(__file__).resolve().parents[2] / "skills" / "working-rules" / "SKILL.md"
FALLBACK_RULES = "# geon-kit working rules"


def _emit(payload: dict) -> None:
    sys.stdout.write(json.dumps(payload, ensure_ascii=False))


def _decide(decision: str, reason: str) -> None:
    _emit({"hookSpecificOutput": {"hookEventName": "PreToolUse",
                                  "permissionDecision": decision,
                                  "permissionDecisionReason": reason}})


def _read_input() -> Optional[dict]:
    try:
        data = json.loads(sys.stdin.read())
    except Exception:
        return None
    return data if isinstance(data, dict) else None


def _commit_dir(hint: Optional[str], cwd: Path) -> Path:
    if hint:
        candidate = cwd / os.path.expanduser(hint)
        if candidate.is_dir():
            return candidate
    return cwd


def _blocked_commit(hints: list, cwd: Path) -> Optional[str]:
    for hint in hints:
        try:
            top = gitutil.toplevel(_commit_dir(hint, cwd))
        except Exception:
            continue
        found = gate.blocking_unit(top)
        if found:
            item, unit, status = found
            return ("진행 중인 단위 %s-%s(%s)가 있는 작업 트리입니다. 직접 커밋하지 말고 "
                    "'geon-kit unit commit %s %s -m …'을 쓰세요." % (item, unit, status, item, unit))
    return None


def _push_reason(cwd: Path) -> str:
    try:
        branch = gitutil.current_branch(cwd)
    except Exception:
        branch = ""
    reason = ("원격으로 내보내는 명령입니다 (브랜치: %s). push는 사용자의 지시가 있을 때만 합니다."
              % (branch or "?"))
    if branch:
        try:
            protected = profile.protected(cwd)
        except Exception:
            protected = ["main", "master"]
        if branch in protected:
            reason += " 경고: 보호 브랜치입니다."
    return reason


def pre_bash(args) -> int:
    found = None
    try:
        data = _read_input()
        command = ((data or {}).get("tool_input") or {}).get("command")
        if not isinstance(command, str) or not command:
            return 0
        cwd = Path((data or {}).get("cwd") or os.getcwd())
        found = shellparse.find(command)
        if found["commits"]:
            reason = _blocked_commit(found["commits"], cwd)
            if reason:
                _decide("deny", reason)
                return 0
        if found["pushes"]:
            _decide("ask", _push_reason(cwd))
        elif found["waivers"]:
            _decide("ask", "예외 허용은 사용자만 할 수 있습니다: " + "; ".join(
                "%s — %s" % (w["target"] or w["item"], w["reason"]) for w in found["waivers"]))
        elif found["discards"]:
            _decide("ask", "막힌 단위의 변경을 버립니다(되돌릴 수 없음): "
                    + "; ".join("%s %s" % pair for pair in found["discards"]))
    except Exception as exc:
        if found and (found["commits"] or found["pushes"]):
            try:
                _decide("ask", "geon-kit 게이트 오류: %s" % (getattr(exc, "message", None) or exc))
            except Exception:
                pass
    return 0


def _rules_text() -> str:
    try:
        _, body = mdfront.read(SKILL)
        body = body.strip()
        return body or FALLBACK_RULES
    except Exception:
        return FALLBACK_RULES


def _context(cwd: Path, home: Path) -> str:
    rules = _rules_text()
    in_repo, project = True, None
    try:
        gitutil.toplevel(cwd)
        project = paths.project_name(cwd)
    except Exception:
        in_repo = False
    work = ""
    if in_repo:
        lines = report.resume_lines(cwd, home, None)
        if lines and lines != [report.NONE]:
            work = ("\n\n## Work in progress here\n\n" + "\n".join(lines)
                    + "\n\nResume with /geon-kit:resume %s." % lines[0].split()[0])
    budget = limits.GUARD_DIGEST_MAX_CHARS
    while True:
        guards = errors.digest(home, project, budget) if budget > 0 else ""
        text = rules + ("\n\n## Guards for this project\n\n" + guards if guards else "") + work
        if len(text) <= limits.SESSION_CONTEXT_MAX_CHARS or budget <= 0:
            break
        budget = max(0, budget - max(1, len(text) - limits.SESSION_CONTEXT_MAX_CHARS))
    return text[:limits.SESSION_CONTEXT_MAX_CHARS]


def session_start(args) -> int:
    try:
        data = _read_input() or {}
        try:
            text = _context(Path(data.get("cwd") or os.getcwd()), paths.home(args.home))
        except Exception:
            text = _rules_text()
        _emit({"hookSpecificOutput": {"hookEventName": "SessionStart", "additionalContext": text}})
    except Exception:
        pass
    return 0


def register(subparsers) -> None:
    p = subparsers.add_parser("hook", help="hooks run by Claude Code")
    sub = p.add_subparsers(dest="hook_command", metavar="HOOK")
    sub.add_parser("pre-bash", help="gate raw commits, pushes, waivers, discards").set_defaults(
        func=pre_bash)
    sub.add_parser("session-start", help="inject the standing rules").set_defaults(
        func=session_start)
