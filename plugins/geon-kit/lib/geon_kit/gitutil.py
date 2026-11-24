from __future__ import annotations

import os
import shutil
import subprocess
import tempfile
from pathlib import Path

from . import GeonKitError


def git(args: list[str], cwd: Path, check: bool = True, env: dict | None = None) -> str:
    try:
        done = subprocess.run(["git", *args], cwd=str(cwd), capture_output=True,
                              text=True, encoding="utf-8", env=env)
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


def fingerprint(cwd: Path) -> str:
    """Tree hash of the whole working tree, untracked files included, ignored files excluded."""
    scratch = tempfile.mkdtemp(prefix="geon-kit-index-")
    try:
        env = dict(os.environ, GIT_INDEX_FILE=os.path.join(scratch, "index"))
        git(["read-tree", "HEAD"], cwd, env=env)
        git(["add", "-A"], cwd, env=env)
        return git(["write-tree"], cwd, env=env)
    finally:
        shutil.rmtree(scratch, True)
