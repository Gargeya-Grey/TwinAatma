"""Blended metadata + FTS5 search for KnowledgeOS."""
from __future__ import annotations

import sqlite3
import unicodedata
from pathlib import Path
from typing import Any

from knowledgeos.database import connect_database
from knowledgeos.words import composed, other_words, pieces, spaced

_QUESTION_STARTS = {"what", "which", "who", "where", "when", "why", "how", "help", "remind", "please", "can", "could", "would"}
_QUESTION_STOP_WORDS = {
    "a", "an", "the", "and", "or", "of", "for", "to", "in", "on", "at", "with", "about", "from",
    "i", "me", "my", "we", "our", "you", "your", "it", "this", "that", "do", "does", "did",
    "is", "are", "was", "were", "be", "have", "has", "had", "can", "could", "would", "should",
    "what", "which", "who", "where", "when", "why", "how", "help", "remind", "please", "tell",
    "choose", "find", "remember", "know", "need", "want", "prefer", "preferred",
}


def _tokens(raw: str) -> list[str]:
    """Letters/marks/digits of any script, so "café" and "नमस्ते" stay whole.

    ``\\w`` alone drops combining marks (Devanagari virama, vowel signs), which
    split a single word into fragments that no longer match the index.
    """
    out: list[str] = []
    buf: list[str] = []
    for ch in raw or "":
        category = unicodedata.category(ch)
        if category[0] in {"L", "M", "N"} or ch == "_":
            buf.append(ch)
        elif buf:
            out.append("".join(buf))
            buf = []
    if buf:
        out.append("".join(buf))
    return out


def _phrase(text: str) -> str:
    """The text as one FTS5 phrase, in the form the index holds."""
    return f'"{spaced(text)}"'


def _fts_query(raw: str) -> str:
    """Build a safe AND query, removing conversational scaffolding from questions.

    Uses Unicode letter/number categories so accented and non-Latin scripts
    survive; ASCII-only tokenising silently returned nothing for "café".
    """
    tokens = _tokens(raw)
    if len(tokens) >= 4 and tokens[0].lower() in _QUESTION_STARTS:
        tokens = [token for token in tokens if token.lower() not in _QUESTION_STOP_WORDS]
    return " AND ".join(map(_phrase, tokens[:12])) or '""'


_CONTEXT_SCAFFOLDING = _QUESTION_STOP_WORDS | {
    "s", "am", "as", "but", "by", "if", "then", "than", "into", "up", "out",
    "its", "there", "some", "any", "all", "more", "most", "very", "only",
    "each", "such", "these", "those", "their", "them", "also", "just", "so",
}
# Extra candidates fetched so that dropping navigation pages still leaves a full answer.
_SCAFFOLD_POOL = 16
_CONCEPT_INDEX: dict[str, tuple[int, ...]] | None = None


def _fold(word: str) -> str:
    """Casefold, and drop accents from Latin words, so "japonés" finds "japones"."""
    word = unicodedata.normalize("NFC", word.casefold())
    plain = "".join(ch for ch in unicodedata.normalize("NFKD", word) if not unicodedata.combining(ch))
    return plain if plain.isascii() else word


def _lookup_keys(word: str) -> list[str]:
    """The word, then its regular English base forms ("dinners" -> "dinner")."""
    key = _fold(word)
    keys = [key]
    if key.isascii() and " " not in key:
        for suffix, replacement in (("ies", "y"), ("es", ""), ("s", ""), ("ing", ""),
                                    ("ing", "e"), ("ed", ""), ("ed", "e")):
            if key.endswith(suffix) and len(key) - len(suffix) >= 3:
                keys.append(key[: len(key) - len(suffix)] + replacement)
    return keys


def _concept_index() -> dict[str, tuple[int, ...]]:
    global _CONCEPT_INDEX
    if _CONCEPT_INDEX is None:
        from knowledgeos.concepts import CLUSTERS

        index: dict[str, list[int]] = {}
        for number, cluster in enumerate(CLUSTERS):
            for entry in cluster:
                index.setdefault(_fold(entry), []).append(number)
        _CONCEPT_INDEX = {key: tuple(numbers) for key, numbers in index.items()}
    return _CONCEPT_INDEX


def _context_terms(raw: str) -> list[str]:
    return list(dict.fromkeys(token.lower() for token in _tokens(other_words(raw))
                              if token.lower() not in _CONTEXT_SCAFFOLDING))[:24]


def _concept_expansions(raw: str) -> list[str]:
    """Other words for the task's own concepts: synonyms and translations.

    A note often says the same thing in other words ("dinner" and "food") or in
    another language ("coffee" and "Kaffee"), and FTS only matches the words given.
    """
    from knowledgeos.concepts import CLUSTERS

    index = _concept_index()
    words = [token.lower() for token in _tokens(raw)]
    content = [word for word in words if word not in _CONTEXT_SCAFFOLDING]
    own = {_fold(word) for word in content}
    clusters: list[int] = []
    for word in content + [f"{first} {second}" for first, second in zip(words, words[1:])]:
        for key in _lookup_keys(word):
            if key in index:
                clusters.extend(index[key])
                break
    expansions: list[str] = []
    for number in dict.fromkeys(clusters):
        for entry in CLUSTERS[number]:
            if _fold(entry) not in own and entry not in expansions:
                expansions.append(entry)
    return expansions[:120]


def _context_query(raw: str) -> str:
    """Find candidate memories for a task, rather than require its every word.

    One query for the words and their concept expansions, so that a rare exact word
    still outweighs a common expansion in the bm25 order.
    """
    clauses: list[str] = []
    for term in _context_terms(raw):
        clauses.append(f'"{term}"')
        # Porter stems "explain" and "explanation" differently, so a long word also
        # matches by its first five letters.
        if len(term) >= 6 and term.isalpha():
            clauses.append(f'"{term[:5]}"*')
    clauses += map(_phrase, pieces(raw)[:48] + _concept_expansions(raw))
    return " OR ".join(clauses) or '""'


def _like(raw: str) -> str:
    """Escape LIKE wildcards so a literal '%' searches for '%'."""
    escaped = raw.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
    return f"%{escaped}%"


def _has_symbol(query: str) -> bool:
    """True when the query holds an emoji or another symbol, which FTS5 drops."""
    return any(unicodedata.category(ch) == "So" for ch in query)


def _note_rows(conn: sqlite3.Connection, where: str, values: tuple[Any, ...], limit: int,
               rank: str = "0.0") -> list[dict[str, Any]]:
    """Rows of the text index with what the metadata table says about each note.

    A snippet is quoted from the note itself, by `MemoryAPI._refresh_rows`.
    """
    return [dict(row) for row in conn.execute(
        f"""
        SELECT f.path, n.title, IFNULL(n.type, '') AS type, IFNULL(n.status, '') AS status,
               IFNULL(n.entity_id, '') AS entity_id, '' AS snippet, {rank} AS rank
        FROM notes_fts f LEFT JOIN notes n ON n.path = f.path
        WHERE {where}
        ORDER BY rank
        LIMIT ?
        """,
        (*values, limit),
    ).fetchall()]


def _fts_rows(conn: sqlite3.Connection, match: str, limit: int) -> list[dict[str, Any]]:
    return _note_rows(conn, "notes_fts MATCH ?", (match,), limit, "bm25(notes_fts)")


def _context_rows(conn: sqlite3.Connection, query: str, limit: int) -> list[dict[str, Any]]:
    """The best notes for a task, without the pages a vault uses to find its way around."""
    return without_scaffold(_fts_rows(conn, _context_query(query), limit + _SCAFFOLD_POOL))[:limit]


# Pages a vault uses to find its way around. They describe the vault, not the person,
# so they are not offered as an answer to a task or a plain question. A search that
# names one on purpose still finds it.
_SCAFFOLD_TYPES = {"moc", "index", "template"}
# A profile draft the person has not decided is a claim about them, not a memory of
# them. Offering it as context would let a draft act as a rule before it is approved.
_UNDECIDED_DRAFTS = "People/Self-Proposals/"
_POSSIBLY_RELATED_NOTE = (
    "No note contains every word of this query, so `ranked` is empty. The notes in "
    "`possibly_related` contain some of its words or close ones. Read one before you rely "
    "on it, and say so when none of them answers the question."
)


def is_undecided_draft(path: str) -> bool:
    """True for a file in the profile-draft folder, in any spelling of its name.

    A draft is not a note. No route that returns notes returns one: `MemoryAPI._refresh_rows`
    drops it, and `tests/test_draft_is_not_memory.py` asks every read tool. A draft is
    reached on purpose, by `memory_list_self_proposals` or by its own path.
    """
    return path.replace("\\", "/").casefold().startswith(_UNDECIDED_DRAFTS.casefold())


def _is_scaffold(path: str, note_type: str) -> bool:
    # Compared without case: on Windows `templates/` is the same folder as `Templates/`.
    folded = path.replace("\\", "/").casefold()
    kind = (note_type or "").strip().lower()
    if kind == "template" or folded.startswith("templates/") or is_undecided_draft(path):
        return True
    # A map or an index is a starter page only under a name `init` and the toolkit
    # write: one that starts with `_` (`_Index.md`, `_MOC_Master.md`), or the vault's
    # own `README.md`. A map the person wrote under a name of their own is memory.
    # `tests/test_draft_is_not_memory.py` holds a new vault to this rule.
    return kind in _SCAFFOLD_TYPES and (folded.rsplit("/", 1)[-1].startswith("_") or folded == "readme.md")


def without_scaffold(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Drop navigation pages and undecided drafts from rows offered as context.

    Every way a row can reach task context goes through this: full-text hits, the
    metadata buckets, the substring fallback, and the rows re-read from the files.
    """
    return [row for row in rows
            if not _is_scaffold(str(row.get("path") or ""), str(row.get("type") or ""))]


def blended_search(db_path: Path, query: str, limit: int = 20, *, context: bool = False,
                   api: Any = None) -> dict[str, Any]:
    from knowledgeos.remembering import RememberingPolicy, PolicyError, refusal
    from knowledgeos.database import checked_database_path

    db_path = checked_database_path(db_path)
    try:
        RememberingPolicy(db_path.parent).require_text(query)
    except PolicyError as error:
        return refusal(error)
    query = composed(query or "").strip()
    if not query:
        return {"error": "query required"}
    if not db_path.exists():
        return {"error": f"index missing: {db_path}"}

    limit = max(1, min(int(limit or 20), 200))
    # Short busy timeout on purpose. A search that hangs for thirty seconds behind
    # another process's write is worse than one that says "busy": the caller is an agent
    # answering a question mid-conversation, and a 30s stall reads as a broken product.
    # The caller can retry, and a stale row is filtered out against the filesystem.
    conn = connect_database(db_path, timeout=2.0)
    conn.row_factory = sqlite3.Row
    like = _like(query)
    results: dict[str, Any] = {"query": query, "mode": "metadata+fts5"}

    meta_sections = {
        "title": (
            "SELECT title, path, type, status, entity_id, 3 AS score FROM notes "
            "WHERE title LIKE ? ESCAPE '\\' ORDER BY updated DESC LIMIT ?"
        ),
        "tags": (
            "SELECT title, path, tags, type, entity_id, 2 AS score FROM notes "
            "WHERE tags LIKE ? ESCAPE '\\' ORDER BY title LIMIT ?"
        ),
        "project": (
            "SELECT title, path, project, type, entity_id, 2 AS score FROM notes "
            "WHERE project LIKE ? ESCAPE '\\' ORDER BY title LIMIT ?"
        ),
        "description": (
            "SELECT title, path, type, description, entity_id, 2 AS score FROM notes "
            "WHERE description LIKE ? ESCAPE '\\' ORDER BY updated DESC LIMIT ?"
        ),
    }
    for name, sql in meta_sections.items():
        try:
            results[name] = [dict(r) for r in conn.execute(sql, (like, limit)).fetchall()]
        except sqlite3.OperationalError:
            results[name] = []

    if context:
        results["mode"] = "task-context"
    fts_hits: list[dict[str, Any]] = []
    fts_available = True
    try:
        conn.execute("SELECT rowid FROM notes_fts WHERE notes_fts MATCH ? LIMIT 1", ("schema_probe",)).fetchone()
    except sqlite3.OperationalError as exc:
        fts_available = False
        results["fts_error"] = str(exc)

    if fts_available:
        try:
            fts_hits = [dict(row, score=4) for row in (
                _context_rows(conn, query, limit) if context else _fts_rows(conn, _fts_query(query), limit))]
            if not fts_hits and _has_symbol(query):
                # A full scan, so only a miss pays for it.
                written = _like(spaced(query))
                fts_hits = [dict(row, score=3) for row in _note_rows(
                    conn, "f.body LIKE ? ESCAPE '\\' OR f.title LIKE ? ESCAPE '\\'", (written, written), limit)]
        except sqlite3.OperationalError as e:
            results["fts_error"] = str(e)

    if context:
        # A draft or a map page whose title matches the task is still not memory.
        fts_hits = without_scaffold(fts_hits)
        for row in fts_hits:
            # `bootstrap_context` quotes a longer passage of the notes it offers.
            row.pop("snippet")
        for name in meta_sections:
            results[name] = without_scaffold(results[name])
    results["fts"] = fts_hits
    results["fts_available"] = fts_available

    # Ranked blend: path -> best score
    blended: dict[str, dict[str, Any]] = {}
    for bucket in ("fts", "title", "tags", "project", "description"):
        for row in results.get(bucket) or []:
            path = row.get("path")
            if not path:
                continue
            score = int(row.get("score") or 1)
            prev = blended.get(path)
            if not prev or score > prev.get("score", 0):
                blended[path] = {
                    "title": row.get("title"),
                    "path": path,
                    "type": row.get("type", ""),
                    "status": row.get("status", ""),
                    "entity_id": row.get("entity_id", ""),
                    **({} if context else {"snippet": ""}),
                    "score": score,
                    "source": bucket,
                    "rank": row.get("rank", 0.0),
                }
    ranked = sorted(blended.values(), key=lambda x: (-x["score"], x["rank"], x.get("title") or "", x["path"]))
    results["ranked"] = ranked[:limit]
    # A direct search answers only with notes that hold every word: a wrong note offered
    # as the answer is worse than none. A plain question rarely repeats a note's words,
    # though, so when the answer is empty the notes task context would find are offered
    # in their own labelled list, never mixed into the answer.
    possibly_related: list[dict[str, Any]] = []
    if fts_available and not context and not ranked:
        try:
            possibly_related = _context_rows(conn, query, limit)
        except sqlite3.OperationalError:
            pass
    conn.close()
    try:
        from knowledgeos.memory import MemoryAPI

        api = api or MemoryAPI(db_path.parent)
        for key, rows in list(results.items()):
            if isinstance(rows, list) and rows and isinstance(rows[0], dict):
                results[key] = api._refresh_rows(rows, query, context=context)
                if context:
                    # Again after the refresh: the file, not the index, says what a note is.
                    results[key] = without_scaffold(results[key])
        if possibly_related:
            # Found the way task context finds notes, so re-tested against the files the
            # same way.
            possibly_related = without_scaffold(api._refresh_rows(possibly_related, query, context=True))
        if possibly_related:
            results["possibly_related"] = possibly_related
            results["possibly_related_note"] = _POSSIBLY_RELATED_NOTE
        return RememberingPolicy(db_path.parent).release(results)
    except PolicyError as error:
        return refusal(error)
