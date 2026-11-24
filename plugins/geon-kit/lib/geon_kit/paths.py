from __future__ import annotations

import os
import subprocess
from datetime import datetime
from pathlib import Path
from typing import Optional

from . import GeonKitError


def home(override: Optional[str]) -> Path:
    raw = override or os.environ.get("GEON_KIT_HOME") or str(Path.home() / ".geon-kit")
    path = Path(raw).expanduser()
    path.mkdir(parents=True, exist_ok=True)
    return path


def now() -> str:
    return os.environ.get("GEON_KIT_NOW") or datetime.now().replace(microsecond=0).isoformat()


def today() -> str:
    return now()[:10]


def repo_main_root(cwd: Path) -> Path:
    try:
        done = subprocess.run(["git", "rev-parse", "--path-format=absolute", "--git-common-dir"],
                              cwd=str(cwd), capture_output=True, text=True, encoding="utf-8")
    except (OSError, NotADirectoryError) as exc:
        raise GeonKitError("cannot run git: %s" % exc)
    if done.returncode != 0:
        raise GeonKitError("not inside a git repository: %s" % cwd)
    return Path(done.stdout.strip()).resolve().parent


def project_space(cwd: Path, create: bool = False) -> Path:
    space = repo_main_root(cwd) / ".geon-kit"
    if create:
        space.mkdir(parents=True, exist_ok=True)
        ignore = space / ".gitignore"
        if not ignore.exists():
            ignore.write_text("*\n", encoding="utf-8")
    return space


def item_dir(cwd: Path, item_id: str) -> Path:
    return project_space(cwd) / "items" / item_id


def project_name(cwd: Path) -> str:
    return repo_main_root(cwd).name
