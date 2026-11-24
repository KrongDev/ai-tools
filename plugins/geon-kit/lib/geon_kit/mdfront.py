from __future__ import annotations

from pathlib import Path

from . import GeonKitError

_FENCE = "---"


def read(path: Path) -> tuple[dict, str]:
    text = Path(path).read_text(encoding="utf-8")
    lines = text.split("\n")
    if lines[0] != _FENCE:
        return {}, text
    try:
        end = lines.index(_FENCE, 1)
    except ValueError:
        return {}, text
    meta = {}
    for line in lines[1:end]:
        if not line.strip():
            continue
        if ": " in line:
            key, value = line.split(": ", 1)
        else:
            key, value = line.rstrip(":"), ""
        meta[key] = value
    return meta, "\n".join(lines[end + 1:])


def write(path: Path, meta: dict, body: str) -> None:
    out = [_FENCE]
    for key, value in meta.items():
        value = str(value)
        if "\n" in value or "\r" in value:
            raise GeonKitError("frontmatter value for %r contains a newline" % key)
        out.append("%s: %s" % (key, value) if value else "%s:" % key)
    out.append(_FENCE)
    Path(path).write_text("\n".join(out) + "\n" + body, encoding="utf-8")
