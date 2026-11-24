from __future__ import annotations

import os
import re
import shlex
from typing import Optional

_SEPARATORS = {"&&", "||", ";", "|", "&", "(", ")", ";;", "|&", "&;"}
_PREFIXES = {"command", "exec", "time", "nohup"}
_SHELLS = {"sh", "bash", "zsh"}
_ASSIGNMENT = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*=")
_PUSH_GH = (["gh", "pr", "create"], ["gh", "pr", "merge"], ["gh", "release", "create"])
_MAX_DEPTH = 4


def find(command: str) -> dict:
    """What a shell command line would do that the hooks care about."""
    found = {"commits": [], "pushes": [], "waivers": [], "discards": []}
    _scan(command, None, found, 0)
    return found


def _mark_newlines(text: str) -> str:
    """Turn newlines outside quotes into `;` so they end a command."""
    out, quote, escaped = [], "", False
    for ch in text:
        if escaped:
            escaped = False
        elif ch == "\\" and quote != "'":
            escaped = True
        elif quote:
            if ch == quote:
                quote = ""
        elif ch in "'\"":
            quote = ch
        elif ch == "\n":
            ch = " ; "
        out.append(ch)
    return "".join(out)


def _split(command: str) -> Optional[list]:
    try:
        lex = shlex.shlex(_mark_newlines(command), posix=True, punctuation_chars=True)
        lex.whitespace_split = True
        tokens = list(lex)
    except ValueError:
        return None
    commands, current = [], []
    for token in tokens:
        if token in _SEPARATORS or (token and set(token) <= set("&|;()")):
            if current:
                commands.append(current)
            current = []
        else:
            current.append(token)
    if current:
        commands.append(current)
    return commands


def _scan(command: str, cd: Optional[str], found: dict, depth: int) -> None:
    commands = _split(command)
    if commands is None:
        if re.search(r"\bgit\b.*\bcommit\b", command):
            found["commits"].append(cd)
        if re.search(r"\bgit\b.*\bpush\b", command):
            found["pushes"].append(["git", "push"])
        return
    for argv in commands:
        argv = _strip_prefixes(argv)
        if not argv:
            continue
        name = os.path.basename(argv[0])
        if name == "cd":
            rest = [a for a in argv[1:] if not a.startswith("-")]
            if rest:
                cd = rest[0]
        elif name == "git":
            _git(argv, cd, found)
        elif argv[:3] in _PUSH_GH:
            found["pushes"].append(argv)
        elif name in _SHELLS and depth < _MAX_DEPTH:
            inner = _shell_string(argv)
            if inner is not None:
                _scan(inner, cd, found, depth + 1)
        elif name == "eval" and len(argv) > 1 and depth < _MAX_DEPTH:
            _scan(" ".join(argv[1:]), cd, found, depth + 1)
        else:
            _kit(argv, found)


def _strip_prefixes(argv: list) -> list:
    argv = list(argv)
    while argv:
        head = argv[0]
        if _ASSIGNMENT.match(head) or head in _PREFIXES:
            argv.pop(0)
        elif os.path.basename(head) == "env":
            argv.pop(0)
            while argv and (_ASSIGNMENT.match(argv[0]) or argv[0].startswith("-")):
                argv.pop(0)
        else:
            break
    return argv


def _shell_string(argv: list) -> Optional[str]:
    for i, arg in enumerate(argv[1:], 1):
        if arg.startswith("-") and not arg.startswith("--") and "c" in arg[1:]:
            return argv[i + 1] if i + 1 < len(argv) else None
        if not arg.startswith("-"):
            return None
    return None


def _git(argv: list, cd: Optional[str], found: dict) -> None:
    hint, i = cd, 1
    while i < len(argv):
        arg = argv[i]
        if arg == "-C" and i + 1 < len(argv):
            hint = argv[i + 1]
            i += 2
        elif arg in ("-c", "--git-dir", "--work-tree", "--namespace") and i + 1 < len(argv):
            i += 2
        elif arg.startswith("-"):
            i += 1
        else:
            break
    if i >= len(argv):
        return
    if argv[i] == "commit":
        found["commits"].append(hint)
    elif argv[i] == "push":
        found["pushes"].append(argv)


def _kit(argv: list, found: dict) -> None:
    start = None
    if os.path.basename(argv[0]) == "geon-kit":
        start = 1
    elif os.path.basename(argv[0]).startswith("python") and len(argv) > 1 \
            and os.path.basename(argv[1]) == "geon-kit":
        start = 2
    if start is None:
        return
    rest, i = [], start
    while i < len(argv):
        if argv[i] in ("--home", "--repo") and i + 1 < len(argv):
            i += 2
        else:
            rest.append(argv[i])
            i += 1
    if rest[:2] == ["waiver", "add"]:
        positional, options, j = [], {}, 2
        while j < len(rest):
            arg = rest[j]
            if arg in ("--target", "--reason") and j + 1 < len(rest):
                options[arg[2:]] = rest[j + 1]
                j += 2
                continue
            if arg.startswith(("--target=", "--reason=")):
                key, _, value = arg[2:].partition("=")
                options[key] = value
            elif not arg.startswith("-"):
                positional.append(arg)
            j += 1
        found["waivers"].append({"item": positional[0] if positional else "",
                                 "target": options.get("target", ""),
                                 "reason": options.get("reason", "")})
    elif rest[:2] == ["unit", "discard"]:
        positional = [a for a in rest[2:] if not a.startswith("-")]
        if len(positional) >= 2:
            found["discards"].append((positional[0], positional[1]))
