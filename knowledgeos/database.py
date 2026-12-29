"""The filesystem boundary for the note index and SQLite's writable sidecars."""
from __future__ import annotations

import os
from pathlib import Path
import sqlite3
import stat
import tempfile

from knowledgeos.data_ops import plain_vault_path


def checked_database_path(database: Path | str) -> Path:
    """Refuse redirects and non-plain files before SQLite can touch any of them."""
    database = Path(os.path.abspath(database))
    for suffix in ("", "-wal", "-shm", "-journal"):
        path = plain_vault_path(Path(database.anchor), Path(str(database) + suffix))
        try:
            info = path.lstat()
        except FileNotFoundError:
            continue
        if not stat.S_ISREG(info.st_mode):
            raise ValueError(f"Refusing non-regular SQLite path: {path}")
    return database


class ReadOnlyDatabase(sqlite3.Connection):
    """An index in a place that takes no writes."""


def connect_database(database: Path | str, *, timeout: float = 5.0) -> sqlite3.Connection:
    """Open the checked disk index with the caller's existing busy timeout.

    A reader of this kind of index writes beside it. In a folder that takes no writes and on a
    full disk, the file is opened as one that nobody changes.
    """
    path = checked_database_path(database)
    there = path.exists()
    if not there or os.access(path, os.W_OK) and os.access(path.parent, os.W_OK):
        conn = sqlite3.connect(path, timeout=timeout)
        try:
            if there:
                conn.execute("SELECT name FROM sqlite_master LIMIT 1").fetchone()
            return conn
        except sqlite3.OperationalError as error:
            if is_busy(error):
                return conn
            conn.close()
        except sqlite3.DatabaseError:
            return conn  # no database at all: the caller's own question says so
    return sqlite3.connect(path.as_uri() + "?mode=ro&immutable=1", uri=True, timeout=timeout,
                           factory=ReadOnlyDatabase)


def is_busy(error: sqlite3.Error) -> bool:
    return "locked" in str(error).lower() or "busy" in str(error).lower()


def takes_new_data(folder: Path, size: int) -> bool:
    """Whether a file of this size can be written here. Asked before a file that is there is given up."""
    try:
        with tempfile.TemporaryFile(dir=folder) as probe:
            for _ in range(size // 65536 + 1):
                probe.write(bytes(65536))
            probe.flush()
            os.fsync(probe.fileno())
        return True
    except OSError:
        return False
