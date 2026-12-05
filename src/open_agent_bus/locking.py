from __future__ import annotations

import os
import time
from contextlib import contextmanager
from pathlib import Path
from typing import Iterator
from uuid import uuid4


class LockTimeout(TimeoutError):
    """Raised when the bus data lock cannot be acquired in time."""


@contextmanager
def exclusive_lock(
    lock_path: Path | str,
    *,
    timeout: float = 10.0,
    stale_after: float = 120.0,
) -> Iterator[None]:
    """Cross-process exclusive lock based on an O_EXCL lock file.

    The lock file contains the owner pid and a random token. A lock older than
    ``stale_after`` seconds is treated as abandoned and removed. Both the HTTP
    service and CLI fallback use this so they never rewrite the JSONL store at
    the same time.
    """

    path = Path(lock_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    token = uuid4().hex
    deadline = time.monotonic() + timeout
    fd: int | None = None

    while fd is None:
        try:
            fd = os.open(str(path), os.O_CREAT | os.O_EXCL | os.O_WRONLY)
        except FileExistsError:
            try:
                age = time.time() - path.stat().st_mtime
                if age > stale_after:
                    try:
                        path.unlink()
                    except FileNotFoundError:
                        pass
                    continue
            except FileNotFoundError:
                continue
            if time.monotonic() >= deadline:
                raise LockTimeout(f"timed out waiting for lock: {path}")
            time.sleep(0.02)

    try:
        os.write(fd, f"{os.getpid()} {token}\n".encode("ascii"))
        os.close(fd)
        fd = None
        yield
    finally:
        if fd is not None:
            try:
                os.close(fd)
            except OSError:
                pass
        try:
            owner = path.read_text(encoding="ascii", errors="ignore")
        except FileNotFoundError:
            owner = ""
        if token in owner:
            try:
                path.unlink()
            except FileNotFoundError:
                pass
