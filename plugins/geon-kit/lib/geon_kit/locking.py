from __future__ import annotations

import os
import time
from contextlib import contextmanager
from pathlib import Path

from . import GeonKitError

if os.name == "nt":
    import msvcrt

    def _try_lock(handle) -> None:
        # Byte 0 stands for the whole file; Windows drops the lock when the handle closes,
        # also when the process dies.
        handle.seek(0)
        msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)

    def _unlock(handle) -> None:
        handle.seek(0)
        msvcrt.locking(handle.fileno(), msvcrt.LK_UNLCK, 1)
else:
    import fcntl

    def _try_lock(handle) -> None:
        fcntl.flock(handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)

    def _unlock(handle) -> None:
        fcntl.flock(handle.fileno(), fcntl.LOCK_UN)


@contextmanager
def locked(lock_file: Path, timeout: float = 10.0):
    """Hold an exclusive lock on lock_file (flock, or msvcrt on Windows); the system
    drops it if the process dies."""
    lock_file = Path(lock_file)
    lock_file.parent.mkdir(parents=True, exist_ok=True)
    with open(str(lock_file), "a+") as handle:
        deadline = time.monotonic() + timeout
        while True:
            try:
                _try_lock(handle)
                break
            except OSError:
                if time.monotonic() >= deadline:
                    raise GeonKitError("could not acquire lock: %s" % lock_file)
                time.sleep(0.01)
        try:
            yield
        finally:
            _unlock(handle)
