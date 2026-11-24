from __future__ import annotations

import fcntl
import time
from contextlib import contextmanager
from pathlib import Path

from . import GeonKitError


@contextmanager
def locked(lock_file: Path, timeout: float = 10.0):
    """Hold an exclusive flock on lock_file; the kernel drops it if the process dies."""
    lock_file = Path(lock_file)
    lock_file.parent.mkdir(parents=True, exist_ok=True)
    with open(str(lock_file), "a+") as handle:
        deadline = time.monotonic() + timeout
        while True:
            try:
                fcntl.flock(handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
                break
            except OSError:
                if time.monotonic() >= deadline:
                    raise GeonKitError("could not acquire lock: %s" % lock_file)
                time.sleep(0.01)
        try:
            yield
        finally:
            fcntl.flock(handle.fileno(), fcntl.LOCK_UN)
