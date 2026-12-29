"""Blended metadata + FTS5 search for KnowledgeOS."""
from __future__ import annotations

import contextlib
import hashlib
import math
import sqlite3
import unicodedata
from collections import Counter
from pathlib import Path
from typing import Any, Iterable

from knowledgeos.answers import current_of
from knowledgeos.database import connect_database
from knowledgeos.indexer import MOST_QUESTIONS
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
MOST_OTHER_WORDS = 6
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


def _concepts(words: list[str]) -> dict[str, list[str]]:
    """Other words for each word, or pair of words, that names a known concept.

    A note often says the same thing in other words ("dinner" and "food") or in
    another language ("coffee" and "Kaffee"), and FTS only matches the words given.
    """
    from knowledgeos.concepts import CLUSTERS

    index = _concept_index()
    known: dict[str, list[str]] = {}
    for word in words + [f"{first} {second}" for first, second in zip(words, words[1:])]:
        if word not in _CONTEXT_SCAFFOLDING:
            numbers = next((index[key] for key in _lookup_keys(word) if key in index), ())
            if numbers:
                known[word] = [entry for number in numbers for entry in CLUSTERS[number]]
    return known


def _things(raw: str, concepts: bool = True) -> list[tuple[str, str, str]]:
    """Each telling thing that a text names, as FTS5 queries: its word, the start of a long one,
    and the concept it belongs to.

    Porter stems "explain" and "explanation" differently, so a long word also matches by its
    first five letters.
    """
    known = _concepts([token.lower() for token in _tokens(raw)]) if concepts else {}
    other = {word: " OR ".join(map(_phrase, entries)) for word, entries in known.items()}
    terms = _context_terms(raw)
    return [(f'"{term}"', f'"{term[:5]}"*' if len(term) >= 6 and term.isalpha() else "", other.pop(term, ""))
            for term in terms] + [(_phrase(piece), "", "") for piece in pieces(raw)[:48]] + [("", "", entries) for entries in other.values()]


def _context_query(raw: str, other_words: Iterable[str] = ()) -> str:
    """All words by which a note can be found for a task."""
    things = [*_things(raw), *(thing for text in other_words for thing in _things(text, concepts=False))]
    return " OR ".join(dict.fromkeys(way for thing in things for way in thing if way)) or '""'


def _like(raw: str) -> str:
    """Escape LIKE wildcards so a literal '%' searches for '%'."""
    escaped = raw.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
    return f"%{escaped}%"


def _has_symbol(query: str) -> bool:
    """True when the query holds an emoji or another symbol, which FTS5 drops."""
    return any(unicodedata.category(ch) == "So" for ch in query)


# How much a word counts, by the place where it stands: path, title, text, tags, description and
# the questions that the note answers.
_BM25 = "bm25(notes_fts, 0.0, 1.0, 1.0, 0.5, 0.3, 1.0)"
# How much a word counts of which only the start is found, and one from the built-in list of
# concepts, which knows nothing about the question.
_ONLY_THE_START, _CONCEPT = 0.6, 0.7
# A note this much weaker than the best one says little more than "a word of yours is in me".
_WEAK = 0.6


def _rows(conn: sqlite3.Connection, where: str, values: tuple[Any, ...], rank: str = "0.0") -> list[dict[str, Any]]:
    """Rows of the text index with what the metadata table says about each note."""
    return [dict(row) for row in conn.execute(
        f"""
        SELECT f.path, n.title, IFNULL(n.type, '') AS type, IFNULL(n.status, '') AS status,
               IFNULL(n.entity_id, '') AS entity_id, {rank} AS rank
        FROM notes_fts f LEFT JOIN notes n ON n.path = f.path
        WHERE {where}
        ORDER BY rank, f.path DESC
        """,
        values,
    ).fetchall()]


def _worth(conn: sqlite3.Connection, match: str, notes: int, chosen: bool) -> dict[str, float]:
    """What it says about each note that this word stands in it: more for a rarer word.

    A word that was `chosen` for the search counts once. BM25 also rewards a word that is repeated
    and a short text, and then a note that says one of the words three times stands before a note
    that holds all of them. Half of the words of a sentence that nobody made for a search tell
    nothing, and there a repeated one is a better sign than one more of them.
    """
    rows = conn.execute(f"SELECT path, {_BM25} FROM notes_fts WHERE notes_fts MATCH ?", (match,)).fetchall()
    rare = math.log(1 + (notes - len(rows) + 0.5) / (len(rows) + 0.5))
    return {path: min(-rank, rare) if chosen else -rank for path, rank in rows}


def _leading_to(limit: int, rows: Iterable[dict[str, Any]], replaced: dict[str, Any]) -> list[dict[str, Any]]:
    """The first rows, as many as lead to `limit` notes.

    A value that changed twenty times is one note. It leads there by itself and by the best of
    its old values, and the others would only take the places of other notes.
    """
    kept: list[dict[str, Any]] = []
    ways: dict[str, set[bool]] = {}
    for row in rows:
        note = current_of(replaced, row["path"])
        if note not in ways and len(ways) == limit:
            break
        if (note == row["path"]) not in ways.setdefault(note, set()):
            ways[note].add(note == row["path"])
            kept.append(row)
    return kept


def _found_by_words(conn: sqlite3.Connection, query: str, other_words: list[str], limit: int, replaced: dict[str, Any],
                    chosen: bool = True) -> list[dict[str, Any]]:
    """The notes that hold most of what was asked, the best one first, and of equal ones the newest.

    The words of the person and those that the assistant adds count the same: both name the thing.
    """
    notes = conn.execute("SELECT count(*) FROM notes_fts").fetchone()[0]
    scores: dict[str, float] = {}
    asked = Counter(_things(query) + [thing for text in other_words for thing in _things(text, concepts=False)])
    for ways, times in asked.items():
        found: dict[str, float] = {}
        for way, counts in zip(ways, (1.0, _ONLY_THE_START, _CONCEPT)):
            for path, worth in (_worth(conn, way, notes, chosen) if way else {}).items():
                found[path] = max(found.get(path, 0.0), counts * worth)
        for path, worth in found.items():
            scores[path] = scores.get(path, 0.0) + times * worth
    best = _leading_to(limit, ({"path": path, "score": score} for score, path in
                               sorted(((score, path) for path, score in scores.items()), reverse=True)), replaced)
    return [dict(row, score=found["score"]) for found in best for row in _rows(conn, "f.path = ?", (found["path"],))]


# Pages a vault uses to find its way around. They describe the vault, not the person,
# so they are not offered as an answer to a task or a plain question. A search that
# names one on purpose still finds it.
_SCAFFOLD_TYPES = {"moc", "index", "template"}
# A profile draft the person has not decided is a claim about them, not a memory of
# them. Offering it as context would let a draft act as a rule before it is approved.
_UNDECIDED_DRAFTS = "People/Self-Proposals/"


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
                   other_words: Iterable[str] = (), api: Any = None) -> dict[str, Any]:
    """The notes that answer a question.

    `ranked` holds notes with every word of the query, or of one of the `other_words`, and notes
    with the query in a title, a tag, a project or a description. `possibly_related` holds notes
    with some of the words. For a task (`context`) nobody chose the words with care, so all
    notes stand in `ranked`.
    """
    from knowledgeos.remembering import RememberingPolicy, PolicyError, refusal
    from knowledgeos.database import checked_database_path

    db_path = checked_database_path(db_path)
    query = composed(query or "").strip()
    other_words = [composed(words).strip() for words in other_words if words.strip()][:MOST_OTHER_WORDS]
    if not query:
        return {"error": "query required"}
    if not db_path.exists():
        return {"error": f"index missing: {db_path}"}

    limit = max(1, min(int(limit or 20), 200))
    results: dict[str, Any] = {"query": query, "mode": "task-context" if context else "metadata+fts5"}
    # Short busy timeout on purpose. A search that hangs for thirty seconds behind
    # another process's write is worse than one that says "busy": the caller is an agent
    # answering a question mid-conversation, and a 30s stall reads as a broken product.
    # The caller can retry, and a stale row is filtered out against the filesystem.
    try:
        policy = RememberingPolicy(db_path.parent)
    except PolicyError as error:
        return refusal(error)
    conn = connect_database(db_path, timeout=2.0)
    conn.row_factory = sqlite3.Row
    try:
        whole, by_words = _candidates(conn, query, other_words, limit, policy.state["superseded"], context)
    except sqlite3.OperationalError as error:
        whole, by_words = [], []
        results["fts_error"] = str(error)
    finally:
        conn.close()
    try:
        from knowledgeos.memory import MemoryAPI

        api = api or MemoryAPI(db_path.parent)
        whole = api._refresh_rows(whole, query, other_words=other_words)
        # Again after the refresh: the file, not the index, says what a note is, and a note that was
        # replaced stands there as the one that replaced it.
        by_words = without_scaffold(api._refresh_rows(without_scaffold(by_words), query, other_words=other_words, context=True))
        whole, by_words = _once(whole, by_words)
        if context:
            whole, by_words = _in_order(without_scaffold(whole) + by_words), []
        best = max((row["score"] for row in whole + by_words), default=0)
        # Without other words the query is all there is to go by, and each note that holds it counts.
        whole, by_words = ([row for row in _in_order(rows) if keep_all or row["score"] >= _WEAK * best]
                           for rows, keep_all in ((whole, not other_words), (by_words, context)))
        results["ranked"] = api._quote(whole[:limit], query, context=context, other_words=other_words)
        by_words = by_words[:max(0, limit - len(results["ranked"]))]
        if by_words:
            results["possibly_related"] = api._quote(by_words, query, context=True, other_words=other_words)
        return RememberingPolicy(db_path.parent).release(results)
    except PolicyError as error:
        return refusal(error)


def _once(whole: list[dict[str, Any]], by_words: list[dict[str, Any]]) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Each note in one of the two lists, with the best score and the old value that led to it."""
    first = {row["path"]: row for row in whole}
    for row in by_words:
        if row["path"] in first:
            kept = first[row["path"]]
            if "met" in row and (row["score"] > kept["score"] or "met" not in kept):
                kept["met"] = row["met"]
            kept["score"] = max(kept["score"], row["score"])
    return whole, [row for row in by_words if row["path"] not in first]


def _in_order(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return sorted(rows, key=lambda row: (row["score"], row["path"]), reverse=True)


def _candidates(conn: sqlite3.Connection, query: str, other_words: list[str], limit: int,
                replaced: dict[str, Any], context: bool) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """``(notes that hold all of it, notes that hold some of it)``, each with its score."""
    limit += _SCAFFOLD_POOL
    by_words = _found_by_words(conn, query, other_words, limit, replaced, chosen=not context)
    scores = {row["path"]: row["score"] for row in by_words}
    if context:
        return [], by_words
    whole: dict[str, dict[str, Any]] = {}
    every_word = [match for match in map(_fts_query, [query, *other_words]) if match != '""']
    rows = _rows(conn, "notes_fts MATCH ?", (" OR ".join(f"({match})" for match in every_word),), _BM25) if every_word else []
    written = _like(query)
    rows += _rows(conn, " OR ".join(f"n.{field} LIKE ? ESCAPE '\\'" for field in ("title", "tags", "project", "description")),
                  (written,) * 4)
    if not rows and _has_symbol(query):
        # A full scan, so only a miss pays for it.
        written = _like(spaced(query))
        rows = _rows(conn, "f.body LIKE ? ESCAPE '\\' OR f.title LIKE ? ESCAPE '\\'", (written, written))
    for row in _leading_to(limit, rows, replaced):
        # A title or a tag that holds the query as it was written is never too weak.
        whole.setdefault(row["path"], dict(row, score=scores.get(row["path"], _WEAK * max(scores.values(), default=1.0))))
    return list(whole.values()), by_words


# A note is about the same thing when it comes near enough: to the best other note, and to the
# score of the new note for its own words.
_NEAR_THE_BEST, _NEAR_ITSELF = 0.5, 0.1
_MOST_SAME = 3


def same_topic(api: Any, saved: str, words: str, questions: list[str]) -> list[dict[str, Any]]:
    """The notes nearest to one that was just saved.

    Two notes that answer the same question are about the same thing, also when they share no
    word: "the alarm is at 6:45" and "I get up at seven now".
    """
    from knowledgeos.remembering import RememberingPolicy

    words = composed(words)[:1500]
    questions = [composed(question) for question in questions if question.strip()][:MOST_QUESTIONS]
    policy = RememberingPolicy(api.vault)
    with contextlib.closing(connect_database(api.db_path, timeout=2.0)) as conn:
        conn.row_factory = sqlite3.Row
        rows = _found_by_words(conn, words, questions, _MOST_SAME + _SCAFFOLD_POOL, policy.state["superseded"])
    itself = next((row["score"] for row in rows if row["path"] == saved), 0.0)
    others = [row for row in without_scaffold(rows) if row["path"] not in (saved, "People/Self.md")]
    near = [row for row in others if row["score"] >= max(_NEAR_ITSELF * itself, _NEAR_THE_BEST * others[0]["score"])]
    found = []
    # A note that was replaced already leads to the one that holds today's value.
    # A save that is sent twice can come after its note was corrected, and is not its own neighbour.
    others = [row for row in api._refresh_rows(near, words, other_words=questions, context=True) if row["path"] != saved]
    for row in api._quote(others[:_MOST_SAME], words, other_words=questions, context=True):
        text = policy.read(api.vault / row["path"], historical=False)
        if text is not None:
            found.append({"path": row["path"], "sha256": hashlib.sha256(text.encode("utf-8")).hexdigest(),
                          **{key: row[key] for key in ("on", "from", "text") if row.get(key)}})
    return found
