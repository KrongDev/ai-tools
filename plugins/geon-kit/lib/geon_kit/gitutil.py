from __future__ import annotations

import subprocess
from pathlib import Path

from . import GeonKitError


def git(args: list[str], cwd: Path, check: bool = True) -> str:
    try:
        done = subprocess.run(["git", *args], cwd=str(cwd), capture_output=True,
                              text=True, encoding="utf-8")
    except (OSError, NotADirectoryError) as exc:
        raise GeonKitError("cannot run git: %s" % exc)
    if check and done.returncode != 0:
        detail = (done.stderr.strip().splitlines() or ["failed"])[-1]
        raise GeonKitError("git %s: %s" % (" ".join(args[:2]), detail))
    return done.stdout.strip()


def toplevel(cwd: Path) -> Path:
    return Path(git(["rev-parse", "--show-toplevel"], cwd))


def current_branch(cwd: Path) -> str:
    return git(["rev-parse", "--abbrev-ref", "HEAD"], cwd)


def head_sha(cwd: Path) -> str:
    return git(["rev-parse", "HEAD"], cwd)


def is_clean(cwd: Path) -> bool:
    """Ignored files do not count; untracked files do."""
    return git(["status", "--porcelain"], cwd) == ""
