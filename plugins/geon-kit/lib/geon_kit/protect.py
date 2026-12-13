from __future__ import annotations

import os
import re
import shlex
from pathlib import Path
from typing import Optional

from . import paths

# Which geon-kit records a session may write with its own tools. Inside a project
# space only the files the flow writes are open; everything else there, and the whole
# personal space, is written by geon-kit commands only.

FREE = "free"
APPEND = "append"
DENY = "deny"

SPACE = ".geon-kit"
_ITEM = re.compile(r"^W\d+$")
_UNIT = re.compile(r"^U\d+$")
_CARD = re.compile(r"^W.*\.md$")
_ITEM_RECORDS = re.compile(r"^(design|plan|report)\.md$|^(conflict|integration)-.+\.md$")
_UNIT_RECORDS = re.compile(r"^impl\.md$|^fix-\d+\.md$|^(recheck|commit-hook)-.+\.md$")
_ITEM_DENIED = {"state.json": "state", "waivers.md": "waivers"}
_UNIT_DENIED = {"brief.md": "brief", "answers.md": "answers", "note.md": "note"}
_ERRORLOG = ("errorlog.md", "guards.md")

_HOW = {
    "state": "geon-kit unit … / item … 명령으로만 바뀝니다.",
    "waivers": "예외는 geon-kit waiver add로만 기록합니다(사용자 승인 필요).",
    "baseline": "geon-kit baseline run으로만 만듭니다.",
    "brief": "geon-kit unit brief로만 만듭니다.",
    "answers": "geon-kit unit answer로만 기록합니다.",
    "note": "geon-kit unit add --note-file로만 만듭니다.",
    "evidence": "검사 근거는 geon-kit capture로만 남깁니다.",
    "archive": "따로 보관한 예전 기록은 고치지 않습니다.",
    "card": "작업 카드는 geon-kit item new / item status로만 바뀝니다.",
    "errorlog": "ErrorLog는 geon-kit error new / error recur로만 기록합니다.",
    "space": "geon-kit 명령으로만 바뀝니다.",
    "root": ("기록 공간과 그 .gitignore는 geon-kit profile check(프로필이 없을 때)와 item init이 "
             "만듭니다. 이 폴더에서 직접 쓸 수 있는 파일은 profile.md뿐입니다."),
    "item": ("geon-kit 명령으로만 바뀝니다. items/<ID>/에서 직접 쓸 수 있는 파일: design.md, "
             "plan.md, report.md, conflict-<U>.md, integration-<k>.md, ledger.md(덧붙이기만)."),
    "unit": ("geon-kit 명령으로만 바뀝니다. items/<ID>/units/<U>/에서 직접 쓸 수 있는 파일: "
             "impl.md, fix-<r>.md, recheck-<r>.md, commit-hook-<r>.md, qa.md(덧붙이기만)."),
}
_APPEND_HOW = ("이 파일은 덧붙이기만 됩니다. 기존 내용을 그대로 두고 끝에 덧붙이세요"
               "(예: Bash에서 cat >> %s <<'EOF').")


def personal_space() -> Path:
    """The personal space as `paths.home` names it, without creating it."""
    return Path(paths.native(os.environ.get("GEON_KIT_HOME") or str(Path.home() / SPACE)))


def _real(path: Path) -> Path:
    """`path` with its nearest existing ancestor resolved (symbolic links included) and
    the rest appended, then `..` and `.` folded."""
    current, rest = Path(path), []
    while not os.path.exists(str(current)) and current != current.parent:
        rest.append(current.name)
        current = current.parent
    return Path(os.path.normpath(os.path.join(os.path.realpath(str(current)), *reversed(rest))))


def _personal(rel: tuple) -> str:
    if len(rel) == 2 and rel[0] == "items" and _CARD.match(rel[1]):
        return "card"
    if rel[:1] == ("errors",) or (len(rel) == 1 and rel[0] in _ERRORLOG):
        return "errorlog"
    return "space"


def _unit(rel: tuple) -> tuple:
    """`rel` inside `items/W<n>/units/U<n>/`."""
    name = rel[0]
    if len(rel) == 1:
        if name == "qa.md":
            return APPEND, "qa"
        if _UNIT_RECORDS.match(name):
            return FREE, "record"
        if name in _UNIT_DENIED:
            return DENY, _UNIT_DENIED[name]
    if name == "evidence":
        return DENY, "evidence"
    if name.startswith(("earlier-fixes-", "discarded-")):
        return DENY, "archive"
    return DENY, "unit"


def _item(rel: tuple) -> tuple:
    """`rel` inside `items/W<n>/`."""
    name = rel[0]
    if len(rel) == 1:
        if name == "ledger.md":
            return APPEND, "ledger"
        if _ITEM_RECORDS.match(name):
            return FREE, "record"
        if name in _ITEM_DENIED:
            return DENY, _ITEM_DENIED[name]
    if name in ("baseline", "evidence"):
        return DENY, name
    if name == "units" and len(rel) >= 3 and _UNIT.match(rel[1]):
        return _unit(rel[2:])
    return DENY, "item"


def _project(rel: tuple) -> tuple:
    """`rel` inside a project space."""
    if rel == ("profile.md",):
        return FREE, "record"
    if len(rel) >= 2 and rel[0] == "worktrees":
        return FREE, "worktree"
    if len(rel) >= 3 and rel[0] == "items" and _ITEM.match(rel[1]):
        return _item(rel[2:])
    # The space itself and what lies directly in it (its `.gitignore`) are made by
    # the commands; deeper unlisted paths (an item folder itself) stay "space".
    return DENY, "root" if len(rel) <= 1 else "space"


def classify(path: Path, home: Optional[Path] = None) -> tuple:
    """(verdict, kind) for a write to the absolute `path`: the verdict is FREE, APPEND
    or DENY. `home` is the personal space (default: `personal_space()`), checked first.
    Creates nothing."""
    real = _real(path)
    personal = _real(home if home is not None else personal_space())
    if real == personal or personal in real.parents:
        return DENY, _personal(real.relative_to(personal).parts)
    # Any case: on a case-insensitive file system `.GEON-KIT` is the same folder.
    spaces = [index for index, part in enumerate(real.parts) if part.lower() == SPACE]
    if not spaces:
        return FREE, ""
    return _project(real.parts[spaces[-1] + 1:])


def appends_only(old: str, new: str) -> bool:
    return new.startswith(old)


def deny_reason(path: Path, kind: str) -> str:
    if kind in ("ledger", "qa"):
        # The example is a Bash command: Git Bash on Windows reads `C:/…` as it is.
        how = _APPEND_HOW % shlex.quote(Path(path).as_posix() if os.name == "nt" else str(path))
    else:
        how = _HOW.get(kind, _HOW["space"])
    return "geon-kit이 관리하는 기록입니다: %s. %s" % (path, how)
