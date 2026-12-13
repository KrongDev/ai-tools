from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
from collections import deque
from pathlib import Path

from . import GeonKitError, gitutil, paths, profile, protect, state, write_text

TAIL_LINES = 15


def shell() -> str:
    """The POSIX shell that runs a one-word command: /bin/sh, or on Windows the sh of Git
    for Windows (the shell Claude Code's Bash tool runs), found on PATH or beside git."""
    if os.name != "nt":
        return "/bin/sh"
    named = os.environ.get("CLAUDE_CODE_GIT_BASH_PATH")
    if named and os.path.isfile(named):
        return named
    # Not `bash` from PATH: C:\Windows\System32\bash.exe starts WSL, another system.
    found = shutil.which("sh")
    if found:
        return found
    git = shutil.which("git")
    if git:
        for folder in list(Path(git).resolve().parents)[:3]:
            for candidate in (folder / "usr" / "bin" / "sh.exe", folder / "bin" / "sh.exe"):
                if candidate.is_file():
                    return str(candidate)
    return "sh"


def run(command: list[str], out: Path, cwd: Path, header: str = "") -> int:
    """Run command, streaming stdout+stderr into `out` (after `header`, if any), then
    append EXIT_CODE=<n>."""
    out = Path(out)
    out.parent.mkdir(parents=True, exist_ok=True)
    argv = [shell(), "-c", command[0]] if len(command) == 1 else list(command)
    with out.open("wb") as handle:
        if header:
            handle.write((header + "\n").encode("utf-8"))
            handle.flush()
        try:
            done = subprocess.Popen(argv, cwd=str(cwd), stdout=handle, stderr=subprocess.STDOUT)
            raw = done.wait()
            code = 128 - raw if raw < 0 else raw
        except OSError as exc:
            handle.write(("geon-kit: cannot run command: %s\n" % exc).encode("utf-8"))
            code = 127
    with out.open("ab+") as handle:
        size = handle.seek(0, 2)
        if size:
            handle.seek(-1, 2)
            if handle.read(1) != b"\n":
                handle.write(b"\n")
        handle.write(("EXIT_CODE=%d\n" % code).encode("utf-8"))
    return code


def tail(out: Path, lines: int = TAIL_LINES) -> str:
    """Last `lines` lines of the output, without the EXIT_CODE line."""
    with Path(out).open("r", encoding="utf-8", errors="replace") as handle:
        kept = deque((line.rstrip("\n") for line in handle), maxlen=lines + 1)
    rows = list(kept)
    if rows and rows[-1].startswith("EXIT_CODE="):
        rows.pop()
    return "\n".join(rows[-lines:])


def _refuse_record(out: Path, home) -> None:
    """Inside a geon-kit space `--out` may only name an `evidence/` folder (or a path
    the session may write anyway), so that capture cannot overwrite a record such as
    `waivers.md` or `qa.md` (ruling WG-R8). `baseline run` calls `run` directly."""
    target = Path(os.path.abspath(str(out)))
    verdict, kind = protect.classify(target, Path(home).expanduser() if home else None)
    if verdict != protect.FREE and kind != "evidence":
        raise GeonKitError("--out names a geon-kit record: %s; capture output goes under "
                           "an evidence/ folder" % target, 2)


def _capture(args) -> int:
    command = list(args.command)
    if command[:1] == ["--"]:
        command = command[1:]
    out = Path(args.out)
    _refuse_record(out, args.home)
    if args.check is not None:
        if command:
            raise GeonKitError("--check and a command after -- cannot be used together", 2)
        line, cwd = _check_command(args)
        code = run([line], out, cwd, header="$ " + line)
    else:
        if not command:
            raise GeonKitError("capture needs a command after --", 2)
        code = run(command, out, Path(args.cwd) if args.cwd else args.repo)
    shown = tail(out)
    if shown:
        print(shown)
    print("EXIT_CODE=%d" % code)
    return code


def _check_command(args) -> tuple[str, Path]:
    """`check.<name>` from the profile, and where to run it: `--cwd`, else the top level
    of `--repo`. The command is run whole by `sh -c` (`shell()`), as `baseline run` does."""
    meta = profile.load(Path(args.cwd) if args.cwd else args.repo)
    line = meta.get("check." + args.check, "").strip()
    if not line:
        raise GeonKitError("check.%s is not set" % args.check)
    return line, Path(args.cwd) if args.cwd else gitutil.toplevel(args.repo)


def _find_reusable(project: Path, item_id: str, sha: str):
    for state_file in sorted((project / "items").glob("*/state.json")):
        folder = state_file.parent
        if folder.name == item_id or not (folder / "baseline" / "summary.json").is_file():
            continue
        recorded = (state.load(folder).get("baseline") or {})
        if recorded.get("sha") == sha:
            return folder
    return None


def _baseline_run(args) -> int:
    meta = profile.load(args.repo)
    folder = state.find_item_dir(args.repo, args.id)
    top = gitutil.toplevel(args.repo)
    sha = gitutil.head_sha(top)
    target = folder / "baseline"
    source = _find_reusable(paths.project_space(args.repo), args.id, sha)
    if source is not None:
        if target.exists():
            shutil.rmtree(str(target))
        shutil.copytree(str(source / "baseline"), str(target))
        record = state.load(source)["baseline"]
        with state.locked(folder):
            data = state.load(folder)
            data["baseline"] = dict(record)
            state.save(folder, data)
        print("baseline: reused from %s" % source.name)
        return 0
    if target.exists():
        shutil.rmtree(str(target))
    target.mkdir(parents=True)
    results = {}
    for name, command in profile.checks(meta):
        code = run([command], target / (name + ".txt"), top)
        results[name] = {"command": command, "exit": code, "file": "baseline/%s.txt" % name}
    write_text(target / "summary.json",
               json.dumps({"sha": sha, "checks": results}, ensure_ascii=False, indent=2) + "\n")
    with state.locked(folder):
        data = state.load(folder)
        data["baseline"] = {"sha": sha, "failed": [n for n, r in results.items() if r["exit"]]}
        state.save(folder, data)
    print("baseline: " + (" ".join("%s=%d" % (n, r["exit"]) for n, r in results.items())
                          or "(no checks)"))
    return 0


def register(subparsers) -> None:
    p = subparsers.add_parser("capture", help="run a command and record its output")
    p.add_argument("--check", metavar="NAME",
                   help="run check.NAME from the project profile (instead of -- CMD)")
    p.add_argument("--out", required=True)
    p.add_argument("--cwd")
    p.add_argument("command", nargs=argparse.REMAINDER)
    p.set_defaults(func=_capture)


def register_baseline(subparsers) -> None:
    group = subparsers.add_parser("baseline", help="baseline checks").add_subparsers(
        dest="cmd", metavar="COMMAND", required=True)
    p = group.add_parser("run")
    p.add_argument("id")
    p.set_defaults(func=_baseline_run)
