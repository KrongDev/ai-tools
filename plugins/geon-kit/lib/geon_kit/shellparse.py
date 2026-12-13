from __future__ import annotations

import os
import posixpath
import re
from typing import Optional

# Reads a Bash command line far enough to find what the hooks gate: raw commits,
# pushes, the approvals only the user may give, and the files the command writes.
# It fails closed: a command it cannot read to the end goes to `_fallback`, which
# looks for every gated kind in the raw text and marks the result unreadable, so
# that the hook asks.

_MAX_DEPTH = 4  # command strings inside command strings (sh -c, eval, capture)
_SHELLS = {"sh", "bash", "zsh", "dash", "ksh"}
_PREFIXES = {"!", "{", "if", "then", "elif", "else", "do", "while", "until", "time",
             "command", "builtin", "exec", "nohup", "sudo"}
_DECLARE = {"export", "local", "declare", "readonly", "typeset"}
_ASSIGNMENT = re.compile(r"^([A-Za-z_][A-Za-z0-9_]*)=(.*)$", re.S)
_VARIABLE = re.compile(r"\$(?:\{([A-Za-z_][A-Za-z0-9_]*)\}|([A-Za-z_][A-Za-z0-9_]*))")
_PYTHON = re.compile(r"^python(3(\.\d+)?)?$")
# A Windows drive path (`C:/…`, `C:\…`), absolute in Git Bash as on Windows.
_DRIVE = re.compile(r"^[A-Za-z]:[\\/]")
_GH_PUSHES = (["pr", "create"], ["pr", "merge"], ["release", "create"])
_GIT_VALUE_OPTIONS = {"-c", "--git-dir", "--namespace", "--super-prefix"}
_PUSH_VALUE_OPTIONS = {"--repo", "--push-option", "--receive-pack", "--exec"}
_PUSH_ALL = {"--all": "--all", "--branches": "--all", "--mirror": "--mirror", "--tags": "--tags"}
_WORD_END = " \t\r\n;&|()<>"
# Redirection operators read after `<` or `>`, longest first; `<<` is a here-document.
_REDIRECTIONS = ("<<<", "<&", "<>", "<", ">>", ">&", ">|", ">")
# What an operator does to its target; the others (`<`, `<<<`, `<&`) only read.
_REDIRECT_MODES = {">": "overwrite", ">|": "overwrite", ">&": "overwrite", "&>": "overwrite",
                   "<>": "overwrite", ">>": "append", "&>>": "append"}
_DIGITS = re.compile(r"^[0-9]+$")
_DESCRIPTOR = re.compile(r"^[0-9]*-?$")  # the word after `>&` that names a descriptor
_DEVICES = ("/dev/null", "/dev/stdout", "/dev/stderr")
GATED = ("commits", "pushes", "waivers", "discards", "resets")
UNKNOWN_DIR = "$OLDPWD"  # `cd -` and `popd`: a folder that cannot be named


def _name(word: str) -> str:
    """The program a command word runs: its last path part, either slash, without a
    Windows `.exe` (Git Bash runs `git.exe` as `git`)."""
    base = re.split(r"[\\/]", word)[-1]
    return base[:-4] if base.lower().endswith(".exe") else base


def find(command: str) -> dict:
    """What a shell command line would do that the hooks care about.

    - `commits`: the folder of each `git commit` as written (`cd`s, `-C` and
      `--work-tree` composed; None for the caller's folder).
    - `pushes`: `{"tool", "args", "dir"}` for each `git push` (`args` after `push`,
      None when unreadable) and each `gh pr create|merge` / `gh release create`.
    - `waivers`: `{"item", "target", "reason"}` for each `waiver add`.
    - `discards`: `{"item", "unit", "dir"}` for each `unit discard`.
    - `resets`: `{"item", "unit"}` for each `unit unblock … --reset-rounds`.
    - `writes`: `{"path", "mode", "dir", "sources"}` for each file an output
      redirection, `tee`, `sed -i`, `cp`, `mv` or `rm` writes (`mode` "append",
      "overwrite" or "delete"); `path` as written after the line's own assignments,
      `dir` the folder the command runs in as for `commits`; `sources` the files a
      `cp`/`mv` destination receives (None otherwise, and with `-T` or
      `--parents`), so that a destination folder can be judged by the files it gets. In order, a file
      written twice listed twice. Not gated: the hook judges each path itself.
    - `unreadable`: the command could not be read to the end; the gated lists then
      come from the cautious fallback, and `writes` from the lines read before.
    """
    found = _empty()
    try:
        _scan(command, _Context(), found, 0)
    except Exception:  # a reader bug must not make the gate silent
        _fallback(command, None, found)
    for key in GATED:
        found[key] = _unique(found[key])
    return found


def _empty() -> dict:
    return {"commits": [], "pushes": [], "waivers": [], "discards": [], "resets": [],
            "writes": [], "unreadable": False}


def push_targets(args: list) -> list:
    """The branches `git push <args>` writes to.

    The first positional word is the remote; each later refspec gives the part
    after `:` (or the refspec itself), without `+` and `refs/heads/`. `HEAD`
    stands for the branch checked out where the push runs, which is also what a
    push without a refspec writes. `--all`, `--mirror` and `--tags` are returned
    as such.
    """
    positional, special, i, options = [], [], 0, True
    while i < len(args):
        arg = args[i]
        if options and arg == "--":
            options = False
        elif options and arg.startswith("-") and len(arg) > 1:
            name = arg.split("=", 1)[0]
            if name in _PUSH_ALL:
                special.append(_PUSH_ALL[name])
            elif arg in _PUSH_VALUE_OPTIONS:
                i += 1
            elif not arg.startswith("--") and arg.endswith("o"):
                i += 1  # `-o <option>`, also at the end of a short-option cluster
        else:
            positional.append(arg)
        i += 1
    names = []
    for spec in positional[1:]:
        source, colon, target = spec.lstrip("+").partition(":")
        name = target if colon and target else source
        names.append(name[len("refs/heads/"):] if name.startswith("refs/heads/") else name)
    if not names and not special:
        names.append("HEAD")
    return names + [name for k, name in enumerate(special) if name not in special[:k]]


# ---- reading ----

class _Command:
    """The simple command being read."""

    def __init__(self):
        self.words = []
        self.word = None      # parts of the word being read; None between words
        self.cases = 0        # open `case … esac` blocks, whose patterns end in `)`
        self.redirects = []   # (operator, target word)
        self.operator = None  # a redirection operator still waiting for its target

    def part(self, text: str) -> None:
        if self.word is None:
            self.word = []
        self.word.append(text)

    def end_word(self) -> None:
        if self.word is not None:
            value = "".join(self.word)
            self.word = None
            if self.operator is not None:
                self.redirects.append((self.operator, value))
                self.operator = None
                return
            if not self.words and value == "case":
                self.cases += 1
            elif not self.words and value == "esac" and self.cases:
                self.cases -= 1
            self.words.append(value)

    def descriptor(self) -> None:
        """Ends the word before a redirection operator; digits written just before it
        name its file descriptor, not an argument."""
        if self.word is not None and _DIGITS.match("".join(self.word)):
            self.word = None
        self.end_word()

    def redirect(self, operator: str) -> None:
        """Starts a redirection whose target is the next word."""
        self.descriptor()
        self.operator = operator

    def testing(self) -> bool:
        """Inside `[[ … ]]`, where `<` and `>` compare strings. `[[` is reserved only in
        command position (after prefix words such as `!`, `if`, `while`); elsewhere it
        is an argument."""
        k = 0
        while k < len(self.words) and self.words[k] in _PREFIXES:
            k += 1
        return self.words[k:k + 1] == ["[["] and "]]" not in self.words[k + 1:]

    def end(self, events: list) -> None:
        self.end_word()
        if self.words or self.redirects:
            events.append(("cmd", self.words, self.redirects))
        self.words, self.redirects, self.operator = [], [], None


class _Reader:
    """Splits a command line into events, reading it the way the shell does.

    Events: `("cmd", words, redirects)` for a simple command (quotes removed,
    substitutions kept as written; `redirects` holds `(operator, target)`, whose
    targets and descriptor digits are not words), `("open",)` and `("close",)`
    around a subshell, and `("nested", events)` for a command substitution,
    backquote or process substitution. `broken` is set when a quote, substitution
    or here-document is not closed.
    """

    def __init__(self, text: str):
        self.text = text
        self.pending = []  # here-documents whose bodies start after the next newline
        self.broken = False

    def read(self, i: int = 0, stop: bool = False) -> tuple:
        """(events, end) from `i` to the end, or to the `)` closing a `$(` when `stop`."""
        text, n = self.text, len(self.text)
        events, cmd = [], _Command()
        depth, arithmetic = 0, []  # `((` starts; their ends are found only if a `<<` needs them
        while i < n:
            ch = text[i]
            if ch in " \t\r":
                cmd.end_word()
                i += 1
            elif ch == "\n":
                cmd.end(events)
                i += 1
                if self.pending:
                    i = self._bodies(i, events)
            elif ch == "\\":
                if text.startswith("\n", i + 1):
                    i += 2  # a line continuation joins the two lines
                else:
                    cmd.part(text[i + 1:i + 2])
                    i += 2
            elif ch == "'":
                end = text.find("'", i + 1)
                if end < 0:
                    self.broken, end = True, n
                cmd.part(text[i + 1:end])
                i = end + 1
            elif ch == '"':
                i = self._double(i + 1, cmd, events)
            elif ch == "`":
                i = self._backquote(i + 1, cmd, events)
            elif ch == "$":
                i = self._dollar(i, cmd, events)
            elif ch == "#" and cmd.word is None:
                end = text.find("\n", i)
                i = n if end < 0 else end
            elif ch == "(":
                cmd.end(events)
                if text.startswith("((", i):
                    arithmetic.append([i + 2, None, False])
                events.append(("open",))
                depth += 1
                i += 1
            elif ch == ")":
                cmd.end(events)
                i += 1
                if depth:
                    depth -= 1
                    events.append(("close",))
                elif stop and not cmd.cases:
                    return events, i
            elif ch in "&|;":
                if text.startswith("&>", i):
                    operator = "&>>" if text.startswith("&>>", i) else "&>"
                    cmd.redirect(operator)
                    i += len(operator)
                else:
                    cmd.end(events)
                    while i < n and text[i] in "&|;":
                        i += 1
            elif ch in "<>":
                if text.startswith("(", i + 1):
                    cmd.end_word()
                    start = i
                    inner, i = self.read(i + 2, stop=True)
                    events.append(("nested", inner))
                    cmd.part(text[start:i])
                elif cmd.testing() or _inside_arithmetic(text, arithmetic, i):
                    cmd.end_word()  # a comparison or a shift, not a redirection
                    while i < n and text[i] in "<>&|":
                        i += 1
                elif text.startswith("<<", i) and not text.startswith("<<<", i):
                    cmd.descriptor()
                    i = self._heredoc(i + 2, list(cmd.words))
                else:
                    operator = next(op for op in _REDIRECTIONS if text.startswith(op, i))
                    cmd.redirect(operator)
                    i += len(operator)
            else:
                cmd.part(ch)
                i += 1
        cmd.end(events)
        if stop:
            self.broken = True
        return events, i

    def _double(self, i: int, cmd: _Command, events: list) -> int:
        """Reads a "…" part from `i`; returns the index after the closing quote."""
        text, n = self.text, len(self.text)
        cmd.part("")
        while i < n:
            ch = text[i]
            if ch == '"':
                return i + 1
            if ch == "\\" and text[i + 1:i + 2] in ("$", "`", '"', "\\", "\n"):
                if text[i + 1] != "\n":
                    cmd.part(text[i + 1])
                i += 2
            elif ch == "`":
                i = self._backquote(i + 1, cmd, events)
            elif ch == "$":
                i = self._dollar(i, cmd, events)
            else:
                cmd.part(ch)
                i += 1
        self.broken = True
        return n

    def _dollar(self, i: int, cmd: _Command, events: list) -> int:
        """Reads what starts with `$` at `i`: arithmetic, a command substitution,
        `${…}`, `$'…'`, `$"…"`, or a plain `$`."""
        text = self.text
        if text.startswith("$((", i):
            end = _arithmetic_end(text, i + 3)
            if end is not None:
                cmd.part(text[i:end])
                return end
        if text.startswith("$(", i):
            inner, end = self.read(i + 2, stop=True)
            events.append(("nested", inner))
            cmd.part(text[i:end])
            return end
        if text.startswith("${", i):
            end = self._braces(i + 2)
            cmd.part(text[i:end])
            return end
        if text.startswith("$'", i):
            return self._ansi(i + 2, cmd)
        if text.startswith('$"', i):
            return self._double(i + 2, cmd, events)
        cmd.part("$")
        return i + 1

    def _braces(self, i: int) -> int:
        """Index after the `}` closing a `${` whose content starts at `i`."""
        text, n, depth = self.text, len(self.text), 1
        while i < n:
            ch = text[i]
            if ch == "\\":
                i += 2
                continue
            if ch in "'\"":
                end = text.find(ch, i + 1)
                if end < 0:
                    break
                i = end + 1
                continue
            if ch == "{":
                depth += 1
            elif ch == "}":
                depth -= 1
                if not depth:
                    return i + 1
            i += 1
        self.broken = True
        return n

    def _ansi(self, i: int, cmd: _Command) -> int:
        """Reads a $'…' string from `i`; returns the index after the closing quote."""
        text, n, part = self.text, len(self.text), []
        while i < n and text[i] != "'":
            if text[i] == "\\" and i + 1 < n:
                part.append(text[i + 1])
                i += 2
            else:
                part.append(text[i])
                i += 1
        if i >= n:
            self.broken = True
        cmd.part("".join(part))
        return i + 1

    def _backquote(self, i: int, cmd: _Command, events: list) -> int:
        """Reads a `…` command from `i`; returns the index after the closing backquote."""
        text, n, body = self.text, len(self.text), []
        while i < n and text[i] != "`":
            if text[i] == "\\" and i + 1 < n and text[i + 1] in "`\\$":
                body.append(text[i + 1])
                i += 2
            else:
                body.append(text[i])
                i += 1
        if i >= n:
            self.broken = True
        inner = _Reader("".join(body))
        events.append(("nested", inner.read()[0]))
        self.broken = self.broken or inner.broken
        cmd.part("`%s`" % "".join(body))
        return i + 1

    def _heredoc(self, i: int, owner: list) -> int:
        """Reads the word after `<<` or `<<-` at `i`: the whole word, quotes removed.
        The body is read at the next newline; `owner` is the command it feeds."""
        text, n = self.text, len(self.text)
        strip = text.startswith("-", i)
        i += 1 if strip else 0
        while i < n and text[i] in " \t":
            i += 1
        word, quoted = [], False
        while i < n and text[i] not in _WORD_END:
            ch = text[i]
            if ch in "'\"":
                end = text.find(ch, i + 1)
                if end < 0:
                    self.broken, end = True, n
                word.append(text[i + 1:end])
                quoted, i = True, end + 1
            elif ch == "\\" and i + 1 < n:
                word.append(text[i + 1])
                quoted, i = True, i + 2
            else:
                word.append(ch)
                i += 1
        if word or quoted:
            self.pending.append(("".join(word), strip, quoted, owner))
        else:
            self.broken = True
        return i

    def _bodies(self, i: int, events: list) -> int:
        """Skips the bodies of the pending here-documents, starting at line start `i`.
        An unquoted body still runs its `$(…)` and backquotes, and a body fed to a
        shell that reads its script from standard input is a nested command."""
        text, n = self.text, len(self.text)
        while self.pending:
            word, strip, quoted, owner = self.pending.pop(0)
            start, body_end = i, None
            while i < n:
                end = text.find("\n", i)
                end = n if end < 0 else end
                line = text[i:end]
                if (line.lstrip("\t") if strip else line) == word:
                    body_end, i = i, min(end + 1, n)
                    break
                i = end + 1
            if body_end is None:
                self.broken = True
                body_end = i = n
            if not quoted:
                self._expansions(text[start:body_end], events)
            if _reads_script(owner):
                script = _Reader(text[start:body_end])
                events.append(("nested", script.read()[0]))
                self.broken = self.broken or script.broken
        return i

    def _expansions(self, body: str, events: list) -> None:
        """Command substitutions in an unquoted here-document body."""
        reader, sink, i = _Reader(body), _Command(), 0
        while i < len(body):
            ch = body[i]
            if ch == "\\":
                i += 2
            elif ch == "`":
                i = reader._backquote(i + 1, sink, events)
            elif ch == "$":
                i = reader._dollar(i, sink, events)
            else:
                i += 1
        self.broken = self.broken or reader.broken


def _arithmetic_end(text: str, i: int) -> Optional[int]:
    """Index after the `))` closing an arithmetic `((` whose content starts at `i`;
    None when the parentheses close some other way (then they are subshells)."""
    depth = 0
    while i < len(text):
        ch = text[i]
        if ch == "(":
            depth += 1
        elif ch == ")":
            if depth:
                depth -= 1
            elif text.startswith("))", i):
                return i + 2
            else:
                return None
        i += 1
    return None


def _inside_arithmetic(text: str, starts: list, i: int) -> bool:
    """Whether index `i` lies inside one of the `((…))` whose content starts are
    listed (`[start, end, resolved]`, resolved here on first use)."""
    for entry in starts:
        if not entry[2]:
            entry[1], entry[2] = _arithmetic_end(text, entry[0]), True
        if entry[1] is not None and entry[0] <= i < entry[1]:
            return True
    return False


# ---- classifying ----

class _Context:
    """Where the next command runs (`cd`s composed; None for the caller's folder)
    and the variables assigned so far on this command line."""

    def __init__(self, cd: Optional[str] = None, env: Optional[dict] = None):
        self.cd = cd
        self.env = dict(env or {})

    def copy(self) -> "_Context":
        return _Context(self.cd, self.env)


def _scan(command: str, ctx: _Context, found: dict, depth: int) -> None:
    if depth > _MAX_DEPTH:
        _fallback(command, ctx.cd, found)
        return
    reader = _Reader(command)
    events, _ = reader.read()
    if reader.broken:
        _readable_writes(events, ctx, found, depth)
        _fallback(command, ctx.cd, found)
        return
    _run(events, ctx, found, depth)


def _readable_writes(events: list, ctx: _Context, found: dict, depth: int) -> None:
    """The writes of a command read only up to an unclosed quote or substitution: the
    shell still runs the lines before it."""
    read = _empty()
    try:
        _run(events, ctx.copy(), read, depth)
    except Exception:
        pass
    found["writes"].extend(read["writes"])


def _run(events: list, ctx: _Context, found: dict, depth: int) -> None:
    outer = []
    for event in events:
        kind = event[0]
        if kind == "open":
            outer.append(ctx)
            ctx = ctx.copy()
        elif kind == "close":
            if outer:
                ctx = outer.pop()
        elif kind == "nested":
            _run(event[1], ctx.copy(), found, depth)
        else:
            _command(event[1], ctx, found, depth, event[2])


def _command(words: list, ctx: _Context, found: dict, depth: int,
             redirects: tuple = ()) -> None:
    _redirections(redirects, ctx, found)
    words = [_expand(word, ctx.env) for word in words]
    argv = _strip_prefixes(words)
    if not argv:
        _assign(words, ctx)
        return
    name = _name(argv[0])
    if name in _DECLARE:
        _assign(argv[1:], ctx)
        return
    if name in ("cd", "pushd", "popd"):
        ctx.cd = _cd(ctx.cd, argv)
        return
    if name == "eval" and len(argv) > 1:
        _scan(" ".join(argv[1:]), ctx, found, depth + 1)
        return
    _file_writes(name, argv[1:], ctx.cd, found)
    for k, word in enumerate(argv):
        base = _name(word)
        if base == "git":
            _git(argv[k:], ctx.cd, found)
        elif base == "gh" and argv[k + 1:k + 3] in _GH_PUSHES:
            found["pushes"].append({"tool": "gh", "args": argv[k + 1:], "dir": ctx.cd})
        elif base in _SHELLS:
            inner = _shell_string(argv[k:])
            if inner is not None:
                _scan(inner, ctx.copy(), found, depth + 1)
    _kit(argv, ctx, found, depth)


def _expand(word: str, env: dict) -> str:
    """Substitutes the variables assigned earlier on the line, `$HOME`, and `$PWD`
    (".", since every folder here is taken from the one the command runs in)."""
    if "$" not in word:
        return word

    def value(match):
        name = match.group(1) or match.group(2)
        if name in env:
            return env[name]
        if name == "HOME" and os.environ.get("HOME"):
            return os.environ["HOME"]
        if name == "PWD":
            return "."
        return match.group(0)

    return _VARIABLE.sub(value, word)


def _assign(words: list, ctx: _Context) -> None:
    for word in words:
        match = _ASSIGNMENT.match(word)
        if match:
            ctx.env[match.group(1)] = match.group(2)


def _strip_prefixes(words: list) -> list:
    argv = list(words)
    while argv:
        head = argv[0]
        if _ASSIGNMENT.match(head) or head in _PREFIXES:
            argv.pop(0)
        elif _name(head) == "env":
            argv.pop(0)
            while argv and (_ASSIGNMENT.match(argv[0]) or argv[0].startswith("-")):
                argv.pop(0)
        else:
            break
    return argv


def _join(base: Optional[str], path: str) -> str:
    """`path` taken from folder `base`, as `cd` does (`..` removed by name)."""
    if base is not None and not path.startswith(("/", "~")) and not _DRIVE.match(path):
        path = posixpath.join(base, path)
    if "$" in path or "`" in path:
        return path
    return posixpath.normpath(path)


def _cd(current: Optional[str], argv: list) -> Optional[str]:
    if _name(argv[0]) == "popd":
        return UNKNOWN_DIR
    args, options = [], True
    for arg in argv[1:]:
        if options and arg == "--":
            options = False
        elif options and arg.startswith("-") and arg != "-":
            continue
        else:
            args.append(arg)
    if not args:
        return UNKNOWN_DIR if _name(argv[0]) == "pushd" else "~"
    if args[0] == "-" or args[0][:1] == "+":
        return UNKNOWN_DIR
    return _join(current, args[0])


def _shell_options(argv: list) -> tuple:
    """(index of the first operand, `-c` given, `-s` given) for `sh [options] …`."""
    i, flags = 1, ""
    while i < len(argv):
        arg = argv[i]
        if arg in ("--rcfile", "--init-file"):
            i += 2
        elif arg == "--":
            i += 1
            break
        elif arg.startswith("--"):
            i += 1
        elif len(arg) > 1 and arg[0] in "-+":
            flags += arg[1:] if arg[0] == "-" else ""
            i += 1 + sum(1 for flag in arg[1:] if flag in "oO")  # -o / -O take a word
        else:
            break
    return i, "c" in flags, "s" in flags


def _shell_string(argv: list) -> Optional[str]:
    """The command string of `sh … -c STRING`, options before or after `-c`."""
    i, dash_c, _ = _shell_options(argv)
    return argv[i] if dash_c and i < len(argv) else None


def _reads_script(words: list) -> bool:
    """Whether a shell among `words` reads its script from standard input."""
    for k, word in enumerate(words):
        if _name(word) in _SHELLS:
            i, dash_c, dash_s = _shell_options(words[k:])
            if not dash_c and (dash_s or i >= len(words) - k):
                return True
    return False


def _git(argv: list, cd: Optional[str], found: dict) -> None:
    hint, i = cd, 1
    while i < len(argv):
        arg = argv[i]
        if arg in ("-C", "--work-tree") and i + 1 < len(argv):
            hint = _join(hint, argv[i + 1])
            i += 2
        elif arg.startswith("--work-tree="):
            hint = _join(hint, arg.split("=", 1)[1])
            i += 1
        elif arg in _GIT_VALUE_OPTIONS and i + 1 < len(argv):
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
        found["pushes"].append({"tool": "git", "args": argv[i + 1:], "dir": hint})


# ---- writes ----

def _write(found: dict, path: str, mode: str, cd: Optional[str],
           sources: Optional[list] = None) -> None:
    if path and path not in _DEVICES:
        found["writes"].append({"path": path, "mode": mode, "dir": cd, "sources": sources})


def _redirections(redirects: tuple, ctx: _Context, found: dict) -> None:
    """The files a command's output redirections write; input, a copied or closed
    descriptor (`>&2`, `2>&-`) and a process substitution are not files."""
    for operator, target in redirects:
        mode = _REDIRECT_MODES.get(operator)
        if mode is None or target.startswith(("<(", ">(")):
            continue
        target = _expand(target, ctx.env)
        if operator == ">&" and _DESCRIPTOR.match(target):
            continue
        _write(found, target, mode, ctx.cd)


def _file_writes(name: str, args: list, cd: Optional[str], found: dict) -> None:
    """The files `tee`, `sed -i`, `cp`, `mv` and `rm` write or delete."""
    if name == "tee":
        options, files = _getopt(args, "", ())
        append = any(flag == "-a" or _abbreviates(flag, "--append") for flag, _ in options)
        for path in files:
            _write(found, path, "append" if append else "overwrite", cd)
    elif name == "sed":
        for path in _sed_files(args):
            _write(found, path, "overwrite", cd)
    elif name in ("cp", "mv"):
        options, operands = _getopt(args, "tS", ("--target-directory", "--suffix",
                                                 "--sparse", "--no-preserve"))
        targets = [value for flag, value in options
                   if flag == "-t" or _abbreviates(flag, "--target-directory")]
        if targets:
            sources, target = operands, targets[-1]
        elif len(operands) >= 2:
            sources, target = operands[:-1], operands[-1]
        else:
            return
        if name == "mv":
            for path in sources:
                _write(found, path, "delete", cd)
        # `-T` makes the destination a file and GNU `--parents` writes
        # `<dir>/<source path>`: neither puts `<dir>/<source name>` there.
        whole = any(flag == "-T" or _abbreviates(flag, "--no-target-directory")
                    or _abbreviates(flag, "--parents") for flag, _ in options)
        _write(found, target or "", "overwrite", cd, None if whole else list(sources))
    elif name == "rm":
        for path in _getopt(args, "", ())[1]:
            _write(found, path, "delete", cd)


def _getopt(args: list, short_values: str, long_values: tuple) -> tuple:
    """(options, operands) as GNU getopt reads them, options anywhere before `--`.
    `options` holds `(flag, value)`: one `-x` per short flag, a long option as
    written before `=`. The short flags in `short_values` and the long options in
    `long_values` take a value, attached or in the next word."""
    options, operands, i, reading = [], [], 0, True
    while i < len(args):
        arg = args[i]
        if reading and arg == "--":
            reading = False
        elif reading and arg.startswith("--"):
            name, equals, value = arg.partition("=")
            if not equals and any(_abbreviates(name, option) for option in long_values):
                i += 1
                value = args[i] if i < len(args) else None
            options.append((name, value))
        elif reading and arg.startswith("-") and len(arg) > 1:
            for k in range(1, len(arg)):
                if arg[k] in short_values:
                    value = arg[k + 1:]
                    if not value:
                        i += 1
                        value = args[i] if i < len(args) else None
                    options.append(("-" + arg[k], value))
                    break
                options.append(("-" + arg[k], None))
        else:
            operands.append(arg)
        i += 1
    return options, operands


def _sed_files(args: list) -> list:
    """The files `sed` edits in place: none without `-i`/`--in-place`; every operand
    when the script comes from `-e`/`-f`, else every operand after the first (the
    script)."""
    in_place, scripted, operands = _sed_read(args)
    if not in_place:
        return []
    return operands if scripted else operands[1:]


def _bsd_suffix(word: str, after: list) -> bool:
    """Whether the word after a bare `-i` is BSD sed's backup suffix rather than GNU
    sed's script: an empty word (`sed -i ''`), or a `.name` without `/` followed by a
    script and a file (`sed -i .bak SCRIPT FILE`; a GNU script cannot start with `.`)."""
    if word == "":
        return True
    return (word.startswith(".") and "/" not in word
            and len(_sed_read(after, suffixes=False)[2]) >= 2)


def _sed_read(args: list, suffixes: bool = True) -> tuple:
    """(in place, script given by -e/-f, operands) of `sed` arguments; a separate word
    after a bare `-i` is read as a BSD suffix only when `suffixes`."""
    in_place, scripted, operands, i, reading = False, False, [], 0, True
    while i < len(args):
        arg = args[i]
        if reading and arg == "--":
            reading = False
        elif reading and arg.startswith("--"):
            name, equals, _ = arg.partition("=")
            if _abbreviates(name, "--in-place"):
                in_place = True
            elif any(_abbreviates(name, option)
                     for option in ("--expression", "--file", "--line-length")):
                scripted = scripted or not _abbreviates(name, "--line-length")
                i += 0 if equals else 1
        elif reading and arg.startswith("-") and len(arg) > 1:
            for k in range(1, len(arg)):
                flag, rest = arg[k], arg[k + 1:]
                if flag in "iI":
                    in_place = True
                    if suffixes and not rest and i + 1 < len(args) \
                            and _bsd_suffix(args[i + 1], args[i + 2:]):
                        i += 1
                    break
                if flag in "efl":
                    scripted = scripted or flag != "l"
                    i += 0 if rest else 1
                    break
        else:
            operands.append(arg)
        i += 1
    return in_place, scripted, operands


# ---- geon-kit commands ----

def _kit_program(word: str) -> bool:
    """A word that may run geon-kit: python, a geon-kit path, or an unexpanded `$…`."""
    base = _name(word)
    return bool(_PYTHON.match(base)) or base == "geon-kit" or word.startswith(("$", "`"))


def _kit(argv: list, ctx: _Context, found: dict, depth: int) -> None:
    """`waiver add`, `unit discard`, `unit unblock … --reset-rounds` and `capture`
    after a word that may run geon-kit."""
    start = next((k for k, word in enumerate(argv) if _kit_program(word)), None)
    if start is None:
        return
    rest = argv[start + 1:]
    for k in range(len(rest)):
        pair, after = rest[k:k + 2], rest[k + 2:]
        if pair == ["waiver", "add"]:
            found["waivers"].append(_waiver(after))
            return
        if pair == ["unit", "discard"]:
            found["discards"].append(dict(_unit_args(after, ()), dir=_kit_dir(rest[:k], ctx)))
            return
        if pair == ["unit", "unblock"]:
            if any(_abbreviates(word, "--reset-rounds") for word in after):
                found["resets"].append(_unit_args(after, ("--to",)))
            return
        if rest[k] == "capture":
            _capture(rest[k + 1:], _kit_dir(rest[:k], ctx), ctx, found, depth)
            return


def _abbreviates(word: str, option: str) -> bool:
    """`word` is `option` or an abbreviation argparse accepts (at least `--x`)."""
    return len(word) >= 3 and word.startswith("--") and option.startswith(word)


def _option(words: list, option: str) -> Optional[str]:
    for k, word in enumerate(words):
        name, equals, value = word.partition("=")
        if _abbreviates(name, option):
            if equals:
                return value
            return words[k + 1] if k + 1 < len(words) else None
    return None


def _positionals(words: list, value_options: tuple) -> list:
    out, k = [], 0
    while k < len(words):
        word = words[k]
        if word.startswith("-") and len(word) > 1:
            takes_value = "=" not in word and any(_abbreviates(word, o) for o in value_options)
            k += 2 if takes_value else 1
        else:
            out.append(word)
            k += 1
    return out


def _waiver(words: list) -> dict:
    positional = _positionals(words, ("--target", "--reason", "--unit"))
    return {"item": positional[0] if positional else "",
            "target": _option(words, "--target") or "",
            "reason": _option(words, "--reason") or ""}


def _unit_args(words: list, value_options: tuple) -> dict:
    positional = _positionals(words, value_options)
    return {"item": positional[0] if positional else "?",
            "unit": positional[1] if len(positional) > 1 else "?"}


def _kit_dir(words: list, ctx: _Context) -> Optional[str]:
    """Where a geon-kit command finds its repository: `--repo`, else where it runs."""
    repo = _option(words, "--repo")
    return _join(ctx.cd, repo) if repo else ctx.cd


def _capture(words: list, base: Optional[str], ctx: _Context, found: dict, depth: int) -> None:
    """`capture [--out F] [--cwd D] [--] CMD…` runs CMD in D (default: the repository):
    one word through `/bin/sh -c`, several words as they are."""
    k, cwd = 0, None
    while k < len(words) and words[k].startswith("-"):
        word = words[k]
        if word == "--":
            k += 1
            break
        name, equals, value = word.partition("=")
        takes_value = not equals and any(_abbreviates(name, o)
                                          for o in ("--out", "--cwd", "--check"))
        if _abbreviates(name, "--cwd"):
            cwd = value if equals else (words[k + 1] if k + 1 < len(words) else None)
        k += 2 if takes_value else 1
    command = words[k:]
    inner = ctx.copy()
    inner.cd = _join(ctx.cd, cwd) if cwd else base
    if len(command) == 1:
        _scan(command[0], inner, found, depth + 1)
    elif command:
        _command(command, inner, found, depth + 1)


# ---- when the command cannot be read ----

_FALLBACK_DIRS = re.compile(r"(?:^|[\s;&|(])(?:cd|-C)\s+('[^']*'|\"[^\"]*\"|[^\s;&|()]+)")


def _fallback(command: str, cd: Optional[str], found: dict) -> None:
    """Cautious detection of every gated kind in a command that could not be read."""
    text = command.replace("\\\n", "")
    found["unreadable"] = True
    if re.search(r"\bgit\b[^;]*\bcommit\b", text):
        found["commits"].append(cd)
        found["commits"].extend(_join(cd, target.strip("'\""))
                                for target in _FALLBACK_DIRS.findall(text))
    if re.search(r"\bgit\b[^;]*\bpush\b", text) \
            or re.search(r"\bgh\s+(pr\s+(create|merge)|release\s+create)\b", text):
        found["pushes"].append({"tool": "git", "args": None, "dir": cd})
    if re.search(r"\bwaiver\s+add\b", text):
        found["waivers"].append({"item": "?", "target": "?", "reason": "?"})
    if re.search(r"\bunit\s+discard\b", text):
        found["discards"].append({"item": "?", "unit": "?", "dir": cd})
    if re.search(r"\bunit\s+unblock\b.*\s--r", text, re.S):
        found["resets"].append({"item": "?", "unit": "?"})


def _unique(items: list) -> list:
    seen, out = set(), []
    for item in items:
        key = repr(item)
        if key not in seen:
            seen.add(key)
            out.append(item)
    return out
