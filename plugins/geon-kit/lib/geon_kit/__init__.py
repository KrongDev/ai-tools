from __future__ import annotations

__version__ = "0.2.0"


class GeonKitError(Exception):
    """A refused or failed command. `code` becomes the process exit code."""

    def __init__(self, message: str, code: int = 1):
        super().__init__(message)
        self.message = message
        self.code = code
