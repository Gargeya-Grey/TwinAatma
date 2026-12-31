"""The profile as the person approved it, kept outside the vault.

``People/Self.md`` is a file in the vault, so whatever writes notes can write it too. The
signed copy here is how the toolkit notices: a profile that differs from it was changed
outside an approval. The change is reported and asked about, never blocked and never
undone by itself, because the person may edit the file by hand.

While an approval runs, the record holds two texts, the one before and the one after. So a
stop between two writes is not mistaken for a change by somebody else.
"""
from __future__ import annotations

import contextlib
import hashlib
import hmac
import json
import re
from collections import Counter
from pathlib import Path
from typing import NamedTuple

from knowledgeos import gate
from knowledgeos.credentials import hide
from knowledgeos.textio import atomic_create_bytes, atomic_write_bytes, read_keeping_bytes

NOTICE = "Your profile (People/Self.md) was changed outside approval."
ASK = f"{NOTICE} Run `twinaatma self review` in a terminal to see what changed and decide."
NAMED_LINES = 12
NAMED_BYTES = 200

# A note tool writes these by itself. They say nothing about the person.
_DATE_LINE_RE = re.compile(r"(?:updated|modified|timestamp)\s*:[\s\d\-:.TZ+/\"']*")


class Change(NamedTuple):
    approved: str | None
    """The approved text, or None when the record cannot be verified."""
    current: str

    @property
    def key(self) -> str:
        """The same change has the same key, so the person is asked about it once."""
        lines = "\n".join(line for _place, line in _lines(self.current))
        return "profile:" + hashlib.sha256(lines.encode("utf-8", "surrogateescape")).hexdigest()[:16]

    def for_assistant(self, readable: str) -> dict:
        """What a tool may say. ``readable`` is the profile without the lines that are withheld.

        A line that is gone from the profile is counted only: the person can have
        forgotten its text since.
        """
        approved = Counter(_lines(hide(self.approved or "")))
        added = [line for _place, line in (Counter(_lines(readable)) - approved).elements()]
        told = {"notice": ASK, "not_approved": [_cut(line) for line in added[:NAMED_LINES]],
                "removed_lines": sum((approved - Counter(_lines(hide(self.current)))).values())}
        if len(added) > NAMED_LINES:
            told["more_not_approved"] = len(added) - NAMED_LINES
        return told


def _cut(line: str) -> str:
    line = re.sub(r"[\x00-\x1f\x7f-\x9f]", " ", line)  # one such sign takes six bytes in an answer
    return line.encode("utf-8", "replace")[:NAMED_BYTES].decode("utf-8", "ignore")


def _lines(text: str) -> list[tuple[str, str]]:
    """The lines a person reads, each with the heading it stands under."""
    found, place = [], ""
    lines = text.lstrip("﻿").splitlines()
    head = 0
    if lines and lines[0].strip() == "---":
        head = next((i for i, line in enumerate(lines[1:], 1) if line.strip() == "---"), 0)
    for number, line in enumerate(lines):
        line = line.rstrip()
        if not line or (number < head and _DATE_LINE_RE.fullmatch(line)):
            continue
        if number > head and line.startswith("## "):
            place = line
        found.append((place, line))
    return found


def record_path(vault: Path) -> Path:
    return gate.ledger_path(vault).with_name("profile.json")


def approved_texts(vault: Path) -> list[str] | None:
    """The text that was approved and, during an approval, the one that follows it.

    Empty when there is no record yet, None when the record cannot be verified.
    """
    raw = gate.read_plain(record_path(vault))
    if raw is None:
        return []
    with contextlib.suppress(ValueError, TypeError, AttributeError):
        row = json.loads(raw.decode("utf-8"))
        key = gate._signing_key()
        if key is not None and hmac.compare_digest(str(row.get("mac") or ""), gate._mac(key, row)) \
                and row.get("vault_key") == gate.vault_key(vault):
            return [text for text in (row["text"], row["next"]) if isinstance(text, str)] or None
    return None


def record(vault: Path, text: str, following: str | None = None, *, only_if_missing: bool = False) -> None:
    """Sign ``text`` as the approved profile. ``following`` is what an approval writes next."""
    key = gate._signing_key()
    if key is None:
        raise OSError("no signing key could be created, so the approved profile cannot be recorded")
    row = {"version": 1, "vault_key": gate.vault_key(vault), "text": text, "next": following}
    row["mac"] = gate._mac(key, row)
    payload = (json.dumps(row, sort_keys=True) + "\n").encode("utf-8")
    path = record_path(vault)
    path.parent.mkdir(parents=True, exist_ok=True)
    if not only_if_missing:
        atomic_write_bytes(path, payload)
        return
    try:
        atomic_create_bytes(path, payload)
    except FileExistsError:
        pass
    except OSError:  # a disk without hard links
        if not path.exists():
            atomic_write_bytes(path, payload)


def approved_text(vault: Path, current: str) -> str | None:
    """The approved text that ``current`` differs from least, or None when there is none."""
    texts = approved_texts(vault)
    if not texts:
        return None
    here = Counter(_lines(current))

    def distance(text: str) -> tuple[bool, int]:
        there = Counter(_lines(text))
        return _lines(text) != _lines(current), sum(((here - there) + (there - here)).values())

    return min(texts, key=distance)


def change(vault: Path, self_path: Path) -> Change | None:
    """What happened to the profile outside an approval, or None.

    A vault without a record starts one with the profile of this moment: a vault made by an
    older version has had no chance to be watched.
    """
    try:
        current = read_keeping_bytes(self_path)
        texts = approved_texts(vault)
    except OSError:
        return None
    if texts == []:
        with contextlib.suppress(OSError):
            record(vault, current, only_if_missing=True)
        return None
    approved = approved_text(vault, current)
    if approved is not None and _lines(approved) == _lines(current):
        return None
    return Change(approved, current)


def decide(vault: Path, self_path: Path, shown: Change, *, keep: bool) -> str | None:
    """Carry out what the person answered on the screen. The problem in words, or None.

    ``keep`` makes the text on the screen the approved one. Otherwise the approved text goes
    back into the file.
    """
    refusal = gate._require_human_terminal()
    if refusal:
        return refusal
    problem = gate._self_file_problem(self_path)
    if problem:
        return problem["error"]
    try:
        with gate._lock(vault):
            if read_keeping_bytes(self_path) != shown.current:
                return "People/Self.md changed while this screen was open. Nothing was decided; look again."
            if keep:
                record(vault, shown.current)
            elif shown.approved is None:
                return "The approved text cannot be read, so it cannot be put back."
            else:
                gate.write_profile(self_path, shown.approved)
                record(vault, shown.approved)
    except (OSError, TimeoutError) as exc:
        return str(exc)
    return None
