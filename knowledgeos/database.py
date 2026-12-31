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
            conn.execute("PRAGMA secure_delete=ON")  # what is taken out of the index leaves no bytes in the file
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


# An index that a request built from the notes, because the one on the disk could not be brought up to date.
_in_memory: dict[str, tuple[object, sqlite3.Connection]] = {}


def keep_in_memory(database: Path, notes: object, conn: sqlite3.Connection | None) -> None:
    """Let `open_index` read from ``conn``, or from the disk again (None). ``notes`` says what it was built from."""
    if conn is None:
        _in_memory.pop(str(database), None)
    else:
        _in_memory[str(database)] = (notes, conn)


def kept_in_memory(database: Path) -> object:
    return _in_memory.get(str(database), (None,))[0]


def open_index(database: Path | str, *, timeout: float) -> sqlite3.Connection:
    """The index that a question is answered from. FileNotFoundError: there is none."""
    path = checked_database_path(database)
    kept = _in_memory.get(str(path))
    if kept:
        conn = sqlite3.connect(":memory:")
        kept[1].backup(conn)  # a copy, so no thread meets the connection of another
        return conn
    if not path.exists():
        raise FileNotFoundError(f"Index missing and could not be built at {path}")
    return connect_database(path, timeout=timeout)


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
