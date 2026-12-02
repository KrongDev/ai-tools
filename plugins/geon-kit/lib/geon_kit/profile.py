from __future__ import annotations

from pathlib import Path

from . import GeonKitError, mdfront, paths

CHECK_ORDER = ("format", "lint", "build", "test")


def path(cwd: Path) -> Path:
    return paths.project_space(cwd) / "profile.md"


def load(cwd: Path) -> dict:
    file = path(cwd)
    if not file.is_file():
        raise GeonKitError("profile missing: %s" % file, 3)
    return mdfront.read(file)[0]


def checks(meta: dict) -> list[tuple[str, str]]:
    found = []
    for name in CHECK_ORDER:
        command = meta.get("check." + name, "").strip()
        if command:
            found.append((name, command))
    return found


def _split(value: str) -> list[str]:
    return [part.strip() for part in value.split(",") if part.strip()]


def protected(cwd: Path) -> list[str]:
    """main, master and the profile's base branch, then the profile's own list."""
    names = ["main", "master"]
    if path(cwd).is_file():
        meta = load(cwd)
        names += [meta.get("base_branch", "").strip()] + _split(meta.get("protected_branches", ""))
    return [name for k, name in enumerate(names) if name and name not in names[:k]]


def _check(args) -> int:
    # A missing profile means the first order in this repository: make the project
    # space with its `.gitignore` (`*`) here, since the write guard refuses that file
    # to the session, which then writes only `profile.md` (ruling WG-R6).
    if not path(args.repo).is_file():
        paths.project_space(args.repo, create=True)
    meta = load(args.repo)
    missing = []
    if not meta.get("base_branch", "").strip():
        missing.append("base_branch")
    if not (meta.get("check.build", "").strip() or meta.get("check.test", "").strip()):
        missing.append("check.build or check.test")
    if missing:
        raise GeonKitError("profile incomplete: %s" % ", ".join(missing), 3)
    print("profile: ok")
    return 0


def _get(args) -> int:
    print(load(args.repo).get(args.key, ""))
    return 0


def register(subparsers) -> None:
    group = subparsers.add_parser("profile", help="project profile").add_subparsers(
        dest="cmd", metavar="COMMAND", required=True)
    group.add_parser("check").set_defaults(func=_check)
    p = group.add_parser("get")
    p.add_argument("key")
    p.set_defaults(func=_get)
