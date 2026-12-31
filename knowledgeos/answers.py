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
_LINKS_FOOTER = re.compile(r"\n## Links(?:[ \t]+#[^\r\n]*)?\r?\n- \[Inbox Index\]\([^()\n]*_Index\.md\)\r?\n- \[Self\]\([^()\n]*People/Self\.md\)\s*\Z")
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


def origin(frontmatter: dict[str, Any]) -> str:
    """Where a text comes from that is not the person's own: a page, a mail, a document."""
    source = frontmatter.get("source") or ""
    if not source and isinstance(frontmatter.get("tags"), list) and "imported" in frontmatter["tags"]:
        # Before 0.6.2 an import wrote this only into the text, where a quotation can leave it out.
        source = next((str(tag)[5:] for tag in frontmatter["tags"] if str(tag).startswith("from-")), "an import")
    return " ".join(str("; ".join(map(str, source)) if isinstance(source, list) else source).split())[:120]


def came_from(frontmatter: dict[str, Any]) -> str:
    """What an answer says about it: the origin, or that an assistant wrote the text."""
    source = origin(frontmatter)
    if not source and isinstance(frontmatter.get("tags"), list) and {"session", "episodic"} <= set(map(str, frontmatter["tags"])):
        # The assistant wrote it, and a correction of a fact does not reach it. So it is never today's value.
        source = f"a chat summary of {said_on(frontmatter)}, older than any later change".replace(" of ,", ",")
    return source


def mark(row: dict[str, Any], frontmatter: dict[str, Any]) -> dict[str, Any]:
    """The row of a note, on any route, says so when the words are not the person's."""
    row.pop("from", None)
    source = came_from(frontmatter)
    if source:
        row["from"] = source
    return row


def current_of(superseded: dict[str, dict[str, Any]], path: str) -> str:
    """The note that holds today's value of a corrected one."""
    seen = set()
    while path in superseded and path not in seen:
        seen.add(path)
        path = superseded[path]["replacement"]
    return path


def earlier(policy: Any, path: str, most: int, quote: Callable[[str, int], str], met: str | None) -> list[dict[str, str]]:
    """What the note replaced, each with the day on which it stopped being true.

    The old note that the question `met` stands first: it can also hold what the newer one does
    not say. Then the latest ones.
    """
    from knowledgeos.parser import split_frontmatter

    before: dict[str, list[str]] = {}
    replaced = policy.superseded
    for old, record in replaced.items():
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
        newer = policy.read(policy.vault / replaced[old]["replacement"])
        if text is not None:
            frontmatter, body = split_frontmatter(text)
            row = mark({"until": said_on(split_frontmatter(newer)[0]) if newer else "",
                        "text": quote(said(body), EARLIER_CHARS)}, frontmatter)
            if row not in found:  # a copy of the old note says nothing more
                found.append(row)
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


def brief_start(started: dict[str, Any]) -> dict[str, Any]:
    """The start of a chat without what is empty, in order, or said twice.

    Each chat pays for these words before its first question, so an assistant gets this, and the
    command line shows the whole. An error, a warning and a list that was cut stay as they are.
    """
    from knowledgeos.autopilot import _IDENTITY_SECTIONS, confirmed_sections

    short = {key: value for key, value in started.items() if key == "soft_prompt" or value not in (None, [], {}) and key not in ("ritual", "mode")}
    if not set(short.get("freshness", {})) - {"rebuilt", "reason", "counts"}:
        short.pop("freshness", None)
    if not set(short.get("drift_tick") or {}) - {"proposed", "skipped"}:
        short.pop("drift_tick", None)
    if short.get("actions_taken") == ["rebuilt_index"]:
        del short["actions_taken"]
    if "ops" in short:
        short["ops"] = {key: value for key, value in short["ops"].items() if value or key == "attention_needed"}
    if isinstance(short.get("context"), dict):
        short["context"] = context = {key: value for key, value in short["context"].items() if value not in (None, [])}
        context.pop("task_hint", None)
        profile, relevant = context.get("self"), context.get("relevant")
        if isinstance(profile, dict) and isinstance(profile.get("sections"), dict):
            filled = confirmed_sections(profile)
            # Of a profile that was cut, the place of each part is named, so the parts stay as they are.
            sections = profile["sections"] if "section_excerpt_ranges" in profile else {
                key: filled.get(key, text) for key, text in profile["sections"].items()
                if key in filled or key not in _IDENTITY_SECTIONS and not _NEW_LOG.fullmatch(str(text))}
            title = (profile.get("frontmatter") or {}).get("title")  # the name of the person stands nowhere else
            context["self"] = {**({"title": title} if title else {}),
                               **{key: value for key, value in profile.items() if key != "frontmatter"}, "sections": sections}
        if isinstance(relevant, dict) and "ranked" in relevant:
            context["relevant"] = {**{key: value for key, value in relevant.items() if key != "mode"},
                                   "ranked": [_start_row(row) for row in relevant["ranked"]]}
    return short


# The log of changes as `init` writes it: a head, a line, and the row that says so.
_NEW_LOG = re.compile(r"\s*(?:<!--[^>]*-->\s*)?\| Topic \|[^\n]*\n\|[-| ]*\|\s*(?:\| — \| Vault initialized \|[^\n]*\s*)?")


def _start_row(row: dict[str, Any]) -> dict[str, Any]:
    text, whole = str(row.get("excerpt") or ""), not row.get("excerpt_truncated")
    short = _brief_row({**row, "text": said(text).replace("\r\n", "\n").strip() if whole else text})
    short["excerpt"] = short.pop("text", "")
    if not whole:
        short.update({key: row[key] for key in ("excerpt_truncated", "excerpt_start", "excerpt_end") if key in row})
    if row.get("metadata_truncated"):
        short["metadata_truncated"] = row["metadata_truncated"]
    # What `capture` writes into each note says nothing about this one.
    if (row.get("type"), row.get("status")) != ("research", "draft"):
        short.update({key: row[key] for key in ("type", "status") if row.get(key)})
    return short


def _brief_row(row: dict[str, Any]) -> dict[str, Any]:
    kept = {key: row[key] for key in ("path", "on", "from", "text", "earlier") if row.get(key)}
    if kept.get("on") and kept["on"] in kept["path"]:
        del kept["on"]
    title = str(row.get("title") or "")
    if title and _flat(title) not in _flat(kept.get("text", "")) and _flat(title) not in _flat(Path(kept["path"]).stem):
        kept["title"] = title
    return kept
