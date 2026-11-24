from __future__ import annotations

import argparse
import sys
from pathlib import Path
from typing import Callable

from . import GeonKitError, __version__, capture, design, errors, hooks, items, profile, report, state, waivers

# Command groups. A group is a function that adds its subparser(s) to the
# top-level `subparsers` and sets `func=<handler>` as a default. A handler takes
# the parsed `args` (with `args.home` and `args.repo` already resolved) and
# returns an exit code. Later tasks add one entry here; nothing else changes.
GROUPS: dict[str, Callable[[argparse._SubParsersAction], None]] = {
    "item": items.register,
    "unit": state.register,
    "design": design.register_design,
    "plan": design.register_plan,
    "profile": profile.register,
    "capture": capture.register,
    "baseline": capture.register_baseline,
    "error": errors.register,
    "guard": errors.register_guard,
    "waiver": waivers.register,
    "resume-info": report.register_resume,
    "hook": hooks.register,
}


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="geon-kit")
    parser.add_argument("--version", action="version", version="geon-kit %s" % __version__)
    parser.add_argument("--home", default=None, help="personal space (default: GEON_KIT_HOME or ~/.geon-kit)")
    parser.add_argument("--repo", default=None, help="repository folder (default: current folder)")
    subparsers = parser.add_subparsers(dest="group", metavar="GROUP")
    for register in GROUPS.values():
        register(subparsers)
    return parser


def main(argv: list[str]) -> int:
    parser = build_parser()
    try:
        args = parser.parse_args(argv)
    except SystemExit as exc:
        return exc.code if isinstance(exc.code, int) else 2
    args.repo = Path(args.repo) if args.repo else Path.cwd()
    func = getattr(args, "func", None)
    if func is None:
        parser.print_usage(sys.stderr)
        return 2
    try:
        return func(args)
    except GeonKitError as exc:
        print("geon-kit: %s" % exc.message, file=sys.stderr)
        return exc.code
