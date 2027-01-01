"""Build the SQLite search index for a vault: notes, links, and FTS5 body text.

Stdlib only. Runs in-process so the agent runtime and the binary never need scripts/.

One path keeps the index fresh. `observe_sources` reads every note of the vault, once per
request, and judges it by the remembering policy. `manifest_diff` compares what was read
with the signed manifest, and the rows of the index with the digest in it. When they
differ, `rebuild_index` takes the same observation and writes only the notes that changed.
Nothing from an earlier run is trusted: an index that does not match its signed digest is
built again from the files.
"""
from __future__ import annotations

import contextlib
import datetime
import hashlib
import json
import os
import re
import sqlite3
import stat
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any, Callable, Collection, Iterator

from knowledgeos.data_ops import is_side_file, personal_note_paths
from knowledgeos.database import ReadOnlyDatabase, checked_database_path, connect_database, is_busy, keep_in_memory, kept_in_memory, takes_new_data
from knowledgeos.links import build_note_lookup, extract_raw_links, normalize_link
from knowledgeos.parser import parse_frontmatter, split_frontmatter
from knowledgeos.words import composed, spaced, unspaced

DB_NAME = "knowledge_index.db"
MANIFEST_REL = ".knowledgeos/index-manifest.json"
LOCK_REL = ".knowledgeos/index-rebuild.lock"
LOCK_STALE_SECONDS = 600.0
LOCK_WAIT_SECONDS = 30.0

# Never indexed: tool state, editor state, vendor code, trash.
SKIP_DIRS = {
    ".git",
    ".hg",
    ".svn",
    ".knowledgeos",
    ".trash",
    ".obsidian",
    ".agents",
    ".claude",
    ".cursor",
    ".codex",
    ".grok",
    ".commandcode",
    "node_modules",
    "__pycache__",
    ".venv",
    "venv",
}

# How long `index_state` waits for the write lock before calling the database locked.
# This is the tool's first call of a chat; two seconds is the whole patience budget.
LOCK_PROBE_SECONDS = 1.5

# `AGENTS.md` is the operating contract that an assistant reads directly, here and in the folder of
# any project. It is not a note, so it is not indexed, and `doctor` names it. It is still readable by
# explicit path. Outside the main folder only the exact name counts: `Tools/Claude.md` is a note.
PRODUCT_FILES = {"agents.md", "claude.md"}
_INSTRUCTIONS = {"AGENTS.md", "CLAUDE.md"}

# Repository plumbing that only exists because this folder is the toolkit's own checkout.
# Skipped **only** when the vault is that checkout: in a user's vault `Changelog.md` or
# `README.md` is a normal note, and skipping it made it unsearchable while
# `memory_get_note` still read it — the search index and the reader disagreed about what
# a note is, and the README promised the root was searchable.
ROOT_SKIP_FILES = {
    "contributing.md",
    "security.md",
    "code_of_conduct.md",
    "changelog.md",
    "readme.md",
    "license",
    "license.md",
}

# Folders that exist only in the toolkit checkout. The validator used to keep its own,
# slightly different list, so `search` and `validate` disagreed about the note set in the
# project whose ADR says there is exactly one. They now both walk `iter_markdown`.
TOOLKIT_ONLY_DIRS = {"docs", "work", "outputs", "tests", "test", "fixtures", "scripts", "knowledgeos", "build", "dist"}


def _is_toolkit_repo(vault: Path) -> bool:
    """True when this vault *is* the toolkit checkout, not a user's vault."""
    return (vault / "pyproject.toml").is_file() and (vault / "knowledgeos").is_dir()


def _is_conflict_copy(path: Path) -> bool:
    """True for `init`'s unmerged duplicates: `Self.new.md` next to `Self.md`.

    `_Plan.write` names them ``stem + ".new" + suffix``, so a conflict copy only exists
    beside the file it refused to overwrite. Testing the *name* alone also matched a
    user's own note called `notes.new.md`, which then existed on disk but was never
    searchable. Requiring the original to be present tells the two apart exactly.
    """
    name = path.name
    if ".new." not in name.lower():
        return False
    stem, _, suffix = name.rpartition(".new.")
    if not stem:
        return False
    return path.with_name(f"{stem}.{suffix}").exists()


def _skip_root_name(vault: Path, name: str) -> bool:
    lowered = name.lower()
    if lowered in PRODUCT_FILES:
        return True
    return lowered in ROOT_SKIP_FILES and _is_toolkit_repo(vault)

# `links` is looked up by its source each time a note changes.
_SCHEMA = ("""
CREATE TABLE notes (
  id INTEGER PRIMARY KEY,
  title TEXT NOT NULL,
  path TEXT UNIQUE NOT NULL,
  type TEXT NOT NULL DEFAULT 'concept',
  tags TEXT,
  project TEXT,
  status TEXT NOT NULL DEFAULT 'draft',
  created TEXT,
  updated TEXT,
  description TEXT,
  resource TEXT,
  timestamp TEXT,
  schema TEXT,
  file_hash TEXT,
  entity_id TEXT,
  confidence TEXT,
  last_reviewed TEXT,
  outcome_status TEXT,
  review_after TEXT,
  lesson TEXT
)""", """
CREATE TABLE links (
  id INTEGER PRIMARY KEY,
  source TEXT NOT NULL,
  destination TEXT NOT NULL,
  raw_destination TEXT,
  FOREIGN KEY (source) REFERENCES notes(path)
)""", "CREATE INDEX links_by_source ON links(source)", """
CREATE VIRTUAL TABLE notes_fts USING fts5(
  path UNINDEXED,
  title,
  body,
  tags,
  description,
  questions,
  tokenize = 'porter unicode61'
)""")

_INSERT_FTS_SQL = "INSERT INTO notes_fts(path, title, body, tags, description, questions) VALUES (?, ?, ?, ?, ?, ?)"
_INSERT_NOTE_SQL = """INSERT OR REPLACE INTO notes
  (title, path, type, tags, project, status, created, updated, description, resource, timestamp, schema, file_hash,
   entity_id, confidence, last_reviewed, outcome_status, review_after, lesson)
  VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)"""


# --------------------------------------------------------------------------- #
# vault scanning and manifest
# --------------------------------------------------------------------------- #


def _leads_elsewhere(info: os.stat_result) -> bool:
    """Symlink, junction or other reparse point (Windows junctions are not symlinks)."""
    return stat.S_ISLNK(info.st_mode) or bool(
        getattr(info, "st_file_attributes", 0) & getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0))


def iter_markdown(vault: Path) -> list[Path]:
    """All indexable markdown files, confined to the real vault directory.

    This list holds profile drafts. A route that returns notes uses `iter_notes`.
    """
    return _markdown_inventory(vault)


def iter_notes(vault: Path) -> list[Path]:
    """The files that are notes: every indexable file except an undecided profile draft.

    Every route that returns notes and lists files itself starts here, so the draft rule
    is not repeated per route. `tests/test_draft_is_not_memory.py` names each caller of
    the plain list and why it may see a draft.
    """
    from knowledgeos.search import is_undecided_draft

    return [path for path in _markdown_inventory(vault)
            if not is_undecided_draft(path.relative_to(vault).as_posix())]


def _is_link(path: Path) -> bool:
    try:
        return _leads_elsewhere(os.lstat(path))
    except OSError:
        return True


_OTHER_MARKDOWN = (".markdown", ".mdown", ".mkd", ".mdx")


def _markdown_inventory(vault: Path, left_out: dict[str, str] | None = None,
                        by_rule: dict[str, str] | None = None) -> list[Path]:
    """The Markdown files of the vault, without following a link.

    ``left_out`` gets each file and folder that cannot be looked at, or that is a link,
    with the reason (`remembering.WHY_WITHHELD`). The rest of the vault is not concerned.
    ``by_rule`` gets each file that this walk passes over by its name or its folder, so that
    `doctor` can account for every Markdown file. A new rule here has to write into it:
    `tests/test_left_out.py` compares the disk with what is in memory and what is named.
    """
    vault = vault.resolve()
    out: list[Path] = []
    toolkit_repo = _is_toolkit_repo(vault)
    left_out = {} if left_out is None else left_out
    passed: dict[str, str] = {} if by_rule is None else by_rule

    def skipped_directory(current: Path, name: str) -> bool:
        # Root templates are authoring instructions; nested Templates can hold notes.
        return (name in SKIP_DIRS or current == vault and name == "Templates"
                or toolkit_repo and current == vault and name in TOOLKIT_ONLY_DIRS)

    def leave_out(path: Path, reason: str) -> None:
        left_out[path.relative_to(vault).as_posix()] = reason

    pending = [vault]
    while pending:
        current = pending.pop()
        folders, files = [], []
        try:
            with os.scandir(current) as entries:
                for entry in entries:
                    note = entry.name.lower().endswith(".md")
                    # These names are excluded as directories and cannot be Markdown files.
                    if not note and skipped_directory(current, entry.name):
                        if by_rule is not None and not entry.name.startswith(".") and entry.name in SKIP_DIRS:
                            passed.update({Path(folder, name).relative_to(vault).as_posix(): "program_folder"
                                           for folder, _folders, names in os.walk(entry.path) for name in names if name.lower().endswith((".md", *_OTHER_MARKDOWN))})
                        continue
                    if by_rule is not None and entry.name.lower().endswith(_OTHER_MARKDOWN) and entry.is_file(follow_symlinks=False):
                        passed[(current / entry.name).relative_to(vault).as_posix()] = "other_ending"
                    try:
                        folder = entry.is_dir(follow_symlinks=False)
                        if (folder or not note) and not entry.is_symlink():
                            leads_away = folder and _leads_elsewhere(entry.stat(follow_symlinks=False))
                        else:
                            leads_away = not note and entry.is_dir()
                    except OSError:
                        if note or not entry.name.count("."):
                            leave_out(current / entry.name, "unreadable")
                        continue
                    if leads_away:
                        leave_out(current / entry.name, "link")
                    elif folder and not skipped_directory(current, entry.name):
                        folders.append(entry.name)
                    elif note and not folder:
                        files.append(entry.name)
        except FileNotFoundError:
            continue
        except OSError:
            if current == vault:
                raise
            leave_out(current, "unreadable")
            continue
        pending += [current / name for name in reversed(folders)]
        for name in files:
            path = current / name
            if name in _INSTRUCTIONS or current == vault and _skip_root_name(vault, name):
                if name.lower() in PRODUCT_FILES:
                    passed[path.relative_to(vault).as_posix()] = "instructions"
                continue
            # `init` writes `<stem>.new<suffix>` when it refuses to overwrite a user's
            # file. Those are unmerged duplicates: indexing them makes `kos:person:self`
            # resolve to `People/Self.new.md` and turns search into a coin flip. Match
            # the exact shape `init` produces — a plain substring test also hid
            # legitimate notes called `thing.new.md` from search entirely.
            if is_side_file(path):
                continue
            if _is_conflict_copy(path):
                passed[path.relative_to(vault).as_posix()] = "copy_of_init"
                continue
            # The walk starts at the real vault folder and enters no link, so a plain file
            # it meets is inside the vault.
            try:
                info = os.lstat(path)
            except FileNotFoundError:
                continue
            except OSError:
                leave_out(path, "unreadable")
                continue
            if _leads_elsewhere(info):
                leave_out(path, "link")
            elif stat.S_ISREG(info.st_mode):
                out.append(path)
    return personal_note_paths(vault, out)


class Sources(dict):
    """The notes that may be remembered: ``{path: [size, mtime_ns, sha256]}`` of what was read.

    ``left_out`` names each file and folder that is not in memory although nobody asked for
    that, with the reason. The rest of the memory works without it. `doctor` tells the
    person, and an answer to an assistant says how many there are.
    """

    def __init__(self):
        super().__init__()
        self.left_out: dict[str, str] = {}

    @property
    def unread(self) -> int:
        """Without links: a linked folder is a choice of the person, and no question changes it."""
        return sum(reason != "link" for reason in self.left_out.values())


def observe_sources(vault: Path) -> Sources:
    """Read and judge every note of the vault.

    The whole file is read and hashed. A same-size edit inside one filesystem timestamp
    tick, or by a tool that keeps the time, is invisible to size and time alone.
    """
    from knowledgeos.remembering import RememberingPolicy, _AdmittedSource, _UnavailableSource, notes_seen

    policy = RememberingPolicy(vault)
    policy.learn()
    sources = Sources()
    for path in _markdown_inventory(vault, sources.left_out):
        observed = policy._observe_source(path)
        if isinstance(observed, _UnavailableSource) and observed.reason != "gone":
            sources.left_out[path.relative_to(vault).as_posix()] = observed.reason
        elif isinstance(observed, _AdmittedSource):
            sources[path] = list(observed.signature)
    notes_seen(vault, {path.relative_to(vault.resolve()).as_posix(): signature[-1] for path, signature in sources.items()})
    return sources


def _relative_keys(vault: Path, sources: dict[Path, list[Any]]) -> dict[str, list[Any]]:
    """The observed notes by the name the manifest and the index give them."""
    return {path.relative_to(vault).as_posix(): signature for path, signature in sources.items()}


def manifest_path(vault: Path) -> Path:
    return vault / MANIFEST_REL


def _manifest(files: dict[str, Any], digest: str | None) -> dict[str, Any]:
    """What was indexed. An index that another version of the toolkit wrote is built again."""
    from knowledgeos import __version__

    manifest = {
        "version": __version__,
        "built_at": datetime.datetime.now(datetime.timezone.utc).isoformat(),
        "files": files,
    }
    if digest:
        manifest["index"] = digest
    return manifest


def _manifest_mac(payload: dict[str, Any]) -> str | None:
    """HMAC over the manifest body, using the install's gate key.

    The manifest is the *freshness authority*: `manifest_diff` compares the vault to it
    and, when they agree, `search` is not rebuilt. It lives inside the vault, so an agent
    that can write notes can write it — and writing a manifest that claims the current
    files are already indexed silently disables the check. The reviewer did exactly that:
    edited a note, rewrote the manifest to match the file, and `search` went on quoting
    "human reviewer must sign off" from a note that now said deploys were automated, with
    `index_locked` False and `doctor` printing PASSED.

    An unsigned manifest is therefore not trusted. A missing or broken signature means
    "cannot vouch for this", which sends the caller down the rebuild path — the safe
    direction, because a rebuild always produces the truth.
    """
    try:
        from knowledgeos.gate import _signing_key

        key = _signing_key()
    except Exception:
        return None
    if not key:
        return None
    import hashlib
    import hmac

    body = {k: v for k, v in payload.items() if k != "mac"}
    canonical = json.dumps(body, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return hmac.new(key, canonical, hashlib.sha256).hexdigest()


def index_digest(conn: sqlite3.Connection) -> str | None:
    """A digest over all that the index file holds, or ``None`` when it cannot be read.

    The index lies in the vault, so anything that writes notes can write it. Each earlier
    digest covered a part, and the next review changed another: a title, a column of
    `notes`, then a trigger that dropped each new row after the check. So this one names
    no table. It takes every definition in the file and every row of every table, also of
    the tables in which SQLite keeps the words of the text index.
    """
    import hashlib

    digest = hashlib.sha256()

    def feed(values: Any) -> None:
        for value in values:
            # Tagged and length-prefixed, because `str(value)` alone is not injective.
            # ``NULL`` and the four characters ``None`` hashed to the same bytes, so a
            # one-word `UPDATE notes SET description = 'None'` was invisible to
            # `manifest_diff` — the digest that exists to notice exactly that. The tag
            # also keeps a number from impersonating its own text.
            if value is None:
                digest.update(b"N")
            else:
                if isinstance(value, bytes):
                    tag, payload = b"B", value
                elif isinstance(value, int):
                    tag, payload = b"I", str(value).encode("utf-8", "replace")
                elif isinstance(value, float):
                    tag, payload = b"F", value.hex().encode("ascii")
                else:
                    tag, payload = b"S", str(value).encode("utf-8", "replace")
                digest.update(tag)
                digest.update(str(len(payload)).encode())
                digest.update(b":")
                digest.update(payload)
            digest.update(b"\x00")
        digest.update(b"\x1e")

    try:
        if conn.in_transaction:
            # A savepoint makes the text index write the words it still holds in memory.
            conn.execute("SAVEPOINT digest")
            conn.execute("RELEASE digest")
        objects = conn.execute("SELECT type, name, tbl_name, sql FROM sqlite_master ORDER BY type, name").fetchall()
        for kind, name, table, sql in objects:
            feed((kind, name, table, sql))
            # A view and a virtual table hold no rows of their own.
            if kind == "table" and not str(sql).upper().startswith("CREATE VIRTUAL"):
                for row in conn.execute(f"SELECT * FROM {_quoted(name)}"):
                    feed(row)
    except (sqlite3.Error, ValueError, TypeError):
        return None
    return digest.hexdigest()


def _quoted(name: str) -> str:
    return '"' + name.replace('"', '""') + '"'


def load_manifest(vault: Path) -> dict[str, Any] | None:
    from knowledgeos import __version__

    path = manifest_path(vault)
    if not path.exists():
        return None
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    if not isinstance(data, dict) or data.get("version") != __version__:
        return None
    if not isinstance(data.get("files"), dict):
        return None
    stored = data.get("mac")
    expected = _manifest_mac(data)
    if not stored or not expected:
        # No key, or a manifest written before signing: re-derive rather than trust.
        return None
    import hmac

    if not hmac.compare_digest(str(stored), expected):
        return None
    return data


def _state_dir(vault: Path) -> Path:
    """``<vault>/.knowledgeos`` with the shared containment check."""
    from knowledgeos.vaultstate import state_dir

    return state_dir(vault)


def save_manifest(vault: Path, manifest: dict[str, Any]) -> None:
    """Write the manifest through the shared atomic writer.

    It used to stage at ``<name>.tmp`` — a name an agent can compute — so a hardlink
    planted there made an ordinary index refresh replace the linked file with manifest
    JSON. The writer in ``knowledgeos.textio`` picks an unpredictable name and refuses
    anything that is not a single-link regular file.
    """
    from knowledgeos.textio import atomic_write

    path = manifest_path(vault)
    _state_dir(vault)
    manifest = dict(manifest)
    mac = _manifest_mac(manifest)
    if mac:
        manifest["mac"] = mac
    atomic_write(path, json.dumps(manifest, indent=0, sort_keys=True) + "\n", "\n")
    keep_in_memory(vault / DB_NAME, None, None)  # the index on the disk is the newer one from here on


def manifest_diff(vault: Path, sources: dict[Path, list[Any]] | None = None) -> tuple[bool, str]:
    """``(changed, reason)``: do the notes on disk and the index still agree with the manifest?

    The reason names no note. It goes into the start of a chat, and the note that changed
    may be the one that was just marked private or forgotten.

    ``sources`` is what this request read already, from `observe_sources`.
    """
    stored = load_manifest(vault)
    if stored is None:
        return True, "manifest_missing"
    disk = _relative_keys(vault, observe_sources(vault) if sources is None else sources)
    indexed = stored["files"]
    for reason, paths in (("added", disk.keys() - indexed.keys()),
                          ("removed", indexed.keys() - disk.keys()),
                          ("modified", {path for path in disk if disk[path] != indexed.get(path)})):
        if paths:
            return True, reason
    # The files agree with the manifest. Do the index's rows?
    #
    # They are not the same question. A rewritten `notes_fts.body` leaves every file
    # untouched, so the checks above say fresh while `search` quotes text that exists
    # nowhere and, in the other direction, hides the words the note really contains.
    # The digest is inside the manifest HMAC (keyed from outside the vault), so this
    # comparison cannot be satisfied by editing the vault.
    expected_index = stored.get("index")
    if not expected_index:
        return True, "index_digest_missing"
    db_path = vault / DB_NAME
    state = index_state(db_path)
    if state not in ("ok", "unwritable"):
        return True, "index_" + state
    try:
        conn = connect_database(db_path, timeout=2.0)
        try:
            digest = index_digest(conn)
            covered = digest is not None and _indexed_paths(conn) == disk.keys()
        finally:
            conn.close()
    except sqlite3.Error:
        digest = None
    if digest is None or digest != expected_index:
        return True, "index_tampered"
    if not covered:
        return True, "index_source_coverage"
    return False, "fresh"


def ensure_index_fresh(vault: Path) -> dict[str, Any]:
    """Read the vault once and bring the index up to date with it. Never asks the person.

    ``rebuilt`` says that the index was written and ``reason`` why. A refresh that failed is
    reported, not raised, because the rows already indexed are still useful: each is read
    from its note again before it is returned. ``busy``: another process holds the index and
    does the work. ``blocked``: a full disk, a lock that is a folder. Nobody else will finish
    this, so the person has to hear about it. This request then builds an index in memory from the
    notes that it has read, and is answered from that. ``unread_notes``: so many notes could not be
    read. They are left out, and the next request tries again.
    """
    out: dict[str, Any] = {"rebuilt": False, "reason": "index_locked"}
    # Never write to a database that another process holds: a write waits for the whole timeout.
    if index_state(vault / DB_NAME) == "locked":
        keep_in_memory(vault / DB_NAME, None, None)
        return {**out, "busy": True, "error": "another process is using the note index"}
    sources = None
    try:
        sources = observe_sources(vault)
        if sources.unread:
            out["unread_notes"] = sources.unread
        changed, out["reason"] = manifest_diff(vault, sources)
        if not changed:
            keep_in_memory(vault / DB_NAME, None, None)
            return out
        counts = rebuild_index(vault, sources)
        keep_in_memory(vault / DB_NAME, None, None)
        # A note that changed between the two looks. Its name may be private by now.
        failed = len(counts.pop("failed", ()))
        if failed:
            out["unread_notes"] = sources.unread + failed
        return {**out, "counts": counts, "rebuilt": True}
    except TimeoutError as exc:  # `IndexBusyError`
        return {**out, "busy": True, "error": str(exc)}
    except Exception as exc:  # noqa: BLE001 - reported to the caller, see above
        with contextlib.suppress(Exception):
            _build_in_memory(vault, sources)
        return {**out, "blocked": True, "error": f"{type(exc).__name__}: {exc}"}


def _build_in_memory(vault: Path, sources: dict[Path, list[Any]] | None) -> None:
    """The index of a request that cannot write one. It is used again while no note changes."""
    database = checked_database_path(vault / DB_NAME)
    notes = None if sources is None else _relative_keys(vault, sources)
    if notes is not None and kept_in_memory(database) == notes:
        return
    keep_in_memory(database, None, None)
    if notes is not None:
        conn = sqlite3.connect(":memory:", check_same_thread=False)
        files = list(sources)
        _write_index(conn, vault, files, build_note_lookup(files, vault))
        keep_in_memory(database, notes, conn)


# --------------------------------------------------------------------------- #
# health
# --------------------------------------------------------------------------- #


_REQUIRED_NOTE_COLUMNS = (
    "path",
    "title",
    "type",
    "tags",
    "project",
    "status",
    "created",
    "updated",
    "description",
    "outcome_status",
    "review_after",
    "lesson",
    "entity_id",
)
_REQUIRED_FTS_COLUMNS = ("path", "title", "body", "tags", "description", "questions")
_REQUIRED_LINK_COLUMNS = ("source", "destination", "raw_destination")


def index_coverage_problem(vault: Path | str) -> str | None:
    """``None`` when every markdown note on disk has a row, else what is missing.

    The schema check answers "can this database be queried"; it says nothing about
    whether it holds the vault. An index that is *shaped* right and empty answers every
    search with an empty list — which reads as "no note matches", the most confidently
    wrong answer the product can give. `doctor` called exactly that
    ``[OK] Index healthy`` and exited 0 in a 42-note vault.

    Rebuilding repairs it, so this is reported as a warning with the count, and
    `doctor` says which. It is deliberately not part of `index_state`: a read must not
    trigger a full vault walk, and the read path already repairs the index when the
    manifest says it disagrees.
    """
    vault = Path(vault)
    db_path = vault / DB_NAME
    on_disk = {p.relative_to(vault).as_posix() for p in observe_sources(vault)}
    try:
        conn = connect_database(db_path, timeout=2.0)
    except sqlite3.Error:
        return None  # the schema check reports this case better
    try:
        indexed = {row[0] for row in conn.execute("SELECT path FROM notes")}
        fulltext = {row[0] for row in conn.execute("SELECT path FROM notes_fts")}
    except sqlite3.Error as exc:
        return f"coverage could not be checked ({exc})"
    finally:
        conn.close()
    missing = sorted(on_disk - indexed)
    if indexed != fulltext:
        return "the metadata and full-text tables disagree about the note set"
    if indexed - on_disk:
        return f"{len(indexed - on_disk)} indexed notes are no longer on disk"
    if not missing:
        return None
    if len(missing) == len(on_disk):
        return f"it is empty, but the vault has {len(on_disk)} notes"
    return f"{len(missing)} of {len(on_disk)} notes are missing (for example {missing[0]})"


def _not_searchable(conn: sqlite3.Connection) -> str | None:
    rows = conn.execute(
        "SELECT name, type, sql FROM sqlite_master WHERE name IN "
        "('notes', 'notes_fts', 'links')"
    ).fetchall()
    found = {name: (kind, (sql or "")) for name, kind, sql in rows}
    for table in ("notes", "notes_fts", "links"):
        if table not in found:
            return f"it has no `{table}` table"
    fts_kind, fts_sql = found["notes_fts"]
    if fts_kind != "table" or not re.search(r"\bUSING\s+fts5\s*\(", fts_sql, re.I):
        # An ordinary table named `notes_fts` accepts writes and answers nothing, so
        # every search comes back empty and the emptiness looks like a real answer.
        return "`notes_fts` is not an FTS5 table"
    # Prove MATCH is executable; the text 'fts5' in an ordinary table's comment
    # or column name is not evidence that this is a virtual full-text table.
    conn.execute("SELECT rowid FROM notes_fts WHERE notes_fts MATCH ? LIMIT 1", ("schema_probe",)).fetchone()
    return None


# What a version after the first one added. An index that lacks no more than these is a sound one.
_ADDED_LATER = {"questions", "review_after", "lesson"}


def _missing_columns(conn: sqlite3.Connection, ignored: Collection[str] = ()) -> str | None:
    for table, wanted in (("notes", _REQUIRED_NOTE_COLUMNS), ("notes_fts", _REQUIRED_FTS_COLUMNS),
                          ("links", _REQUIRED_LINK_COLUMNS)):
        have = {row[1] for row in conn.execute(f"PRAGMA table_info({table})")}
        missing = [name for name in wanted if name not in have and name not in ignored]
        if missing:
            return f"`{table}` is missing {', '.join(missing)}"
    return None


def index_schema_problem(db_path: Path | str) -> str | None:
    """Why this database cannot answer a search, or ``None`` when it can.

    Checking that the *tables exist* is not enough, which round thirteen proved twice:
    a database with `notes` and `notes_fts` but no `links` reported "healthy", and so did
    one whose `notes_fts` was an ordinary table rather than an FTS5 one. In the second
    case `doctor` printed `[OK] Index healthy`, `search` silently returned nothing for a
    note that was right there, and `decisions()` raised
    `OperationalError: no such column: type` straight out of the tool surface.

    Column *types* are deliberately not checked: SQLite's are advisory and a vault that
    works must not be quarantined for `title TEXT` vs `title VARCHAR`. What matters is
    that every column a query names is there, and that `notes_fts` is really full-text —
    otherwise the queries that use `MATCH` fail at read time.
    """
    db_path = checked_database_path(db_path)
    try:
        conn = connect_database(db_path, timeout=2.0)
    except sqlite3.Error:
        return "it cannot be opened"
    try:
        return _not_searchable(conn) or _missing_columns(conn)
    except sqlite3.Error as exc:
        return f"it cannot be read ({exc})"
    finally:
        conn.close()


def index_state(db_path: Path | str) -> str:
    """One of ``ok``, ``missing``, ``corrupt``, ``locked``, ``unwritable``.

    Unsafe filesystem paths raise ValueError and are never quarantined.

    ``unwritable`` is a sound index on a full disk or in a folder without the right to write.
    It is read as before.

    ``locked`` is not corruption: another process is using the database and we
    must not move it aside.

    Detecting it needs a *write* probe. Reading two counts under WAL succeeds while a
    writer holds the database, because readers do not block on the writer — so the
    old ``SELECT count(*)`` returned ``ok``, the caller went on to rebuild, and the
    rebuild blocked for the whole busy timeout and then surfaced
    ``OperationalError: database is locked`` as the answer to the user's first
    message of the chat. ``BEGIN IMMEDIATE`` asks for the write lock, which is the
    thing that is actually contended.
    """
    db_path = checked_database_path(db_path)
    try:
        if not db_path.exists():
            return "missing"
        if db_path.stat().st_size == 0:
            return "missing"
    except OSError:
        return "missing"
    try:
        conn = connect_database(db_path, timeout=LOCK_PROBE_SECONDS)
        written = "unwritable" if isinstance(conn, ReadOnlyDatabase) else "ok"
        try:
            try:
                conn.execute("BEGIN IMMEDIATE")
                conn.execute("ROLLBACK")
            except sqlite3.OperationalError as exc:
                if is_busy(exc):
                    return "locked"
                written = "unwritable"
            conn.execute("SELECT count(*) FROM notes").fetchone()
            conn.execute("SELECT count(*) FROM notes_fts").fetchone()
        finally:
            conn.close()
    except sqlite3.DatabaseError as exc:
        return "locked" if is_busy(exc) else "corrupt"
    # Locked is decided by the probe above; everything else must also be *shaped* like an
    # index. `BEGIN IMMEDIATE` succeeds on a database with the wrong tables, and `doctor`
    # then reported it healthy while `decisions()` raised `no such column: type`.
    return written if index_schema_problem(db_path) is None else "corrupt"


# --------------------------------------------------------------------------- #
# quarantine + locking
# --------------------------------------------------------------------------- #


def _quarantine(db_path: Path) -> Path | None:
    """Move an unusable index aside so a rebuild can start clean. Never deletes data."""
    stamp = datetime.datetime.now().strftime("%Y%m%d-%H%M%S")
    for attempt in range(1000):
        suffix = f"{stamp}-{os.getpid()}" if attempt == 0 else f"{stamp}-{os.getpid()}-{attempt}"
        backup = db_path.with_name(f"{db_path.name}.corrupt-{suffix}")
        if backup.exists():
            continue
        try:
            db_path.replace(backup)
            # WAL sidecars belonging to the quarantined database would otherwise be
            # replayed into the fresh one, resurrecting the corruption.
            for sidecar_suffix in ("-wal", "-shm"):
                sidecar = db_path.with_name(db_path.name + sidecar_suffix)
                if sidecar.exists():
                    try:
                        sidecar.replace(backup.with_name(backup.name + sidecar_suffix))
                    except OSError:
                        pass
            return backup
        except OSError:
            return None
    return None


def _take_back(db_path: Path, backup: Path | None) -> None:
    """After a build that failed: no half index stays, and the old one is where it was."""
    for suffix in ("", "-wal", "-shm"):
        with contextlib.suppress(OSError):
            Path(str(db_path) + suffix).unlink()
        if backup:
            with contextlib.suppress(OSError):
                Path(str(backup) + suffix).replace(str(db_path) + suffix)


class IndexBusyError(TimeoutError):
    """Another process holds the rebuild lock or the database write lock.

    A subclass of ``TimeoutError`` so every existing handler keeps working, while the
    name says what happened. Callers that turn exceptions into tool responses should
    catch this rather than the builtin, which reads like a crash.
    """


class IndexLockUnusable(OSError):
    """The lock path exists but is not a lock we can use.

    Raised instead of blocking. The previous code treated *any* failure to create the
    lock file as "someone else is rebuilding", so a single ``mkdir`` at
    ``.knowledgeos/index-rebuild.lock`` — one ordinary write to the vault — made every
    rebuild fail forever: new notes stayed unsearchable, `breathe` swallowed the error,
    and `doctor` went on reporting a healthy index. A lock that cannot be taken is an
    environment fault the human has to be told about, not a normal busy state.
    """


@contextlib.contextmanager
def _rebuild_lock(vault: Path) -> Iterator[None]:
    from knowledgeos.locking import file_lock

    _state_dir(vault)
    with contextlib.ExitStack() as held:
        # Only the taking of the lock is judged here. What the work itself raises is no lock problem.
        try:
            held.enter_context(file_lock(
                vault / LOCK_REL, timeout=LOCK_WAIT_SECONDS,
                message="the note index is being rebuilt by another process; try again in a moment"))
        except TimeoutError as exc:
            raise IndexBusyError(str(exc)) from exc
        except OSError as exc:
            raise IndexLockUnusable(f"could not take {LOCK_REL}: {exc}") from exc
        yield


# --------------------------------------------------------------------------- #
# parsing
# --------------------------------------------------------------------------- #


def _title_from_note(path: Path, text: str, fm: dict) -> str:
    if fm.get("title"):
        return str(fm["title"])
    in_fence = False
    for line in text.splitlines():
        if line.startswith("```"):
            in_fence = not in_fence
            continue
        if not in_fence and line.startswith("# "):
            return line[2:].strip()
    return composed(path.stem)


MOST_QUESTIONS = 8


def _as_text(value: Any) -> str:
    if isinstance(value, list):
        return ", ".join(str(x) for x in value)
    return "" if value is None else str(value)


def questions_of(fm: dict) -> list[str]:
    """The questions that a note answers, as the assistant that saved it wrote them.

    They help to find the note. They are nobody's words about the person, so no answer shows them.
    """
    kept = fm.get("questions") or []
    return [str(question) for question in (kept if isinstance(kept, list) else [kept])][:MOST_QUESTIONS]


def searchable_text(title: str, body: str, fm: dict) -> tuple[str, str, str, str, str]:
    """All that the text index holds of a note.

    A found note is judged again by this same text (`MemoryAPI._refresh_rows`). When that
    was the text of the file, a note whose title is only its file name was found by the
    index and then dropped.
    """
    return (title, body, _as_text(fm.get("tags") or ""), _as_text(fm.get("description") or ""),
            "\n".join(questions_of(fm)))


def _process_file(args: tuple[Path, Path, dict[str, str], Any]):
    """Extract one note. Never consults the database: the file is the only authority.

    Round thirteen's critical defect was a cache here — `if rel in db_notes and
    db_notes[rel] == file_hash: return cached`. The comparison was against a column in
    the same writable database as the rows it vouched for, so writing the row and the
    hash together made the rebuild skip the file. The parameter is gone rather than left
    empty, because an empty parameter is an invitation to fill it in again.
    """
    path, vault, lookup, policy = args
    try:
        rel = path.relative_to(vault).as_posix()
        from knowledgeos.remembering import PolicyError, EXCLUDED, _AdmittedSource, _ExcludedSource
        observed = policy._observe_source(path)
        if isinstance(observed, _ExcludedSource):
            raise PolicyError(EXCLUDED)
        if not isinstance(observed, _AdmittedSource):
            raise OSError("source unavailable or changed while reading")
        text = composed(observed.shown)
        file_hash = observed.signature.sha256

        fm = parse_frontmatter(text)
        _, body_only = split_frontmatter(text)
        title = _title_from_note(path, text, fm)
        # *Every* field goes through `_as_text`. YAML does not only produce strings: a
        # frontmatter value written as a block list
        #
        #     description:
        #       - cost
        #       - risk
        #
        # is a Python `list`, and `parser.py` advertises that shape as supported. Handing
        # it to `sqlite3` raises `ProgrammingError: Error binding parameter 9: type 'list'
        # is not supported`, which the caller could only report as "degraded" — so ONE
        # ordinary note in a 42-note vault left `notes` and `notes_fts` with zero rows, no
        # manifest written, and every later search answered "Another process is using the
        # note index" while `doctor` printed `[OK] Index healthy` and passed. The
        # coercion used to cover only `tags`, `project` and `lesson`, which is exactly the
        # set of fields the author happened to think of.
        note_data = (
            title,
            rel,
            _as_text(fm.get("type") or "concept"),
            _as_text(fm.get("tags") or ""),
            _as_text(fm.get("project") or ""),
            _as_text(fm.get("status") or "draft"),
            _as_text(fm.get("created") or ""),
            _as_text(fm.get("updated") or ""),
            _as_text(fm.get("description") or ""),
            _as_text(fm.get("resource") or ""),
            _as_text(fm.get("timestamp") or ""),
            _as_text(fm.get("schema") or ""),
            file_hash,
            _as_text(fm.get("id") or ""),
            _as_text(fm.get("confidence") or ""),
            _as_text(fm.get("last_reviewed") or ""),
            _as_text(fm.get("outcome_status") or ""),
            _as_text(fm.get("review_after") or ""),
            _as_text(fm.get("lesson") or "")[:2000],
        )
        resolved_links = _resolved_links(body_only, rel, lookup)
        # Index the whole body. Truncating at 1 MB made the tail of a long note silently
        # unsearchable while `get_note` happily returned it.
        fts_row = (rel, *map(spaced, searchable_text(title, body_only, fm)))
        return (rel, (note_data, resolved_links, fts_row, observed.signature))
    except Exception as e:
        try:
            rel = str(path.relative_to(vault).as_posix())
        except ValueError:
            rel = str(path)
        return (rel, e)


def _indexed_paths(cur: sqlite3.Cursor | sqlite3.Connection) -> set[str]:
    """Every path the index knows about, from both tables.

    The reconcile needs the *set*, and the union of `notes` and `notes_fts`: reconciling
    only `notes` left an orphan full-text row behind after a `DELETE FROM notes`, and the
    note was then invisible to every list that reads `notes` while `search` still found
    it — two contradictory answers about the same note.
    """
    paths = {row[0] for row in cur.execute("SELECT path FROM notes").fetchall()}
    paths.update(row[0] for row in cur.execute("SELECT path FROM notes_fts").fetchall())
    return paths


# --------------------------------------------------------------------------- #
# rebuild
# --------------------------------------------------------------------------- #


def index_files(vault: Path | str, paths: list[Path]) -> dict[str, Any]:
    """Index specific files in place, for writes that must be searchable at once."""
    vault = checked_database_path(Path(vault) / DB_NAME).parent
    counts = _update_index(vault, None, paths)
    if counts is None:
        unsigned = "index" not in (load_manifest(vault) or {}) and (vault / DB_NAME).exists()
        # The rebuild takes the same lock and must start after the update let go of it.
        counts = rebuild_index(vault)
        if unsigned:
            counts["rebuilt"] = "no_signed_digest"
    return counts


def _update_index(vault: Path, sources: dict[Path, list[Any]] | None,
                  written: list[Path] = ()) -> dict[str, Any] | None:
    """Write only what changed since the index was signed, or ``None`` when it needs a rebuild.

    The index can be built on only when its rows match the digest in the signed manifest.
    That is checked under the write lock of the database, which is held to the end: a late
    check alone leaves a gap for another writer.
    """
    from knowledgeos.remembering import RememberingPolicy

    db_path = vault / DB_NAME
    if not db_path.exists():
        return None
    with _rebuild_lock(vault):
        stored = load_manifest(vault)
        if not (stored or {}).get("index"):
            return None
        conn = None
        try:
            try:
                conn = connect_database(db_path, timeout=30.0)
                conn.execute("PRAGMA busy_timeout=15000")
                conn.execute("BEGIN IMMEDIATE")
                trusted = index_digest(conn) == stored["index"]
            except sqlite3.Error as exc:
                if is_busy(exc):
                    raise
                trusted = False
            if not trusted or isinstance(conn, ReadOnlyDatabase):
                return None
            sources = observe_sources(vault) if sources is None else sources
            files = stored["files"]
            disk = _relative_keys(vault, sources)
            targets = [path for path, rel in zip(sources, disk)
                       if path in written or files.get(rel) != disk[rel]]
            cur = conn.cursor()
            indexed = _indexed_paths(cur)
            if not targets and indexed == disk.keys() == files.keys():
                return {"notes": 0, "links": 0, "fts_updates": 0, "removed": 0, "failed": []}
            lookup = build_note_lookup(list(sources), vault)
            counts, signatures = _upsert_files(cur, vault, targets, lookup, RememberingPolicy(vault))
            gone = indexed - disk.keys()
            _delete_notes(cur, gone)
            counts["removed"] = len(gone)
            if indexed != disk.keys():
                _renew_links(cur, indexed & disk.keys() - signatures.keys(), lookup)
            digest = index_digest(conn) or ""
            conn.commit()
            kept = {rel: files[rel] for rel in files.keys() & disk.keys() - set(counts["failed"])}
            save_manifest(vault, _manifest(kept | {rel: list(sig) for rel, sig in signatures.items()}, digest))
            return counts
        finally:
            if conn is not None:
                conn.close()


def _delete_notes(cur: sqlite3.Cursor, notes: Collection[str]) -> None:
    """Take notes out of all three tables.

    The text table cannot look up a path. One delete per note read the whole table each
    time, and a vault that gained thousands of notes at once took a minute.
    """
    cur.executemany("DELETE FROM notes WHERE path = ?", ((rel,) for rel in notes))
    cur.executemany("DELETE FROM links WHERE source = ?", ((rel,) for rel in notes))
    text_rows = [(rowid,) for rowid, path in cur.execute("SELECT rowid, path FROM notes_fts")
                 if path is not None and path in notes]
    cur.executemany("DELETE FROM notes_fts WHERE rowid = ?", text_rows)
    if text_rows:
        # A deleted row leaves its words in the lists of the text table until they are merged.
        cur.execute("INSERT INTO notes_fts(notes_fts) VALUES('optimize')")


def _insert_links(cur: sqlite3.Cursor, rel: str, links: list[tuple[str, str]]) -> int:
    cur.executemany("INSERT INTO links (source, destination, raw_destination) VALUES (?, ?, ?)",
                    ((rel, destination, raw) for destination, raw in links))
    return len(links)


def _resolved_links(body: str, rel: str, lookup: dict[str, str]) -> list[tuple[str, str]]:
    return [(normalize_link(raw, rel, lookup), str(raw)) for raw in extract_raw_links(body)]


def _renew_links(cur: sqlite3.Cursor, notes: set[str], lookup: dict[str, str]) -> None:
    """Resolve the links of unchanged notes again, because a note came, went or was renamed.

    The bodies in the index are the text of the notes: the digest was checked, and these
    notes did not change. A note without a link row holds no link.
    """
    bodies = cur.execute("SELECT path, body FROM notes_fts WHERE path IN (SELECT source FROM links)").fetchall()
    cur.executemany("DELETE FROM links WHERE source = ?", ((rel,) for rel in notes))
    for rel, body in bodies:
        if rel in notes:
            _insert_links(cur, rel, _resolved_links(unspaced(body), rel, lookup))


def _upsert_files(
    cur: sqlite3.Cursor,
    vault: Path,
    targets: list[Path],
    lookup: dict[str, str],
    policy: Any,
) -> tuple[dict[str, Any], dict[str, tuple[int, int, str]]]:
    work = [(path, vault, lookup, policy) for path in targets]
    if len(work) < 32:
        read = [_process_file(item) for item in work]
    else:
        with ThreadPoolExecutor(max_workers=min(8, os.cpu_count() or 2)) as executor:
            read = list(executor.map(_process_file, work))
    failed = [rel for rel, payload in read if isinstance(payload, Exception)]
    written = {rel: payload for rel, payload in read if not isinstance(payload, Exception)}
    _delete_notes(cur, written)
    link_count = 0
    signatures = {}
    for rel, (note_data, resolved_links, fts_row, signature) in written.items():
        cur.execute(_INSERT_NOTE_SQL, note_data)
        cur.execute(_INSERT_FTS_SQL, fts_row)
        link_count += _insert_links(cur, rel, resolved_links)
        signatures[rel] = signature
    return {
        "notes": len(signatures),
        "links": link_count,
        "fts_updates": len(signatures),
        "removed": 0,
        "failed": failed,
    }, signatures


def rebuild_index(vault: Path | str, sources: dict[Path, list[Any]] | None = None) -> dict[str, Any]:
    """Create or refresh ``<vault>/knowledge_index.db``. Returns counts.

    With ``sources``, what `observe_sources` read for this request, only the notes that
    changed are written. The whole index is built when there is none to build on.
    """
    vault = checked_database_path(Path(vault) / DB_NAME).parent
    if sources is not None:
        counts = _update_index(vault, sources)
        if counts is not None:
            return counts
    with _rebuild_lock(vault):
        md_files = list(observe_sources(vault) if sources is None else sources)
        lookup = build_note_lookup(md_files, vault)
        db_path = vault / DB_NAME
        state = index_state(db_path)
        if state == "corrupt" and is_of_an_older_version(db_path):
            state = "ok"
        # A write that fails says nothing about the index that is there. So it is given up only
        # when a new one of its size can be written.
        unusable = state in ("corrupt", "unwritable") or state == "ok" and not _can_be_emptied(db_path)
        if (unusable or state == "missing") and not takes_new_data(vault, db_path.stat().st_size if db_path.exists() else 0):
            raise OSError("The disk is full, or the memory folder takes no writes")
        backup = None
        if unusable:
            backup = _quarantine(db_path)
            if backup is None:
                raise OSError("The unusable note index could not be moved aside; it may still be open")
        try:
            if backup:
                print(f"Moved unusable index to {backup.name}", file=sys.stderr)
            conn = connect_database(db_path, timeout=30.0)
            try:
                conn.execute("PRAGMA journal_mode=WAL")
                conn.execute("PRAGMA busy_timeout=15000")
                counts, signatures = _write_index(conn, vault, md_files, lookup)
            finally:
                conn.close()
        except Exception:
            if backup or state == "missing":
                _take_back(db_path, backup)
            raise
        final_state = index_state(db_path)
        if final_state != "ok":
            raise OSError(f"The rebuilt note index is not usable ({final_state})")
        save_manifest(vault, _manifest(
            {rel: list(signature) for rel, signature in signatures.items()}, counts.pop("index_digest", None)))
        counts["index_state"] = final_state
        return counts


def _write_index(
    conn: sqlite3.Connection,
    vault: Path,
    md_files: list[Path],
    lookup: dict[str, str],
) -> tuple[dict[str, Any], dict[str, tuple[int, int, str]]]:
    """Every note into empty tables, in one transaction. Nothing of the old index is kept.

    A row, a trigger or a table that is only carried over is one that nobody checked. A
    reader sees the old index until the commit, and a failure leaves it as it was.
    """
    from knowledgeos.remembering import RememberingPolicy

    cur = conn.cursor()
    cur.execute("BEGIN IMMEDIATE")
    try:
        before = _indexed_paths(cur)
    except sqlite3.Error:
        before = set()
    _drop_everything(cur)
    for statement in _SCHEMA:
        cur.execute(statement)
    counts, signatures = _upsert_files(cur, vault, md_files, lookup, RememberingPolicy(vault))
    counts["removed"] = len(before - {path.relative_to(vault).as_posix() for path in md_files})
    counts["index_digest"] = index_digest(conn) or ""
    conn.commit()
    return counts, signatures


def is_of_an_older_version(db_path: Path) -> bool:
    """True for a sound index that only lacks a column. It is built again in its place, and
    nothing is put aside: all that it holds stands in the notes."""
    try:
        with contextlib.closing(connect_database(db_path, timeout=2.0)) as conn:
            return (_not_searchable(conn) is None and _missing_columns(conn) is not None and _missing_columns(conn, _ADDED_LATER) is None
                    and conn.execute("PRAGMA quick_check(1)").fetchone()[0] == "ok")
    except sqlite3.Error:
        return False


def _can_be_emptied(db_path: Path) -> bool:
    """False when the file holds something that SQLite does not take out, such as a broken
    virtual table. Such a file is moved aside, or no request could ever build the index."""
    conn = connect_database(db_path, timeout=30.0)
    try:
        cur = conn.cursor()
        cur.execute("BEGIN IMMEDIATE")
        try:
            _drop_everything(cur)
        except sqlite3.Error:
            return False
        finally:
            conn.rollback()
        return True
    finally:
        conn.close()


def _drop_everything(cur: sqlite3.Cursor) -> None:
    """Take out all that the file defines. Triggers and views go first, since they name tables.

    A virtual table takes the tables along in which it keeps its rows, so the list is read
    again after each one.
    """
    for kinds in ("'trigger', 'view'", "'table'"):
        while True:
            found = cur.execute(
                f"SELECT type, name FROM sqlite_master WHERE type IN ({kinds}) "
                "ORDER BY sql LIKE 'CREATE VIRTUAL%' DESC, name LIMIT 1").fetchone()
            if found is None:
                break
            cur.execute(f"DROP {found[0]} {_quoted(found[1])}")
