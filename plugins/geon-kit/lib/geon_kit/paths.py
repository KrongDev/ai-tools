from __future__ import annotations

import functools
import os
import re
import subprocess
from datetime import datetime
from pathlib import Path
from typing import Optional

from . import GeonKitError, write_text


def expand_home(text: str) -> str:
    """`text` with a leading `~` expanded. On Windows this is the shell's HOME when one is
    set (Git Bash's `~`), else the user profile as Python reads `~` there."""
    if os.name == "nt" and os.environ.get("HOME") and (
            text == "~" or text.startswith(("~/", "~\\"))):
        return os.environ["HOME"] + text[1:]
    return os.path.expanduser(text)


def home(override: Optional[str]) -> Path:
    raw = override or os.environ.get("GEON_KIT_HOME") or str(Path.home() / ".geon-kit")
    path = Path(native(raw))
    path.mkdir(parents=True, exist_ok=True)
    return path


_GIT_BASH_DRIVE = re.compile(r"^/([A-Za-z])(?=/|$)")


def native(text: str) -> str:
    """A path as a shell command or a tool wrote it, in this system's form: `~`
    expanded and, on Windows, a Git Bash path (`/c/Users/…`, `/tmp/…`) turned into a
    Windows one (`C:/Users/…`)."""
    text = expand_home(text)
    if os.name != "nt" or not text.startswith("/") or text.startswith("//"):
        return text
    match = _GIT_BASH_DRIVE.match(text)
    if match:
        return match.group(1).upper() + ":" + (text[match.end():] or "/")
    return _cygpath(text)


@functools.lru_cache(maxsize=None)
def _cygpath(text: str) -> str:
    """Git Bash's own reading of a root path other than a drive (`/tmp`, `/usr`), or
    the text unchanged when cygpath cannot tell."""
    try:
        done = subprocess.run(["cygpath", "-m", text], capture_output=True, text=True,
                              encoding="utf-8", timeout=5)
    except (OSError, subprocess.SubprocessError):
        return text
    out = done.stdout.strip()
    return out if done.returncode == 0 and out else text


def now() -> str:
    return os.environ.get("GEON_KIT_NOW") or datetime.now().replace(microsecond=0).isoformat()


def today() -> str:
    return now()[:10]


def repo_main_root(cwd: Path) -> Path:
    try:
        done = subprocess.run(["git", "rev-parse", "--git-common-dir"],
                              cwd=str(cwd), capture_output=True, text=True, encoding="utf-8")
    except (OSError, NotADirectoryError) as exc:
        raise GeonKitError("cannot run git: %s" % exc)
    if done.returncode != 0:
        raise GeonKitError("not inside a git repository: %s" % cwd)
    return (Path(cwd) / done.stdout.strip()).resolve().parent


def project_space(cwd: Path, create: bool = False) -> Path:
    space = repo_main_root(cwd) / ".geon-kit"
    if create:
        space.mkdir(parents=True, exist_ok=True)
        ignore = space / ".gitignore"
        if not ignore.exists():
            write_text(ignore, "*\n")
    return space


def item_dir(cwd: Path, item_id: str) -> Path:
    return project_space(cwd) / "items" / item_id


def project_name(cwd: Path) -> str:
    return repo_main_root(cwd).name
