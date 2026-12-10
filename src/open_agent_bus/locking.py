from __future__ import annotations

import errno
import os
import time
from contextlib import contextmanager
from pathlib import Path
from typing import Iterator

if os.name == "nt":
    import msvcrt
else:
    import fcntl


class LockTimeout(TimeoutError):
    """Raised when the bus data lock cannot be acquired in time."""


# Errors an OS reports for "someone else holds the lock right now".
_CONTENTION_ERRNOS = {
    errno.EACCES,
    errno.EAGAIN,
    errno.EWOULDBLOCK,
    errno.EDEADLK,
}
_WINDOWS_LOCK_VIOLATION = 33  # ERROR_LOCK_VIOLATION


def _try_lock(fd: int) -> None:
    if os.name == "nt":
        os.lseek(fd, 0, os.SEEK_SET)
        msvcrt.locking(fd, msvcrt.LK_NBLCK, 1)
    else:
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)


def _unlock(fd: int) -> None:
    if os.name == "nt":
        os.lseek(fd, 0, os.SEEK_SET)
        msvcrt.locking(fd, msvcrt.LK_UNLCK, 1)
    else:
        fcntl.flock(fd, fcntl.LOCK_UN)


def _is_contention(exc: OSError) -> bool:
    if exc.errno in _CONTENTION_ERRNOS:
        return True
    return getattr(exc, "winerror", None) == _WINDOWS_LOCK_VIOLATION


@contextmanager
def exclusive_lock(
    lock_path: Path | str,
    *,
    timeout: float = 10.0,
) -> Iterator[None]:
    """Cross-process exclusive lock held by the operating system.

    The lock covers one byte of the lock file and is released by the OS when
    the holding process exits or is killed, so a crashed writer cannot leave a
    stale lock that blocks every later command. Both the HTTP service and the
    CLI fallback use this so they never rewrite the JSONL store at the same
    time.
    """

    path = Path(lock_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    deadline = time.monotonic() + timeout
    fd = os.open(str(path), os.O_RDWR | os.O_CREAT, 0o600)
    try:
        while True:
            try:
                _try_lock(fd)
                break
            except OSError as exc:
                if not _is_contention(exc):
                    raise
                if time.monotonic() >= deadline:
                    raise LockTimeout(f"timed out waiting for lock: {path}") from exc
                time.sleep(0.02)
        try:
            yield
        finally:
            _unlock(fd)
    finally:
        os.close(fd)
