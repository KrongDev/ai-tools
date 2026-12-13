from __future__ import annotations

__version__ = "0.3.0"


def open_text(path, mode: str = "w"):
    """`path` opened to write ("w") or append ("a") UTF-8 text with "\\n" line ends on
    every system: Windows text files would otherwise get "\\r\\n"."""
    return open(str(path), mode, encoding="utf-8", newline="\n")


def write_text(path, text: str) -> None:
    with open_text(path) as handle:
        handle.write(text)


class GeonKitError(Exception):
    """A refused or failed command. `code` becomes the process exit code."""

    def __init__(self, message: str, code: int = 1):
        super().__init__(message)
        self.message = message
        self.code = code
