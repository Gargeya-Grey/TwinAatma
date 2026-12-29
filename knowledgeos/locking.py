"""Cross-process writer ownership, released by the operating system when a process ends.

The lock of the system on ``<name>.guard`` is the only thing that says "busy". A file that
stands for an owner can stay behind when its process is stopped, and then it refuses every
later writer. Version 0.5.1 and older wrote such a file under ``<name>`` while they held
the guard, so one that is found by a holder of the guard is old, and it is removed.
"""
from __future__ import annotations

import contextlib
import errno
import os
import stat
import threading
import time
from pathlib import Path

_MUTEXES = {}
_MUTEX_GUARD = threading.Lock()
_HELD = threading.local()


def _is_plain(info) -> bool:
    reparse = getattr(info, "st_file_attributes", 0) & getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0)
    return stat.S_ISREG(info.st_mode) and info.st_nlink <= 1 and not reparse


def _plain(path: Path) -> bool:
    """True when a plain file stands there, false for nothing. Anything else is refused."""
    try:
        info = path.lstat()
    except FileNotFoundError:
        return False
    if not _is_plain(info):
        raise OSError(f"Lock is not a file or is not a plain single-link file: {path}")
    return True


def _take(fd: int) -> None:
    os.lseek(fd, 0, 0)
    if os.name == "nt":
        import msvcrt
        msvcrt.locking(fd, msvcrt.LK_NBLCK, 1)
    else:
        import fcntl
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)


def _give_back(fd: int) -> None:
    os.lseek(fd, 0, 0)
    if os.name == "nt":
        import msvcrt
        msvcrt.locking(fd, msvcrt.LK_UNLCK, 1)
    else:
        import fcntl
        fcntl.flock(fd, fcntl.LOCK_UN)


@contextlib.contextmanager
def file_lock(path: Path, timeout=10.0, message="Another writer is busy; try again shortly"):
    path = Path(path).absolute()
    key = str(path)
    deadline = time.monotonic() + timeout
    with _MUTEX_GUARD:
        mutex = _MUTEXES.setdefault(key, threading.RLock())
    if not mutex.acquire(timeout=max(0.0, timeout)):
        raise TimeoutError(message)
    held = _HELD.__dict__.setdefault("paths", set())
    if key in held:
        try:
            yield
        finally:
            mutex.release()
        return
    fd = None
    try:
        guard = path.with_name(path.name + ".guard")
        path.parent.mkdir(parents=True, exist_ok=True)
        _plain(path)
        _plain(guard)
        fd = os.open(guard, os.O_CREAT | os.O_RDWR | getattr(os, "O_NOFOLLOW", 0), 0o600)
        if not _is_plain(os.fstat(fd)):
            raise OSError("Unsafe lock guard")
        while True:
            try:
                _take(fd)
                break
            except OSError as exc:
                if exc.errno not in (errno.EACCES, errno.EAGAIN, errno.EDEADLK):
                    raise
                if time.monotonic() >= deadline:
                    raise TimeoutError(message) from exc
                time.sleep(0.025)
        held.add(key)
        try:
            if _plain(path):
                path.unlink()
            yield
        finally:
            held.discard(key)
            with contextlib.suppress(OSError):
                _give_back(fd)
    finally:
        if fd is not None:
            os.close(fd)
        mutex.release()
