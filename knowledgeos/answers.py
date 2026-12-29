"""What an assistant is given of a note that answers a question.

Four things that a folder of files does not say by itself: when it was said, whether it is the
person's own word, what it replaced, and nothing twice. Each comes from the note on disk or from
the signed list of corrections, never from the index.
"""
from __future__ import annotations

import re
from pathlib import Path
from typing import Any, Callable

TEXT_CHARS, SIDE_CHARS, EARLIER_CHARS = 400, 160, 160
MOST_EARLIER = 2
# A note this near to the best one may as well be the answer.
_GOOD = 0.8

# What `capture` writes around the words of the person.
_LINKS_FOOTER = re.compile(r"\n## Links(?:\n- \[[^\n]*)*\s*\Z")
_HEAD = re.compile(r"\A\s*# ([^\n]*)\n+")


def said(body: str) -> str:
    """The words of a note, without the footer and without a title that only repeats them."""
    body = _LINKS_FOOTER.sub("\n", body)
    head = _HEAD.match(body)
    if head and _flat(body[head.end():]).startswith(_flat(head[1])):
        body = body[head.end():]
    return body


def _flat(text: str) -> str:
    return " ".join(re.findall(r"\w+", text.casefold()))


def said_on(frontmatter: dict[str, Any]) -> str:
    return next((str(frontmatter[key])[:10] for key in ("created", "date", "updated") if frontmatter.get(key)), "")


def came_from(frontmatter: dict[str, Any]) -> str:
    """Where a text comes from that is not the person's own: a page, a mail, a document."""
    source = frontmatter.get("source") or ""
    return " ".join(str("; ".join(map(str, source)) if isinstance(source, list) else source).split())[:120]


def current_of(superseded: dict[str, dict[str, Any]], path: str) -> str:
    """The note that holds today's value of a corrected one."""
    seen = set()
    while path in superseded and path not in seen:
        seen.add(path)
        path = superseded[path]["replacement"]
    return path


def earlier(policy: Any, path: str, most: int, quote: Callable[[str, int], str], met: str) -> list[dict[str, str]]:
    """What the note replaced, each with the day on which it stopped being true.

    The old note that the question `met` stands first: it can also hold what the newer one does
    not say. Then the latest ones.
    """
    from knowledgeos.parser import split_frontmatter

    before: dict[str, list[str]] = {}
    for old, record in policy.state["superseded"].items():
        before.setdefault(record["replacement"], []).append(old)
    order, waiting = [], [path]
    while waiting:
        newer = waiting.pop(0)
        for old in sorted(before.get(newer, []), reverse=True):
            if old != path and old not in order:
                order.append(old)
                waiting.append(old)
    found = []
    for old in sorted(order, key=lambda old: old != met):
        if len(found) == most:
            break
        text = policy.read(policy.vault / old)
        newer = policy.read(policy.vault / policy.state["superseded"][old]["replacement"])
        if text is not None:
            found.append({"until": said_on(split_frontmatter(newer)[0]) if newer else "",
                          "text": quote(said(split_frontmatter(text)[1]), EARLIER_CHARS)})
    return found


def room(score: float | None, best: float, by_an_old_value: bool) -> tuple[int, int]:
    """How much of a note is quoted, and how much of what it replaced.

    Of a weaker answer only the nearest words, and its old value only when the question met that.
    """
    return (SIDE_CHARS, int(by_an_old_value)) if score is not None and score < _GOOD * best else (TEXT_CHARS, MOST_EARLIER)


def brief(found: dict[str, Any]) -> dict[str, Any]:
    """The answer to a search in few words: what the assistant can read off the text is left out."""
    short = {key: value for key, value in found.items() if key not in ("query", "mode")}
    for name in ("ranked", "possibly_related"):
        if name in found:
            short[name] = [_brief_row(row) for row in found[name]]
    return short


def _brief_row(row: dict[str, Any]) -> dict[str, Any]:
    kept = {key: row[key] for key in ("path", "on", "from", "text", "earlier") if row.get(key)}
    if kept.get("on") and kept["on"] in kept["path"]:
        del kept["on"]
    title = str(row.get("title") or "")
    if title and _flat(title) not in _flat(kept.get("text", "")) and _flat(title) not in _flat(Path(kept["path"]).stem):
        kept["title"] = title
    return kept
