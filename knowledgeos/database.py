"""The filesystem boundary for the note index and SQLite's writable sidecars."""
from __future__ import annotations

import os
from pathlib import Path
import sqlite3
import stat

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


def connect_database(database: Path | str, *, timeout: float = 5.0) -> sqlite3.Connection:
    """Open the checked disk index with the caller's existing busy timeout.

    A reader of this kind of index writes beside it. On a disk or in a folder that takes no
    writes, the file is opened as one that nobody changes.
    """
    path = checked_database_path(database)
    if path.exists() and not (os.access(path, os.W_OK) and os.access(path.parent, os.W_OK)):
        return sqlite3.connect(path.as_uri() + "?mode=ro&immutable=1", uri=True, timeout=timeout)
    return sqlite3.connect(path, timeout=timeout)
