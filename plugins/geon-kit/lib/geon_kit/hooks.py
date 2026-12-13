from __future__ import annotations

import json
import os
import posixpath
import re
import subprocess
import sys
from pathlib import Path
from typing import Optional

from . import gate, gitutil, limits, mdfront, paths, profile, protect, report, shellparse, state, errors

SKILL = Path(__file__).resolve().parents[2] / "skills" / "working-rules" / "SKILL.md"
FALLBACK_RULES = "# geon-kit working rules"
DISCARD_LIST_MAX = 20
POWERSHELL_REASON = ("geon-kit 게이트는 Bash 도구의 명령만 읽습니다. 이 명령(%s)은 PowerShell 도구가 "
                     "아니라 Bash 도구로, Bash 문법으로 다시 실행하세요.")
KIND_NAMES = {"commits": "커밋", "pushes": "push", "waivers": "예외 허용(waiver add)",
              "discards": "단위 버리기(unit discard)",
              "resets": "조치 횟수 초기화(unit unblock --reset-rounds)"}


def _emit(payload: dict) -> None:
    # ASCII-only JSON, so the Korean reasons survive any locale of the hook process.
    sys.stdout.write(json.dumps(payload))


def _decide(decision: str, reason: str) -> None:
    _emit({"hookSpecificOutput": {"hookEventName": "PreToolUse",
                                  "permissionDecision": decision,
                                  "permissionDecisionReason": reason}})


def _read_input() -> Optional[dict]:
    try:
        stream = getattr(sys.stdin, "buffer", None)  # bytes: the input is UTF-8 whatever the locale
        data = json.loads(stream.read() if stream is not None else sys.stdin.read())
    except Exception:
        return None
    return data if isinstance(data, dict) else None


def _unresolvable(hint: Optional[str]) -> bool:
    """A folder hint that still holds a variable or a command substitution."""
    return hint is not None and ("$" in hint or "`" in hint)


def _folder(hint: Optional[str], cwd: Path) -> Optional[Path]:
    """The folder a command runs in: `hint` (from `cd`, `-C`, `--repo`) taken from the
    session's `cwd`; None when the hint cannot be resolved."""
    if hint is None:
        return cwd
    if _unresolvable(hint):
        return None
    return Path(os.path.normpath(os.path.join(str(cwd), paths.native(hint))))


# ---- commits ----

def _deny_reason(item: str, unit: str, status: str) -> str:
    if status == "PASSED":
        return ("진행 중인 단위 %s-%s(PASSED)가 있는 작업 트리입니다. 직접 커밋하지 말고 "
                "'geon-kit unit commit %s %s -m …'을 쓰세요." % (item, unit, item, unit))
    if status == "BLOCKED":
        return ("막힌 단위 %s-%s(BLOCKED)의 변경이 이 작업 트리에 남아 있습니다. 직접 커밋하지 말고 "
                "사용자에게 알리세요. 이어서 할지, 치워 둘지(park), 버릴지(discard)는 사용자가 "
                "정합니다." % (item, unit))
    return ("진행 중인 단위 %s-%s(%s)가 있는 작업 트리입니다. 이 단위는 아직 QA를 통과하지 "
            "않았으므로 통과할 때까지 이 작업 트리에서는 아무것도 커밋할 수 없습니다. 직접 커밋하지 "
            "말고 사용자에게 알리세요." % (item, unit, status))


def _blocked_commit(hints: list, cwd: Path) -> Optional[str]:
    """The deny reason when the session's work tree, or a tree a commit names, has a
    unit that must finish first."""
    tops = []
    for hint in [None] + list(hints):
        folder = _folder(hint, cwd)
        if folder is None or not folder.is_dir():
            continue
        try:
            top = gitutil.toplevel(folder)
        except Exception:
            continue
        if top in tops:
            continue
        tops.append(top)
        found = gate.blocking_unit(top)
        if found:
            return _deny_reason(*found)
    return None


def _unknown_tree_reason(hints: list) -> Optional[str]:
    unknown = [hint for hint in hints if _unresolvable(hint)]
    if not unknown:
        return None
    return ("커밋이 실행될 작업 트리를 알 수 없습니다(%s). 진행 중인 단위가 있는 작업 트리라면 "
            "직접 커밋할 수 없으니, 어느 작업 트리인지 확인한 뒤에만 승인하세요." % ", ".join(unknown))


# ---- pushes ----

def _branch(folder: Optional[Path]) -> str:
    try:
        return gitutil.current_branch(folder) if folder is not None else ""
    except Exception:
        return ""


def _protected(folder: Optional[Path]) -> list:
    try:
        return profile.protected(folder)
    except Exception:
        return ["main", "master"]


def _push_reason(pushes: list, cwd: Path) -> str:
    """Names every branch the pushes write to; warns when one is protected, or when
    one cannot be named (it may be protected)."""
    labels, names, warn = [], [], False
    for push in pushes:
        folder = _folder(push["dir"], cwd)
        if push["tool"] == "gh":
            labels.append("gh %s, " % " ".join(push["args"][:2]))
            targets = ["HEAD"]
        elif push["args"] is None:
            targets = ["?"]
        else:
            targets = shellparse.push_targets(push["args"])
        protected = _protected(folder)
        for target in targets:
            if target == "HEAD":
                target = _branch(folder) or "?"
            if target in protected or target in ("--all", "--mirror", "?") \
                    or _unresolvable(target):
                warn = True
            if target not in names:
                names.append(target)
    reason = ("원격으로 내보내는 명령입니다 (%s브랜치: %s). push는 사용자의 지시가 있을 때만 합니다."
              % ("".join(labels), ", ".join(names)))
    return reason + (" 경고: 보호 브랜치입니다." if warn else "")


# ---- approvals ----

def _waiver_reason(waivers: list) -> str:
    return "예외 허용은 사용자만 할 수 있습니다: " + "; ".join(
        "%s — %s" % (w["target"] or w["item"], w["reason"]) for w in waivers)


def _porcelain(folder: Path) -> list:
    done = subprocess.run(["git", "-c", "core.quotePath=false", "status", "--porcelain"],
                          cwd=str(folder), capture_output=True, text=True, encoding="utf-8")
    if done.returncode != 0:
        raise RuntimeError(done.stderr.strip())
    return [line.strip() for line in done.stdout.splitlines() if line.strip()]


def _discard_detail(entry: dict, cwd: Path) -> Optional[str]:
    """What `unit discard` deletes, from the unit's record (found as the command finds
    it); None when the record cannot be found."""
    try:
        folder = state.find_item_dir(_folder(entry["dir"], cwd), entry["item"])
        record = state.unit_record(state.load(folder), entry["unit"])
        if record.get("parked"):
            return "치워 둔 변경(stash)만 버리고 작업 트리는 건드리지 않습니다"
        if record.get("worktree"):
            return "단위의 worktree(%s)와 브랜치(%s)를 지웁니다" % (record["location"],
                                                              record["branch"])
        location = Path(record["location"])
        entries = _porcelain(location)
        if not entries:
            return "%s에는 지울 변경이 없습니다" % location
        shown = ", ".join(entries[:DISCARD_LIST_MAX])
        if len(entries) > DISCARD_LIST_MAX:
            shown += " 외 %d개" % (len(entries) - DISCARD_LIST_MAX)
        return "%s에서 지워지는 것: %s" % (location, shown)
    except Exception:
        return None


def _discard_reason(discards: list, cwd: Path) -> str:
    parts = []
    for entry in discards:
        detail = _discard_detail(entry, cwd)
        parts.append("%s %s" % (entry["item"], entry["unit"]) + (" — " + detail if detail else ""))
    return "막힌 단위의 변경을 버립니다(되돌릴 수 없음): " + "; ".join(parts)


def _reset_reason(resets: list) -> str:
    return ("조치 %d회 한도를 다시 엽니다(조치 횟수를 0으로 되돌림): %s. 사용자가 다시 시도하기로 "
            "정했을 때만 승인하세요." % (limits.MAX_FIX_ROUNDS,
                                    "; ".join("%s %s" % (r["item"], r["unit"]) for r in resets)))


def _gated(found: dict) -> bool:
    return any(found[key] for key in shellparse.GATED)


def _ask_reasons(found: dict, cwd: Path) -> list:
    """Every gated thing in the command, so the user approves all of it at once."""
    if found["unreadable"]:
        if not _gated(found):
            return []
        kinds = ", ".join(KIND_NAMES[key] for key in shellparse.GATED if found[key])
        return ["geon-kit이 이 명령을 끝까지 읽지 못했습니다(따옴표, 괄호나 here-document가 닫히지 "
                "않음). 들어 있을 수 있는 것: %s. 명령을 확인한 뒤에만 승인하세요." % kinds]
    reasons = [_unknown_tree_reason(found["commits"])]
    if found["pushes"]:
        reasons.append(_push_reason(found["pushes"], cwd))
    if found["waivers"]:
        reasons.append(_waiver_reason(found["waivers"]))
    if found["discards"]:
        reasons.append(_discard_reason(found["discards"], cwd))
    if found["resets"]:
        reasons.append(_reset_reason(found["resets"]))
    return [reason for reason in reasons if reason]


# ---- writes in Bash commands ----

def _write_text(write: dict) -> str:
    """A Bash write target as written, taken from its folder (`cd`) when relative."""
    path = paths.native(write["path"])
    if write["dir"] is None or os.path.isabs(path):
        return path
    return os.path.join(paths.native(write["dir"]), path)


def _write_target(write: dict, cwd: Path) -> Optional[Path]:
    """The file a Bash write names; None when a variable or a substitution is left.
    `..` in the file's own path is not folded: the kernel resolves it after symbolic
    links, as `protect.classify` does."""
    if _unresolvable(write["path"]):
        return None
    path = paths.native(write["path"])
    if os.path.isabs(path):
        return Path(path)
    folder = _folder(write["dir"], cwd)
    return None if folder is None else Path(os.path.join(str(folder), path))


def _unresolved_text(write: dict, cwd: Path, home: Optional[Path]) -> str:
    """The text an unresolved write target is judged by. In a folder that is free to
    write (the work tree, or a worktree its agent `cd`s into) it is the path alone,
    unless the path climbs out with `..`; in a record folder, or one that cannot be
    resolved, the folder stays in the text, so a variable path there still names the
    space."""
    path = paths.native(write["path"])
    if os.path.isabs(path):
        return path
    folder = _folder(write["dir"], cwd)
    if folder is None:
        return _write_text(write)
    if ".." not in Path(path).parts and protect.classify(folder, home)[0] == protect.FREE:
        return path
    return os.path.join(str(folder), path)


def _names_a_space(text: str, home: Optional[Path]) -> bool:
    """Whether a write target's text points at a project space or the personal space."""
    if ".geon-kit" in text.lower() or "GEON_KIT_HOME" in text:
        return True
    try:
        personal = str(home if home is not None else protect.personal_space()).rstrip(os.sep)
    except Exception:
        return False
    # normcase: on Windows either slash and any letter case name the same folder.
    text, personal = os.path.normcase(text), os.path.normcase(personal)
    return bool(personal) and (text == personal or text.startswith(personal + os.sep))


def _same_file(target: Path) -> str:
    """A key equal for two spellings of one file (`./`, `..`, links, letter case)."""
    return os.path.realpath(str(target)).lower()


def _creates(write: dict, target: Path, files: list) -> bool:
    """An overwrite that only creates an append-only record: nothing is at the path yet
    and no other write of the command (`files`: each write's `_same_file` key) touches
    it, so no earlier content can be lost (ruling WG-R5, as `pre_write` allows creating
    a missing record)."""
    return (write["mode"] == "overwrite" and not os.path.lexists(str(target))
            and files.count(_same_file(target)) == 1)


def _source_name(source: str) -> Optional[str]:
    """The name a `cp`/`mv` source gets inside a destination folder; None when it
    cannot be read from the text: a variable, a trailing `/` (BSD `cp -r` reads it as
    "the folder's contents"), or anything the shell may expand into other names (a
    brace, which can open before a `/` and end in any record's name, a glob, a `~`
    not at the start)."""
    if (_unresolvable(source) or source.endswith("/")
            or any(char in source for char in "{*?[") or "~" in source[1:]):
        return None
    name = os.path.basename(source)
    return None if name in ("", ".", "..") else name


def _into_folders(writes: list, cwd: Path) -> list:
    """`writes` with each `cp`/`mv` into an existing folder replaced by the files it
    puts there (`<folder>/<source name>`), so that the files are judged rather than the
    folder. When a source name cannot be read, the folder itself stays the target."""
    out = []
    for write in writes:
        sources = write.get("sources") or []
        names = [_source_name(source) for source in sources]
        target = _write_target(write, cwd) if sources and None not in names else None
        if target is None or not os.path.isdir(str(target)):
            out.append(write)
            continue
        out.extend(dict(write, path=posixpath.join(write["path"], name), sources=None)
                   for name in names)
    return out


def _judge_writes(writes: list, cwd: Path, home: Optional[Path]) -> tuple:
    denials, unknown = [], []
    writes = _into_folders(writes, cwd)
    targets = [_write_target(write, cwd) for write in writes]
    files = [_same_file(target) for target in targets if target is not None]
    for write, target in zip(writes, targets):
        if target is None:
            text = _unresolved_text(write, cwd, home)
            if _names_a_space(text, home) and text not in unknown:
                unknown.append(text)
            continue
        verdict, kind = protect.classify(target, home)
        if verdict == protect.APPEND and (write["mode"] == "append"
                                          or _creates(write, target, files)):
            continue
        if verdict in (protect.DENY, protect.APPEND):
            reason = protect.deny_reason(target, kind)
            if reason not in denials:
                denials.append(reason)
    asks = []
    if unknown:
        asks.append("geon-kit 기록 폴더를 가리키는 쓰기 대상을 풀 수 없습니다: %s. 명령을 확인한 "
                    "뒤에만 승인하세요." % ", ".join(unknown))
    return denials, asks


def _write_reasons(writes: list, cwd: Path, home: Optional[Path]) -> tuple:
    """(deny reasons, ask reasons) for the files a Bash command writes: a command-owned
    record is denied, and so is an append-only one written other than by appending,
    unless the write only creates it; a target left unresolved asks only when its text
    names a geon-kit space. On an internal error it asks when a target points at a
    space, and stays silent otherwise."""
    try:
        return _judge_writes(writes, cwd, home)
    except Exception as exc:
        if any(_names_a_space(os.path.join(str(cwd), _write_text(write)), home)
               for write in writes):
            return [], ["geon-kit 쓰기 보호 오류: %s" % (getattr(exc, "message", None) or exc)]
        return [], []


def pre_bash(args) -> int:
    found, denials, asks = None, [], []
    try:
        data = _read_input()
        command = ((data or {}).get("tool_input") or {}).get("command")
        if not isinstance(command, str) or not command:
            return 0
        cwd = Path((data or {}).get("cwd") or os.getcwd())
        found = shellparse.find(command)
        home = Path(args.home).expanduser() if args.home else None
        denials, asks = _write_reasons(found["writes"], cwd, home)
        if found["commits"]:
            reason = _blocked_commit(found["commits"], cwd)
            if reason:
                denials = [reason] + denials
        if denials:
            _decide("deny", "\n".join(denials))
            return 0
        reasons = _ask_reasons(found, cwd) + asks
        if reasons:
            _decide("ask", "\n".join(reasons))
    except Exception as exc:
        try:
            if denials:
                _decide("deny", "\n".join(denials))
            elif found and (_gated(found) or asks):
                _decide("ask", "\n".join(["geon-kit 게이트 오류: %s"
                                          % (getattr(exc, "message", None) or exc)] + asks))
        except Exception:
            pass
    return 0


# ---- PowerShell tool (Windows) ----

_KIT_PROGRAM = re.compile(r"""(?:^|[\s"'/\\])geon-kit(?:\.exe)?(?=$|[\s"';|&)])""")


def _runs_kit(command: str) -> bool:
    """Whether a command line names the geon-kit program (`…/bin/geon-kit`) as a word."""
    return bool(_KIT_PROGRAM.search(command))


def _powershell_reasons(command: str, cwd: Path, home: Optional[Path]) -> list:
    """What in a PowerShell tool call belongs in the Bash tool: the gates read Bash
    commands only, so a commit, push, user-only approval, geon-kit command or anything
    that names a geon-kit space is sent back there."""
    found = shellparse.find(command)  # PowerShell's plain commands read as a shell's do
    reasons = []
    gated = [KIND_NAMES[key] for key in shellparse.GATED if found[key]]
    if gated:
        reasons.append(", ".join(gated))
    if _runs_kit(command):
        reasons.append("geon-kit 명령")
    if _mentions_a_space(command, home) or any(
            _names_a_space(os.path.join(str(cwd), _write_text(write)), home)
            for write in found["writes"]):
        reasons.append("geon-kit 기록을 건드리는 명령")
    return reasons


def _mentions_a_space(command: str, home: Optional[Path]) -> bool:
    """Whether a command line's text names a project space or the personal space
    anywhere in it (PowerShell cmdlets write files the shell reading cannot see)."""
    if ".geon-kit" in command.lower() or "GEON_KIT_HOME" in command:
        return True
    try:
        personal = str(home if home is not None else protect.personal_space()).rstrip("\\/")
    except Exception:
        return False
    return bool(personal) and os.path.normcase(personal) in os.path.normcase(command)


def pre_powershell(args) -> int:
    """Denies a PowerShell tool call that a Bash call would have gated, naming the Bash
    tool instead. On an internal error it asks when the text may hold such a command."""
    command = None
    try:
        data = _read_input()
        command = ((data or {}).get("tool_input") or {}).get("command")
        if not isinstance(command, str) or not command:
            return 0
        cwd = Path((data or {}).get("cwd") or os.getcwd())
        home = Path(args.home).expanduser() if args.home else None
        reasons = _powershell_reasons(command, cwd, home)
        if reasons:
            _decide("deny", POWERSHELL_REASON % " / ".join(reasons))
    except Exception as exc:
        try:
            if command and any(word in command.lower() for word in ("git", "gh ", "geon-kit")):
                _decide("ask", "geon-kit 게이트 오류: %s" % (getattr(exc, "message", None) or exc))
        except Exception:
            pass
    return 0


# ---- writes to the records ----

def _only_appends(tool: Optional[str], tool_input: dict, target: Path) -> bool:
    """Whether the tool call leaves an append-only record's current content as it is and
    only adds to its end. A missing file counts as appending. An edit whose `old_string`
    is not literally in the content does not: the Edit tool may still match it (quotes,
    dashes and line endings normalised) and rewrite the record (ruling WG-R2)."""
    if not target.exists():
        return True
    if tool not in ("Write", "Edit", "MultiEdit"):
        return False
    with open(str(target), encoding="utf-8", newline="") as handle:
        current = handle.read()
    if tool == "Write":
        return protect.appends_only(current, tool_input["content"])
    result = current
    for edit in tool_input["edits"] if tool == "MultiEdit" else [tool_input]:
        old, new = edit["old_string"], edit["new_string"]
        if old not in result:
            return False
        result = result.replace(old, new, -1 if edit.get("replace_all") else 1)
    return protect.appends_only(current, result)


def pre_write(args) -> int:
    """Denies a write-tool call to a command-owned record, or one that rewrites an
    append-only record. On an internal error it asks when the record was already
    found protected or, before a verdict, when the path's text names a space; it stays
    silent otherwise."""
    verdict, text, home = None, "", None
    try:
        home = Path(args.home).expanduser() if args.home else None
        data = _read_input() or {}
        tool_input = data.get("tool_input")
        if not isinstance(tool_input, dict):
            return 0
        named = tool_input.get("file_path") or tool_input.get("notebook_path")
        if not isinstance(named, str) or not named:
            return 0
        text = os.path.join(str(data.get("cwd") or ""), paths.native(named))
        # The tools fold `..` in the text before writing, so the guard does too, before
        # `classify` resolves symbolic links.
        target = Path(os.path.normpath(os.path.join(data.get("cwd") or os.getcwd(),
                                                    paths.native(named))))
        verdict, kind = protect.classify(target, home)
        if verdict == protect.FREE:
            return 0
        if verdict == protect.APPEND and _only_appends(data.get("tool_name"), tool_input, target):
            return 0
        _decide("deny", protect.deny_reason(target, kind))
    except Exception as exc:
        try:
            if verdict not in (None, protect.FREE) or (
                    verdict is None and text and _names_a_space(text, home)):
                _decide("ask", "geon-kit 쓰기 보호 오류: %s" % (getattr(exc, "message", None) or exc))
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


def _windows_text() -> str:
    """How KIT runs on Windows, where `python3` is often the Microsoft Store placeholder:
    the Python that runs this hook, and the Bash tool rather than the PowerShell one."""
    if os.name != "nt":
        return ""
    kit = '"%s" "%s"' % (Path(sys.executable).as_posix(),
                         (Path(__file__).resolve().parents[2] / "bin" / "geon-kit").as_posix())
    return ("\n\n## geon-kit on this computer (Windows)\n\n"
            "Here `KIT` is `%s`, not `python3 …`: write that prefix literally in every geon-kit "
            "command and every agent prompt that names KIT. Run git, gh and KIT commands with the "
            "Bash tool, never the PowerShell tool: geon-kit's gates read Bash commands only, and "
            "they refuse a commit, a push, a KIT command or a write to the records sent through "
            "PowerShell." % kit)


def _context(cwd: Path, home: Path) -> str:
    rules = _rules_text() + _windows_text()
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
            text = _rules_text() + _windows_text()
        _emit({"hookSpecificOutput": {"hookEventName": "SessionStart", "additionalContext": text}})
    except Exception:
        pass
    return 0


def register(subparsers) -> None:
    p = subparsers.add_parser("hook", help="hooks run by Claude Code")
    sub = p.add_subparsers(dest="hook_command", metavar="HOOK")
    sub.add_parser("pre-bash", help="gate raw commits, pushes and the user-only approvals"
                   ).set_defaults(func=pre_bash)
    sub.add_parser("pre-write", help="guard the records only geon-kit commands write"
                   ).set_defaults(func=pre_write)
    sub.add_parser("pre-powershell", help="send gated PowerShell commands to the Bash tool"
                   ).set_defaults(func=pre_powershell)
    sub.add_parser("session-start", help="inject the standing rules").set_defaults(
        func=session_start)
