"""Local remembering rules shared by storage, readers and derived output.

A note is withheld when its own metadata says so, when it holds a credential, or when the
person had it forgotten. No rule judges what a text is about: words such as "client" or
"test results" stand in ordinary work, and what not to save about other people is told to
the assistant in words. Forgetting takes a note and the copies with the same text. It takes
nothing out of another note: which ones share a sentence is told to the assistant, who asks.
"""
from __future__ import annotations

import collections
import contextlib
import datetime
import functools
import hashlib
import hmac
import itertools
import inspect
import json
import os
import re
import secrets
import time
import unicodedata
from dataclasses import dataclass
from pathlib import Path, PurePosixPath
from typing import NamedTuple, Union

from knowledgeos import marks
from knowledgeos.answers import current_of
from knowledgeos.credentials import HIDDEN, hide, holds_credential, is_not_saved
from knowledgeos.data_ops import plain_vault_path
from knowledgeos.locking import file_lock
from knowledgeos.parser import split_frontmatter
from knowledgeos.textio import atomic_create_bytes, atomic_write_bytes
from knowledgeos.words import BY_LETTER, SENTENCE_END

POLICY = "twinaatma-remembering-policy-v1"
UNAVAILABLE = "Remembering policy state is unavailable; no memory was released or saved."
EXCLUDED = "This content is excluded by the approved remembering policy."
# What the assistant can tell the person when a save is refused.
WHY_REFUSED = {
    "forgotten": EXCLUDED + (" The person asked to forget this text, so it is not saved again. When they "
                             "want it back, save the fact in other words."),
    "credential_pattern": EXCLUDED + (" It holds what looks like a password, a key or a number that opens "
                                      "something. Save it without that part."),
    "hidden": (f"This text holds the sign `{HIDDEN}`, which stands for a word of a note that is not shown. "
               "Save the text without that part. The person has the word in their own file."),
}
LEFT_OUT = "[Excluded by remembering policy]"
# Arguments that say where a text belongs or comes from. Many notes have the same: `mail from the landlord`.
_LABELS = frozenset("tags source privacy request_id session_id path_or_id proposal_path".split())
UNREAD_BLOCK = ("This text opens with a metadata block in a form that is not read, so nothing was "
                "saved or looked up. If the block marks the text private, leave it out of memory. "
                "Otherwise send the words without the block.")
_DIGEST = re.compile(r"[0-9a-f]{64}\Z")


# The privacy rule fails closed, twice.
#
# 1. A note that carries a privacy key is private unless every value says that it is not
#    (`marks.py` holds the words).
# 2. A note is shared only when its whole metadata block is understood. The reader below
#    takes a small grammar apart: plain `key: value` lines, lists, nested blocks and text
#    values. In a block of that grammar every key is known exactly, at every depth. A
#    block in any other form (a `{...}` mapping, a tag, an anchor, a `? key`, an escaped
#    key) is not searched for a privacy key. It keeps the note private.
#
# Five reviews found a spelling of a privacy key that an earlier reader did not see. Each
# earlier reader looked for the key in text that it did not parse. This one refuses the
# text it does not parse. `tests/test_privacy_yaml_oracle.py` changes blocks at random and
# compares the answer with a full YAML parser. A sixth review found the same fault one
# level up, in the opening line of the block. That line is now read by the same rule, and
# the test changes it too.
_WIDE_BREAKS = "\r\n\x85\u2028\u2029"  # where a full parser ends a line
_BLOCK_START = re.compile(r"\A\ufeff?\s*---(?=[ \t" + _WIDE_BREAKS + r"]|\Z)")
# `---#` and `...#` are words: only a space or the end of the line ends such a mark.
_BARE_RULE = re.compile(r"(?:---|\.\.\.)(?:[ \t]+(?:#.*)?)?\Z")
_BLOCK_CLOSING = re.compile(r"(?:---(?:[ \t].*)?|\.\.\.(?:[ \t]+(?:#.*)?)?)\Z")
_KEY_END = re.compile(r":(?=\s|\Z)")
_YAML_COMMENT = re.compile(r"(?:\A|\s)#.*\Z", re.S)
_DASH = re.compile(r"-(?:\s|\Z)")
_ODD_CONTROL = re.compile("[\x00-\x08\x0b\x0c\x0e-\x1f\x7f\x85\u2028\u2029\ufeff]")
# A full parser knows two spaces: the space and the tab. Every other space character
# is an ordinary character to it, so `key:` followed by a no-break space is no key.
# Python calls these characters white space. The reader sees each one as `_`, which
# is an ordinary character here and a word break in a key name.
_ODD_SPACE = re.compile("[\xa0\u1680\u2000-\u200a\u202f\u205f\u3000]")
_KEY_STARTS = frozenset("-?:,[]{}#&*!|>'\"%@`")
_TEXT = object()        # a text value: its words are not read, and it holds no key
_MANY_LINES = object()  # a value written over several lines


class _NotUnderstood(Exception):
    """The metadata block has a form this reader does not take apart."""


class _Mapping(list):
    """The ``(key, value)`` pairs of one mapping, in the order written."""


def _indent(line: str) -> int:
    return len(line) - len(line.lstrip(" "))


def _no_content(line: str) -> bool:
    """Nothing or a comment. A wide space is content: `#` behind one starts no comment."""
    stripped = line.strip(" \t")
    return not stripped or stripped.startswith("#")


def _metadata_lines(text: str):
    """``(lines, plain, below)`` of the first metadata block, or ``None`` when the text has none.

    The block opens with `---` on the first line that holds anything. A full parser
    ends a line at more characters than a line feed, so the opening line is cut at any
    of them. Inside the block such a character is odd, and the block is not understood.
    ``plain`` is false when the opening line holds more than a comment: a full parser
    reads that as the start of the content (`--- {privacy: private}`). ``below`` begins with
    the line that closes the block, and is empty when none does.
    """
    opening = _BLOCK_START.match(text)
    if not opening:
        return None
    rest = text[opening.end():]
    cut = re.search("\r\n|[" + _WIDE_BREAKS + "]", rest)
    first, rest = (rest[:cut.start()], rest[cut.end():]) if cut else (rest, "")
    lines, below = _to_the_closing(re.split(r"\r\n|\r|\n", rest))
    return lines, _no_content(first), below


def _to_the_closing(lines: list[str]) -> tuple[list[str], list[str]]:
    end = next((number for number, line in enumerate(lines) if _BLOCK_CLOSING.match(line)), len(lines))
    return lines[:end], lines[end:]


def _starts_as_prose(first: str) -> bool:
    """True when the first line of a block cannot open a mapping.

    A rule line and words are ordinary writing, not metadata. No key separator stands
    on the line, and the line does not start a form that can hold a key on a later line
    (`{`, `?`, a tag, an anchor, a list). An alias, a text block and a closed bracket of
    plain words hold no key.
    """
    if _KEY_END.search(first):
        return False
    head = first[0]
    if head not in _KEY_STARTS or head in "*|>":
        return True
    if head == "[":
        close = first.find("]")
        return (close > 0 and not any(mark in first[1:close] for mark in ":{}[\"'")
                and not first[close + 1:].lstrip(" ").startswith(":"))
    return False


class _BlockReader:
    """Reads a block mapping line by line. A line outside the grammar raises."""

    def __init__(self, lines: list[str]):
        self.lines = lines
        self.at = 0

    def peek(self):
        """The next line that holds something, or ``None``."""
        while self.at < len(self.lines) and _no_content(self.lines[self.at]):
            self.at += 1
        return self.lines[self.at] if self.at < len(self.lines) else None

    def take_text_below(self, parent: int) -> bool:
        """Pass the lines of a text value of a key at column ``parent``.

        After a value has started as text, a deeper line is more of that text or an
        error to a full parser. It is never a key.
        """
        taken = False
        while self.at < len(self.lines):
            line = self.lines[self.at]
            if line.strip() and _indent(line) <= parent:
                break
            taken = taken or bool(line.strip())
            self.at += 1
        return taken

    def mapping(self, column: int, first: tuple | None = None) -> _Mapping:
        pairs = _Mapping()
        if first is not None:
            pairs.append((first[0], self.value(first[1], column)))
        while True:
            line = self.peek()
            if line is None or _indent(line) < column:
                return pairs
            if _indent(line) > column:
                raise _NotUnderstood("a line stands deeper than its neighbours")
            key, rest = _key_line(line[column:])
            self.at += 1
            pairs.append((key, self.value(rest, column)))

    def sequence(self, column: int) -> list:
        items: list = []
        while True:
            line = self.peek()
            if line is None or _indent(line) != column or not _DASH.match(line[column:]):
                if line is not None and _indent(line) > column:
                    raise _NotUnderstood("a line stands deeper than the list it follows")
                return items
            content = line[column + 1:]
            lead = content[:len(content) - len(content.lstrip(" \t"))]
            if "\t" in lead:
                raise _NotUnderstood("a tab after a list dash")
            inner = column + 1 + len(lead)
            content = content.strip()
            self.at += 1
            if not content or content.startswith("#"):
                following = self.peek()
                if following is not None and _indent(following) > column:
                    raise _NotUnderstood("a list item that starts on the next line")
                items.append(None)
            elif re.match(r"[-?](?:\s|\Z)", content):
                raise _NotUnderstood("a list or a `?` key inside a list item")
            else:
                entry = _entry(content)
                items.append(self.mapping(inner, first=entry) if entry else self.value(content, column))

    def value(self, rest: str, parent: int):
        """The value of a key at column ``parent``; ``rest`` is the text after its colon."""
        rest = rest.strip()
        if not rest or rest.startswith("#"):
            line = self.peek()
            if line is None:
                return None
            depth = _indent(line)
            content = line[depth:]
            if depth >= parent and _DASH.match(content):
                return self.sequence(depth)
            if depth <= parent:
                return None
            if _entry(content):
                return self.mapping(depth)
            if content[0] in _KEY_STARTS:
                raise _NotUnderstood("a value on the next line that is not plain text")
            self.take_text_below(parent)
            return _MANY_LINES
        first = rest[0]
        if first in "&!" or re.match(r"[-?](?:\s|\Z)", rest):
            raise _NotUnderstood("a value with a tag, an anchor or a nested start")
        if first in "[{":
            items = _flow_value(rest)
            line = self.peek()
            if line is not None and _indent(line) > parent:
                raise _NotUnderstood("a `[` or `{` value over several lines")
            return items
        if first in "\"'":
            closed = _quoted(rest)
            more = self.take_text_below(parent)
            return _MANY_LINES if more or closed is None else closed
        if first in "|>":
            self.take_text_below(parent)
            return _TEXT
        more = self.take_text_below(parent)
        return _MANY_LINES if more else _YAML_COMMENT.sub("", rest).strip()


def _entry(content: str):
    """``(key, rest)`` when the content is a `key: rest` entry, ``None`` when it holds no key.

    Content that holds a key separator and is not a plain entry raises. It is never passed
    on as text: a full parser can read a key where this reader sees words.
    """
    first = content[:1]
    if first in "\"'":
        return None if _quoted(content) is not None else _key_line(content)
    if first in "[{|>":
        return None
    return _key_line(content) if _KEY_END.search(_YAML_COMMENT.sub("", content)) else None


def _key_line(content: str) -> tuple[str, str]:
    """``(key, rest)`` of a `key: rest` line. Any other line raises."""
    first = content[:1]
    if first in "\"'":
        end = content.find(first, 1)
        key = content[1:end]
        after = content[end + 1:].lstrip(" ")
        if end < 0 or "\\" in key or after[:1] == first or not _KEY_END.match(after):
            raise _NotUnderstood("a quoted key that is not plain")
        return key, after[1:]
    if not first or first in _KEY_STARTS:
        raise _NotUnderstood("a line that does not start with a plain key")
    found = _KEY_END.search(content)
    if not found:
        raise _NotUnderstood("a line with no key")
    key = content[:found.start()].rstrip()
    if not key or re.search(r"\s#", key) or key == "<<":
        raise _NotUnderstood("a key that is not plain")
    return key, content[found.end():]


def _quoted(rest: str):
    """The text of a quoted value that ends on its line, or ``None`` when it does not."""
    quote = rest[0]
    at = 1
    while at < len(rest):
        char = rest[at]
        if quote == '"' and char == "\\":
            at += 2
            continue
        if char == quote:
            if quote == "'" and rest[at + 1:at + 2] == "'":
                at += 2
                continue
            tail = rest[at + 1:]
            return None if tail.strip() and not re.match(r"\s+#", tail) else rest[1:at]
        at += 1
    return None


def _simple_list(rest: str):
    """The labels of `[a, "b", 'c']` on one line, or ``None`` when it is not that form."""
    at, items, size = 1, [], len(rest)
    while True:
        while at < size and rest[at] == " ":
            at += 1
        if at >= size:
            return None
        char = rest[at]
        if char == "]":
            tail = rest[at + 1:]
            return None if tail.strip() and not re.match(r"\s+#", tail) else items
        if char in "\"'":
            end = at + 1
            while end < size and rest[end] != char:
                end += 2 if (char == '"' and rest[end] == "\\") else 1
            if end >= size or (char == "'" and rest[end + 1:end + 2] == "'"):
                return None
            items.append(rest[at + 1:end])
            at = end + 1
        else:
            end = at
            while end < size and rest[end] not in ",]":
                end += 1
            label = rest[at:end].strip()
            if (not label or label[0] in "&*!|>%@`?#" or _DASH.match(label)
                    or _KEY_END.search(label) or re.search(r"\s#", label)
                    or any(mark in label for mark in "{}[\"'")):
                return None
            items.append(label)
            at = end
        while at < size and rest[at] == " ":
            at += 1
        if at < size and rest[at] == ",":
            at += 1
        elif at >= size or rest[at] != "]":
            return None


def _not_json(_name):
    raise ValueError("not a JSON value")


def _json_node(node):
    """A parsed JSON value in the shapes the block reader gives: pairs, lists, labels."""
    if isinstance(node, _Mapping):
        return _Mapping((key, _json_node(value)) for key, value in node)
    if isinstance(node, list):
        return [_json_node(item) for item in node]
    return node


def _flow_value(rest: str):
    """A value that starts with `[` or `{`.

    A plain one-line list gives its labels. A value that is, whole, one JSON object or
    list is read by the JSON parser of the standard library, which reads an escaped key
    too; the toolkit writes the record of an outcome in that form. A bracket that
    closes on its line with no colon and no quote inside holds no key that has a value,
    so it is text. Any other form raises.
    """
    if rest[0] == "[":
        items = _simple_list(rest)
        if items is not None:
            return items
    try:
        return _json_node(json.loads(rest, object_pairs_hook=_Mapping, parse_int=str, parse_float=str,
                                     parse_constant=_not_json))
    except (ValueError, RecursionError):
        pass
    depth = 0
    for at, char in enumerate(rest):
        if char in "\"'":
            break
        depth += char in "[{"
        depth -= char in "]}"
        if depth == 0:
            if ":" in rest[:at + 1] or rest[at + 1:].lstrip(" ").startswith(":"):
                break
            return _TEXT
    raise _NotUnderstood("a `[` or `{` value that is not a plain list")


def _pair_excludes(raw_key, value) -> bool:
    labels = value if isinstance(value, (list, tuple, set)) and not isinstance(value, _Mapping) else [value]
    return marks.closes(raw_key, list(labels))


def _tree_excludes(node) -> bool:
    """True when a key at any depth says "do not remember"."""
    if isinstance(node, _Mapping):
        return any(_pair_excludes(key, value) or _tree_excludes(value) for key, value in node)
    if isinstance(node, list):
        return any(_tree_excludes(item) for item in node)
    return False


def _holds_an_unread_mark(node, key="") -> bool:
    """True when a key that can close a note has a value whose words were not read: a text block, an escape."""
    if isinstance(node, _Mapping):
        return any(_holds_an_unread_mark(value, name) for name, value in node)
    if isinstance(node, list):
        return any(_holds_an_unread_mark(item, key) for item in node)
    unread = node is _TEXT or node is _MANY_LINES or isinstance(node, str) and re.search(r"[\\&!*]", node)
    return bool(unread) and bool(marks.closing_words(key))


def _plain_scalar(value):
    """A value as one label: no trailing comment, no quotes."""
    if not isinstance(value, str):
        return value
    value = _YAML_COMMENT.sub("", value).strip()
    quoted = len(value) > 1 and value[0] == value[-1] and value[0] in "\"'"
    return value[1:-1].strip() if quoted else value


def _pairs_exclude(pairs) -> bool:
    """The question for a mapping that is already parsed (a tool argument, a result row)."""
    for raw_key, value in pairs:
        if isinstance(value, str):
            value = _plain_scalar(value)
            if value.startswith("[") and value.endswith("]"):
                value = [_plain_scalar(part) for part in value[1:-1].split(",")]
        elif isinstance(value, dict):
            value = _Mapping(value.items())
        elif isinstance(value, (list, tuple, set)):
            value = [_plain_scalar(item) if isinstance(item, str) else item for item in value]
        elif value is not None and not isinstance(value, bool):
            value = str(value)
        if _pair_excludes(raw_key, value):
            return True
    return False


def _is_a_sentence(line: str) -> bool:
    """Whether a line is writing, also when a colon stands in it: no key has six words before its colon."""
    found = _KEY_END.search(line)
    if not found:
        return _starts_as_prose(line)
    value = line[found.end():].strip()
    return line[0] not in _KEY_STARTS and len(line[:found.start()].split()) > 5 and value[:1] not in _KEY_STARTS - set("`@%")


def opens_as_prose(lines) -> bool:
    """True when what stands between two rule lines is writing: words, or a list of words."""
    content = [line.strip(" \t") for line in lines if not _no_content(line)]
    if not content:
        return False
    if _KEY_END.search(content[0]) and all(map(_is_a_sentence, content)):
        return True
    if _DASH.match(content[0]):
        return all(_DASH.match(line) and (words := line[1:].strip(" \t")) and _starts_as_prose(words) for line in content)
    return _starts_as_prose(content[0])


def _flat_reading_excludes(lines: list[str]) -> bool:
    """True when the toolkit's own flat parser reads a privacy key that does not share.

    That parser makes the `frontmatter` mapping the tools return, and it reads each
    `key: value` line alone. A note it would call private is private here too, even
    where the line stands inside a text value. So the two readings never disagree.
    """
    from knowledgeos.parser import parse_frontmatter_block

    return _pairs_exclude(parse_frontmatter_block("\n".join(lines)).items())


_CODE = re.compile(r"\\(?:U([0-9a-fA-F]{8})|u([0-9a-fA-F]{4})|x([0-9a-fA-F]{2}))")
_NODE_SIGN = re.compile(r"(?<![^\s\[{,])[&!*][^\s,\]}]*")  # a tag, an anchor or an alias


_PART_SIGN = re.compile(r"[\n{}\[\],:]")
_NO_VALUE = re.compile(r"[|>][+\-\d]*|[?-]?")  # what announces a value that stands on the next line
_QUOTED_OR_COMMENT = re.compile(r"""((?<![^\s\[{,:])(?:"(?:\\.|[^"\\])*"|'[^']*'))|(?<!\S)#.*""")
_TAG_SIGN = re.compile(r"(?<!\S)#([^\s#]+)")


def _without_comment(line: str, tags: bool = False) -> str:
    """``tags``: `#private` without a space stays, because a person can mean a tag."""
    def kept(found) -> str:
        return found[0] if found[1] or tags and _TAG_SIGN.match(found[0]) else ""

    return _QUOTED_OR_COMMENT.sub(kept, line) if "#" in line else line


def _says_private(lines) -> bool:
    """Whether an entry that closes a note stands anywhere in these lines, in any form that YAML has.

    For lines of which nobody can say whether they are metadata or ordinary words. So the
    value has to be a known word: `Private: call mom` is no mark. The lines are read without
    their comments, and again with them, for `#` is a sign like any other inside a text block.
    """
    given = [line for line in re.split("[" + _WIDE_BREAKS + "]", "\n".join(lines)) if line.strip()]
    if _names_a_closed_value(given):
        return True
    readings = ([kept for line in given if (kept := _without_comment(line, tags)).strip()] for tags in (False, True))
    return any("#" in line for line in given) and any(map(_names_a_closed_value, readings))


def _names_a_closed_value(lines: list[str]) -> bool:
    """The form is not judged. The lines are cut at each sign that can end a key or a value.

    A key about privacy stays in force until its value ends: over the sign of a text block, a
    list, a line that goes on, and a key below it.
    """
    def sign(code):
        number = int(code[1] or code[2] or code[3], 16)
        return chr(number) if number < 0x110000 else ""

    said = _CODE.sub(sign, re.sub(r"\\\n[ \t]*", "", "\n".join(lines)))
    named = dict(re.findall(r"&([^\s,\[\]{}&]{1,100})\s+([^\n,{}\[\]]{1,200})", said))
    said = re.sub(r"\*([^\s,\[\]{}:]{1,100})", lambda alias: named.get(alias[1], alias[0]), said)
    said = re.sub(r"\n[ \t]*:(?=\s)", ":", _NODE_SIGN.sub("", said))  # `? key`, and its value on the next line
    closing: frozenset = frozenset()  # the words that close a note under the key in force
    value, before, at = "", "", 0  # the value so far, the part before this one, its start
    in_list = False  # the value so far is a list
    begun, depth, level = "\n", 0, 0  # the sign before this part, the open brackets, those around the key in force
    for end in [*_PART_SIGN.finditer(said), None]:
        raw = said[at:end.start() if end else len(said)]
        part = raw.strip(" \t")
        label = part.lstrip("-? \t").strip(" \t\"'")
        # `Status: active, owner: Ava`: a name that stands beside the key in force is no value of it.
        beside = end is not None and end[0] == ":" and (
            begun == "," and depth <= level or begun == "\n" and not depth and raw[:1] not in (" ", "\t", "-", ""))
        if closing and not beside and not _NO_VALUE.fullmatch(part):
            value, in_list = f"{value} {label}".strip()[:300], in_list or begun == "\n" and part[0] == "-"
            words = [value, *re.split("[;、，]", label), *_TAG_SIGN.findall(label)] if len(label) <= 300 else []
            if any(word[:2] != "# " and marks.is_one_of(word, closing) for word in words):
                return True
        if end is None:
            return False
        if end[0] == ":":
            # A key can be cut in two by a line break, and it can follow a value on the same line.
            found = marks.closing_words(label) or marks.closing_words(f"{before} {label}") if len(raw) <= 100 and "#" not in part else frozenset()
            if found or beside:
                level = depth
            closing = found | closing if not beside and (not value or value == label) else found
            value, before, in_list = "", "", False
        elif end[0] == "\n":
            before = label
            following = said[end.end():end.end() + 1]
            goes_on = depth or not value or following in (" ", "\t") or following == "-" and in_list
            closing = closing if goes_on else frozenset()
        else:
            before = ""
            depth = max(0, depth + (end[0] in "{[") - (end[0] in "}]"))
            value = "" if end[0] == "," else value
        begun, at = end[0], end.end()


def _first_paragraph(below: list[str]) -> tuple[list[str], list[str]]:
    """What stands before the next words, and the lines from there on."""
    at = next((number for number, line in enumerate(below) if not _no_content(line) and not _BARE_RULE.match(line)), len(below))
    return below[:at], below[at:]


def _paragraphs(lines: list[str], wanted: int = 1) -> list[str]:
    """The first paragraphs of lines that can be metadata without an end.

    An empty line ends one, but not inside a value: after a key whose value has not come yet, in
    open brackets, and before an indented line or a list below its key.
    """
    ended, content = None, False  # the empty line behind the last words
    depth, waits, key, holds_list = 0, False, False, False
    for number, line in enumerate(lines):
        if not line.strip():
            ended = number if content and ended is None else ended
            continue
        text = _without_comment(line)
        if not text.strip():
            continue
        listed, indented = bool(_DASH.match(text)), text[0] in " \t"
        if ended is not None and not (depth or waits or indented and key or listed and holds_list or text[0] in ":}]"):
            wanted -= 1
            if not wanted:
                return lines[:ended]
        ended, content = None, True
        found = _KEY_END.search(text)
        said = _NODE_SIGN.sub("", text[found.end():] if found else text.strip()).lstrip("-? \t").rstrip()
        waits = bool(found or listed or text[0] == "?") and bool(_NO_VALUE.fullmatch(said))
        if not indented and not listed and not depth:
            key, holds_list = bool(found) or text[0] == "?", bool(found) and not said
        if depth or said[:1] in ("{", "["):
            depth = max(0, depth + sum(map(text.count, "{[")) - sum(map(text.count, "}]")))
    return lines


def _reason_below(below: list[str]):
    """The question for a text whose first block holds nothing or only words: the next one can be the one that was meant.

    ``below`` begins with the line that closes the first block. More rule lines, comments and
    empty lines can follow it.
    """
    above, rest = _first_paragraph(below)
    if not rest:
        return None
    if _ODD_CONTROL.search("\n".join(above)):
        return "not_understood"
    opened = _BLOCK_CLOSING.match(rest[0])  # `--- {privacy: private}`
    inside, closing = _to_the_closing(rest[1:] if opened else rest)
    first = rest[0][3:].strip(" \t") if opened else ""
    reason = _reason_of_a_block(inside, _no_content(first))
    together = not above or above[-1].strip()
    whole = closing and all(map(str.strip, inside))  # it has an end, and no empty line
    if reason is _WORDS or reason and together and (opened or whole):
        # A block that stands below the rule line, with an end and no empty line, is one like any other.
        return "marked" if _says_private(_paragraphs([first, *rest[1:]] if opened else rest)) else None if reason is _WORDS else reason
    if reason is None:
        return None
    # An ordinary text can begin here (`Date: 2026-12-28`, and then a sentence). Only a mark counts.
    if whole and reason == "marked" and _is_read(inside):
        return "marked"
    inside = [first, *inside]
    if not closing or opens_as_prose(inside[1:]):
        inside = _paragraphs(inside)
    return "marked" if _says_private(inside) else None


def _is_read(lines) -> bool:
    try:
        _entries(_plain_lines(lines))
    except _NotUnderstood:
        return False
    return True


def _plain_lines(lines) -> list[str]:
    """The lines of a block as the reader takes them. A sign that is odd here raises."""
    # Before the comment lines are set aside: a full parser ends a comment at a
    # character that is odd here, and reads a key after it.
    if _ODD_CONTROL.search("\n".join(lines)):
        raise _NotUnderstood("a control character")
    lines = [_ODD_SPACE.sub("_", line) for line in lines]
    if any("\t" in line[:len(line) - len(line.lstrip(" \t"))] for line in lines):
        raise _NotUnderstood("a tab before a line")
    return lines


def _entries(lines) -> _Mapping:
    """The entries of a block. A form that the reader does not take apart raises."""
    reader = _BlockReader(lines)
    start = reader.peek()
    if start is None or _DASH.match(start.strip()):
        raise _NotUnderstood("a list where the keys should be")
    pairs = reader.mapping(_indent(start))
    if reader.peek() is not None:
        raise _NotUnderstood("a line that stands outside the block")
    return pairs


_WORDS = "words"  # the answer for a block that holds nothing or only words


def _reason_of_a_block(lines: list[str], plain: bool):
    """The question for one block alone: ``"marked"``, ``"not_understood"``, ``_WORDS`` or ``None``."""
    if plain and all(map(_no_content, lines)) and not _ODD_CONTROL.search("\n".join(lines)):
        return _WORDS
    if _flat_reading_excludes(lines):
        return "marked"
    if not plain:
        return "not_understood"
    try:
        lines = _plain_lines(lines)
        if opens_as_prose(lines):
            return _WORDS
        entries = _entries(lines)
        return "marked" if _tree_excludes(entries) or _holds_an_unread_mark(entries) and _says_private(lines) else None
    except _NotUnderstood:
        return "not_understood"


def metadata_reason(text: str = ""):
    """Why the text's own metadata keeps it private, or ``None`` when it does not.

    ``"marked"``: a privacy key says so. ``"not_understood"``: the block has a form this
    reader does not take apart, so nobody can say that it holds no privacy key.
    """
    block = _metadata_lines(str(text or ""))
    if block is None:
        return None
    lines, plain, below = block
    reason = _reason_of_a_block(lines, plain)
    if reason is not _WORDS:
        return reason
    # Words between two rule lines are no metadata, so the person can have written the mark beside
    # them or directly below. Nobody can say what such lines are, so only a known word counts.
    return "marked" if _says_private(lines if below else _paragraphs(lines, 2)) else _reason_below(below)


def marked_excluded(text: str = "", metadata=None) -> bool:
    """True when the text's own metadata, or the given mapping, keeps it private."""
    if isinstance(metadata, dict) and _pairs_exclude(metadata.items()):
        return True
    return metadata_reason(text) is not None


def metadata_excludes(metadata) -> bool:
    """The same question for a mapping alone, with no text to read."""
    return isinstance(metadata, dict) and _pairs_exclude(metadata.items())


def holds_marked_block(text: str = "") -> bool:
    """True when a metadata block that says "do not remember" opens on any line.

    For a text that comes in. A note that is pasted after a line of introduction, in a
    code fence, with a margin or as a quotation still holds its own block below a `---` line. From each
    such line on, the text is asked the question of `metadata_reason`, as if it were a note.
    A form that is not read is no reason to refuse: rule lines around other words are ordinary
    writing. There only a mark with a known word counts. A note that is typed again in another
    shape is not recognised; the policy does not judge meaning.
    """
    lines = re.split("\r\n|[" + _WIDE_BREAKS + "]", str(text or ""))
    inside = [line.lstrip(" \t>\ufeff") for line in lines]
    work = 8 * (sum(map(len, inside)) + len(lines)) + 20_000  # signs
    closed: set[int] = set()  # the lines that close a block that was read
    asked = set()  # the words below several rule lines are asked about once
    for start, opening in enumerate(inside):
        if not _BLOCK_CLOSING.match(opening) or opening[0] == ".":
            continue
        margin = lines[start][:len(lines[start]) - len(opening)]

        def the_rest(at: int, wanted) -> list[str]:
            """The lines from ``at`` to the first rule line at which ``wanted`` is content."""
            taken, content = [], False
            for number in range(at, len(lines)):
                line = lines[number]
                line = line[len(margin):] if line.startswith(margin) else line if line.strip(" \t>") else ""
                taken.append(line)
                if content and _BLOCK_CLOSING.match(line):
                    break
                content = content or wanted(line)
            return taken

        block = the_rest(start + 1, lambda line: True) if start + 1 < len(lines) else []
        if block and _BLOCK_CLOSING.match(block[0]):
            block = block[:1]
        ends = bool(block) and bool(_BLOCK_CLOSING.match(block[-1]))
        within = block[:-1] if ends else _paragraphs(block, 2)
        reason = _reason_of_a_block(within, _no_content(opening[3:])) if ends else "not_understood"
        work -= sum(map(len, block)) + len(block)
        if ends and reason is None:
            closed.add(start + len(block))
        if not ends and start in closed:
            continue  # the text of a note whose metadata was read
        if reason == "marked" or reason and _says_private([opening[3:], *within]):
            return True
        if reason is _WORDS:
            below = the_rest(start + len(block), lambda line: not _no_content(line) and not _BARE_RULE.match(line))
            above = len(_first_paragraph(below)[0])
            work -= len(below)
            if (start + len(block) + above, margin, above > 0) not in asked:
                asked.add((start + len(block) + above, margin, above > 0))
                work -= sum(map(len, below))
                if _reason_below(below) == "marked":
                    return True
        if work < 0:
            return True  # so many rule lines that nobody reads them all
    return False


_NOT_TEXT = re.compile(r"true|false|yes|no|on|off|y|n|null|~|[-+]?\.?(?:inf|nan)|[-+.]?\d[\w.:+-]*", re.I)


def metadata_text(value) -> str:
    """One line of text as a metadata value that this reader and a full parser read as text.

    A writer of note metadata passes a title through here. Text that a parser would
    read as something else (a list, a tag, an anchor, a key such as `Decision: use
    this`, a comment after ` #`) is put in quotes, so the note that is written can be
    read back here and in a note tool. A character that metadata cannot hold (a control
    character, a byte order mark) becomes a space.
    """
    text = " ".join(_ODD_CONTROL.sub(" ", str(value or "")).split())
    if not text:
        return ""
    try:
        understood = _BlockReader([]).value(text, 0)
    except _NotUnderstood:
        understood = None
    # `<<` and `=` are words of their own to a full parser, `Yes` and `1984` are no text.
    if (understood == text and text[0] not in _KEY_STARTS and not _KEY_END.search(text)
            and text not in ("<<", "=") and not _NOT_TEXT.fullmatch(text)):
        return text
    if '"' not in text and "\\" not in text:
        return '"' + text + '"'
    return "'" + text.replace("'", "''") + "'"


class PolicyError(ValueError):
    """A refusal whose message never includes the excluded input or unsafe path."""


class _SourceSignature(NamedTuple):
    size: int
    mtime_ns: int
    sha256: str


@dataclass(frozen=True)
class _AdmittedSource:
    text: str  # as it is on the disk, for a program that writes the note again or compares it
    signature: _SourceSignature
    name: str = ""

    @functools.cached_property
    def shown(self) -> str:
        """The text as an assistant and the index get it."""
        return hide(self.text, self.name)


@dataclass(frozen=True)
class _ExcludedSource:
    reason: str = ""


@dataclass(frozen=True)
class _UnavailableSource:
    reason: str = ""


# What `doctor` tells the person about a file that is not in memory.
WHY_WITHHELD = {
    "marked": "its metadata marks it private",
    "not_understood": "its metadata block has a form that is not read. Write plain `key: value` lines",
    "credential_pattern": "it holds what looks like a password or a key. Take it out of the note",
    "forgotten": "it was forgotten",
    "superseded": "a newer note replaces it",
    "not_utf8": "it is not UTF-8 text. Save it again as UTF-8",
    "link": "it is a link. Put the file or the folder itself into the vault",
    "second_name": "the file has a second name (a hard link). Copy it, and delete one of the two",
    "unreadable": "it cannot be opened. Look at its permissions",
    "changing": "another program is writing it. It is read again with the next question",
}


_SourceObservation = Union[_AdmittedSource, _ExcludedSource, _UnavailableSource]


def refusal(error: PolicyError) -> dict:
    return {"ok": False, "error": str(error), "policy": POLICY}


def _unique_object(pairs):
    out = {}
    for key, value in pairs:
        if key in out:
            raise ValueError("duplicate policy field")
        out[key] = value
    return out


def _relative(value):
    """Whether this names a note below the vault: any name that the search finds can be decided about.

    A name of one system can mean a place outside the vault on another (`C:x.md`). Such a name is no
    error in a list that travels, and nothing is read by it: `_read_source` asks where a path leads.
    """
    return (isinstance(value, str) and value and not PurePosixPath(value).is_absolute()
            and all(part not in {"", ".", ".."} for part in value.split("/"))
            and value.lower().endswith(".md"))


def _digest(value):
    return isinstance(value, str) and _DIGEST.fullmatch(value) is not None


_OLD_WORD = re.compile(r"\w+")


@functools.lru_cache(maxsize=None)
def _word():
    """A word with its vowel signs. `\\w` leaves those out, so `हैदराबाद` was four words and hid every note about that city.

    The signs that change the look of an emoji are no part of a word.
    """
    signs = [code for code in range(0x300, 0x1e950) if unicodedata.category(chr(code))[0] == "M" and not 0x20d0 <= code <= 0x20ff and not 0xfe00 <= code <= 0xfe0f]
    return re.compile(f"\\w[\\w\u200c\u200d{''.join(map(chr, signs))}]*")


def _words(text, cut=None):
    text = unicodedata.normalize("NFKC", text).casefold()
    return (_OLD_WORD if text.isascii() else cut or _word()).findall(text)


# How a sentence is cut into fingerprints: the text between two units, the fewest units
# that identify a sentence, and the size of a window. A sentence in a script without
# spaces is one long word, and so is a Korean compound. Any change around it gives another
# word. It is also cut by letters, two for each word.
_PRINTS = {"words": (" ", 2, 8), "characters": ("", 4, 16)}
# A short sentence is looked for where it is said alone, and not inside a longer one: `We had dinner.`
# So are words that stood beside others on a line, whatever their number: `on the way`, `Asha, Lena and Ravi`.
_ALONE, _MOST_ALONE = "alone", 12
_SHORT = {"words": 5, "characters": 8}  # a sentence with fewer


class _Alone(str):
    """Such words."""


# `[words](target)`, `[[target|words]]` and `[[words]]`: only the words are read by a person.
_LINK = re.compile(r"\[\[(?:[^\[\]|\n]*\|)?([^\[\]\n]*)\]\]|\[([^\[\]\n]+)\]\([^()\n]*\)")


def _plain_words(text, cut=None):
    """The words without links and emphasis. `_` is a letter for `\\w`, so `_I left_` was `_i`, `left_`."""
    return [word for word in (word.strip("_") for word in _words(_LINK.sub(r"\1\2", text), cut)) if word]


def _units(words):
    joined = "".join(words)
    return {"words": words, "characters": joined if BY_LETTER.search(joined) else ""}


def _window_digests(units, kind, width):
    joiner = _PRINTS[kind][0]
    for offset in range(len(units[kind]) - width + 1):
        yield hashlib.sha256(joiner.join(units[kind][offset:offset + width]).encode()).hexdigest()


def _sentence_prints(sentence):
    words = _plain_words(sentence)
    units = _units(words)
    if not isinstance(sentence, _Alone) and not any(len(units[kind]) >= fewest for kind, (_joiner, fewest, _window) in _PRINTS.items()):
        return  # one word says nothing about one note
    if isinstance(sentence, _Alone) or all(len(units[kind]) < fewest for kind, fewest in _SHORT.items()):
        if words:
            yield _ALONE, len(words), hashlib.sha256(" ".join(words).encode()).hexdigest()
        return
    for kind, (_joiner, fewest, window) in _PRINTS.items():
        if len(units[kind]) >= fewest:
            width = min(window, len(units[kind]))
            for digest in _window_digests(units, kind, width):
                yield kind, width, digest


# `[words](https://...)`: the name of a page, and no name of a note.
_PAGE = re.compile(r"\]\([a-z][a-z0-9+.-]*:", re.I)


def _note_names(line):
    """The words of the links on a line that lead to other notes."""
    return ["".join(filter(None, link.groups())) for link in _LINK.finditer(line) if not _PAGE.search(link[0])]


# A line that the toolkit writes into a note by itself says nothing about the person.
_OWN_LINE = re.compile(r"\A\s*(?:_Captured via Memory API\._|Manual apply: review and edit `[^\n]*` \(auto-apply not enabled[^\n]*"
                       r"|This is a scratch draft you review; it is not a Self proposal and grants no access\.)\s*\Z")
_ORIGIN = re.compile(r"\A\s*Imported from [^\n]{1,300}\.\s*\Z")
_COMMENT = re.compile(r"<!--(.*?)(?:-->|\Z)", re.S)
# Words that the toolkit puts before a title, and the title that it gives to the summary of a chat.
_OWN_WORDS = re.compile(r"\A(?:(?:Inbox capture — )?(?:Session \d{4}-\d\d-\d\d\Z)?|(?:Note proposal — |Proposed update for ).*)")

_FIRST_LINK = re.compile(r"\A[^\w\[]*(?:" + _LINK.pattern + ")")
_HEADING = re.compile(r"[ \t]*(#{1,6})[ \t]+(.*?)[ \t#]*\Z")
_TAG_LINE = re.compile(r"\A\s*(?:#[^\s#]+\s*)+\Z")
# When a note was written: `**Date:** 2026-12-28 10:30`.
_WRITTEN = re.compile(r"\W*(?:(?:date|day|time|week(?: of)?|(?:last )?(?:updated|modified|edited)|created|written)(?: on| at)?\W+)?"
                      r"\d{4}-\d\d-\d\d(?:[T ,]*\d\d:\d\d(?::\d\d)?Z?)?\W*\Z", re.I)
_TABLE_RULE = re.compile(r"\A\s*(?:\|\s*)?:?-+:?\s*(?:\|\s*:?-+:?\s*)*(?:\|\s*)?\Z")
# Metadata keys whose value says where a note belongs. The next note of the same project has it too.
_GROUPS = frozenset("""project projects area source sources author authors owner category categories tags topic topics related aliases
    company organisation organization client customer team course class series location place venue channel attendees participants
    people type status schema priority stage phase proposal_target questions""".split())
_KEY_BEFORE = re.compile(r"\A\s*(?:-\s+)*(?:[\w -]{1,60}|\"[^\"]*\"|'[^']*'):(?=\s|\Z)\s*")
# Any key that the reader of metadata takes: `app.items`, `x/y`. What stands before the colon can
# also be words, so the line counts with it too.
_ANY_KEY = re.compile(r"\A\s*(?:-\s+)*(?:\"[^\"\n]*\"|'[^'\n]*'|[^\s\"'\[{#-][^\n]*?):(?=\s|\Z)\s*")
_DASHES = re.compile(r"\A\s*(?:-\s+)*")
_FLOW_SIGN = re.compile(r"[\[\]{},]|[^\[\]{},\"']+|[\"']")
_QUOTED = re.compile(r"\"(?:[^\"\\]|\\.)*\"|'(?:[^']|'')*'", re.S)
_COMMENT_SIGN = re.compile(r"(?:\A|\s)#\s*")


def _on_one_line(lines, place):
    """``(elements, next place)`` of a list such as `[one, "two, three"]` or `{a: one}` that opens here.

    Only in there does a comma stand between two values, and not inside quotes. In a sentence it
    cuts nothing: forgetting `Lunch is off, as I said before` must not take the last words from
    every other note. `[Draft] Lunch is off` is a sentence too, and then there are no elements.
    """
    elements, depth = [""], 0
    for number in range(place, len(lines)):
        line, at = lines[number], 0
        while at < len(line):
            opens = not elements[-1].strip() or elements[-1].rstrip()[-1] in ":-"
            token = opens and _QUOTED.match(line, at) or _FLOW_SIGN.match(line, at)
            at, sign = token.end(), token[0]
            if sign not in ("[", "]", "{", "}", ","):
                elements[-1] += sign
                continue
            depth += {"[": 1, "{": 1, ",": 0}.get(sign, -1)
            elements.append("")
            if depth == 0:
                rest = line[at:].strip()
                return ([], place + 1) if rest and rest[0] != "#" else ([*elements, rest], number + 1)
        elements[-1] += " "
    return elements, len(lines)


def _wrapped(before, line):
    """Whether an editor broke a sentence here because the line was full. Then the words up to
    the next full stop are the end of a sentence, and say nothing alone (`to the house.`)."""
    end = before.rstrip()[-40:]
    return (len(before.strip()) >= 40 and line.strip()[:1].islower()
            and all(stop.end() < len(end) for stop in SENTENCE_END.finditer(end)))


def _metadata_texts(text):
    """The texts in the metadata block, also in a list, a mapping, a comment or on several lines.

    Each value is taken apart by its form, and no word of it is left out. A reader of values
    would not see every place where words can be, such as a comment.
    """
    block, entries, group = _metadata_lines(text), [], False
    for line in block[0] if block else ():
        key = _KEY_BEFORE.match(line)
        if line.strip() and not line[0].isspace() and not _DASH.match(line):
            group = bool(key) and marks.plain(key[0].strip().rstrip(":")) in _GROUPS
            entries.append([])
        # Of such a key only a comment is the person's own. ` #12` inside quotes is none.
        said = " ".join(found[0] for found in _QUOTED_OR_COMMENT.finditer(line) if not found[1]) if group else line.strip()
        if said:
            entries = entries or [[]]
            entries[-1].append(said)
    for lines in entries:
        values = [_ANY_KEY.sub("", line, count=1) for line in lines]
        values = [_DASHES.sub("", value) for value in values]
        yield from _said(" ".join([_KEY_BEFORE.sub("", lines[0], count=1), *lines[1:]]) if lines else "")
        place = 0
        while place < len(lines):
            if values[place][:1] in ("[", "{"):
                elements, place = _on_one_line(values, place)
                for element in elements:
                    yield from _said(element)
                if elements:
                    continue
                place -= 1
            words = lines[place]
            if place and _wrapped(lines[place - 1], words):
                first, *others = SENTENCE_END.split(words)
                words = words if _length(first) > 4 else " ".join(others)
            yield from _said(words)
            place += 1


def _said(text):
    """The text of one value without its key, and each sentence and comment in it."""
    for words in {_KEY_BEFORE.sub("", text, count=1), _ANY_KEY.sub("", text, count=1)}:
        for part in {words, *_COMMENT_SIGN.split(words)}:
            part = _OWN_WORDS.sub("", part.strip().strip("\"'"))
            yield from {part, *SENTENCE_END.split(part)}


def _body_lines(text):
    """The lines of the body that a person wrote, without comments, each with whether it is the
    head of a table, and whether it goes on with the sentence of the line before."""
    frontmatter, body = split_frontmatter(text)
    own = [_OWN_LINE, _ORIGIN] if "imported" in str(frontmatter.get("tags")) else [_OWN_LINE]
    lines = _COMMENT.sub("", body).splitlines()
    for before, line, following in zip(["", *lines], lines, [*lines[1:], ""]):
        if line.strip() and not any(form.match(line) for form in (*own, _TAG_LINE, _WRITTEN, _TABLE_RULE)):
            yield (line, "|" in line and "|" in following and _TABLE_RULE.match(following) is not None,
                   not _HEADING.match(before) and "|" not in before and _wrapped(before, line))


_ADDRESS = re.compile(r"\b[a-z][a-z0-9+.-]{1,20}://\S+", re.I)
_CUT = re.compile(r"[\[\](){}<>|;\"\u201c\u201d\u201e\u00ab\u00bb*~=+\u2022\u00b7\u2013\u2014\uff1a\uff1b\uff08\uff09\u3008-\u3011\u2600-\u27bf"
                  r"\U0001f300-\U0001faff]|:(?!\d)|\s-+(?=\s)")


# The signs of `_CUT` between two things that are said. The others can stand around a word in the middle of a sentence.
_CLAUSE = re.compile(r"[;|\u2022\u00b7\u2013\u2014\uff1a\uff1b]|:(?!\d)|\s-+(?=\s)")
_IN_NAMES = frozenset("of and the & e y et und de del della di da do dos du des der den la le les los am an van von".split())
_NUMBER = re.compile(r"(?<![\w+])(?!\d{1,2}\.\d{1,2}\.\d{2,4}(?!\w))[1-9]\d*(?:[.,'\u2019\u00a0\u202f]\d+)+(?!\w)")


def _is_a_name(words, capitals=1):
    """Whether the words look like `Bank of America` or `IBM India Ltd`. Many notes hold the name of a client.

    So does `Soy de Madrid`. That is why such words still count where they are said alone.
    """
    if re.search(r"[.:;,!?\d]\s", words) or words.isupper() or words.startswith("I "):
        return False
    said = [word for word in re.findall(r"&|[^\W_][\w&'\u2019.-]*", words) if word.lower() not in _IN_NAMES]
    return capitals <= len(said) < 6 and all(word[0].isupper() for word in said)


def _are_names(words):
    """`Asha, Lena and Ravi`"""
    return all(word[0].isupper() for word in re.findall(r"[^\W_][\w'\u2019.-]*", words) if word.lower() not in _IN_NAMES)


_WHEN = re.compile(r"\b(?:(?:1[89]|20)\d\d|\d{1,2}[:.]\d\d)\b")  # a year or a time of day
# What stands around words without a meaning of its own: a tick box, the kind of a call-out, a sign of HTML for the form of a word.
_MARKS = re.compile(r"(?<!\S)\[[ xX]\](?!\S)|\[![\w-]{1,20}\][-+]?|</?(?:b|i|u|s|a|em|strong|span|mark|code|small|sub|sup|del|ins|font|kbd)(?:\s[^<>]{0,200})?/?>", re.I)


def _clauses(sentence):
    """The words of a line, cut at the signs: a list of clauses, each a list of its parts."""
    clauses = []
    for clause in _CLAUSE.split(_ADDRESS.sub("|", _MARKS.sub(" ", sentence))):
        said = []
        for part in _CUT.split(clause):
            words = part.split()
            first = next((place for place, word in enumerate(words)
                          if word[0] not in "#^" and (word.isdigit() or _NUMBER.fullmatch(word) or any(map(str.isalpha, word)))), len(words))
            words = words[first:]
            while words and words[-1][0] in "#^":
                del words[-1]
            if words:
                said.append(" ".join(words))
        if any(map(str.isalpha, "".join(said))):
            clauses.append(said)
    return clauses


def _parts(sentence):
    """The words between the signs on a line: behind a date, a tick box, a name, or before a tag.

    A person says `Maya lives upstairs` again without them. Signs can also stand around one word of a
    sentence, as in `**Maya** lives upstairs`, so what stands between two colons counts whole too.
    """
    parts = dict.fromkeys(part for said in _clauses(sentence) for part in (*said, " ".join(said)) if sum(map(str.isalpha, part)) > 1)
    # Many notes hold the same sum: `Budget: INR 1,50,000` says two words behind the colon.
    lengths = {part: _length(_NUMBER.sub("0", part)) for part in parts}
    return [_Alone(part) if length <= _MOST_ALONE else part for part, length in lengths.items() if length > 2]


def _said_alone(text, widths):
    """The digests of each few words (as many as one of the ``widths``) that are a whole sentence of the text, or all that is said on a line.

    The rows of a table are no such place: `| on the way |` stands in many. Neither is the title of the
    page of a client, nor a list of clients: a name of three capitals, such as `IBM India Ltd`, counts only when a
    text says nothing else.
    """
    _frontmatter, body = split_frontmatter(text)
    body = _FOOTER.sub("", _LINK.sub(r"\1\2", body)).strip().splitlines()
    heads = [*_metadata_texts(text), *(heading[2] for line in body if (heading := _HEADING.match(line)))]
    title = len(body) == 1  # the title of a note, by itself
    if title:
        heads, body = heads + body, []
    said = [sentence for line in body if line.count("|") < 2 and not _HEADING.match(line) for sentence in SENTENCE_END.split(line) if re.search(r"\w", sentence)]
    said = [sentence for sentence in said if len(said) == 1 or not _is_a_name(" ".join(re.findall(r"\w+(?:[&'\u2019.-]+\w+)*", sentence)), capitals=3)]
    for sentence in (*said, *(sentence for line in heads if not _is_a_name(line) for sentence in SENTENCE_END.split(line))):
        # `Dec 28, 2026: Maya lives upstairs` says only one thing. `Client: Bank of America` says two.
        clauses = [words for words in map(" ".join, _clauses(sentence)) if not (len(words.split()) < 5 and re.search(r"\d", words) and _WHEN.search(words))]
        # Four words behind a name are a statement again (`Anna: Maya lives upstairs now`), and the people who were present are none.
        for words in {sentence, *(words for words in clauses if len(clauses) == 1 or len(words.split()) > 3 and not _are_names(words))}:
            for plain in (_plain_words(words), *(() if words.isascii() else (_plain_words(words, _OLD_WORD),))):
                if len(plain) in widths:
                    yield hashlib.sha256(" ".join(plain).encode()).hexdigest()
    # And each short sentence where `_fingerprints` takes one from: behind a comment or a link, over two lines, in a cell.
    places = ((words, prints) for words, prints in _sentences(text) if not _is_a_name(words, capitals=1 if title else 3))
    heads = ((words, _sentence_prints(words)) for words, fewest in _heads(text) if _length(words) >= fewest and not _is_a_name(words))
    for words, prints in itertools.chain(places, heads):
        if not isinstance(words, _Alone):
            yield from (digest for kind, width, digest in prints if kind == _ALONE and width in widths)


def _heads(text):
    """``(words, fewest)`` of each text in a note that is no sentence of its body.

    The title, the other metadata, the headings, the cells of tables and the comments. Several
    notes can have them in common. ``fewest`` is how many words such a text needs to say
    something about one note. A title is often only a name (`Visa for Japan`), so it needs five, as a heading does.
    """
    title = _plain_words(_OWN_WORDS.sub("", str(split_frontmatter(text)[0].get("title") or "")))
    for words in _metadata_texts(text):
        # A date, an id and an address are no sentence, and the next note can have the same.
        if not _WRITTEN.match(words) and (len(words.split()) > 1 or BY_LETTER.search(words)):
            fewest = 5 if _plain_words(words) == title else 3
            yield from ((said, fewest) for said in (words, *_parts(words)))
    for line, heads_a_table, _goes_on in _body_lines(text):
        heading = _HEADING.match(line)
        if heading:
            yield _OWN_WORDS.sub("", heading[2]), 5
        elif line.count("|") > 1:
            cells = _LINK.sub(r"\1\2", line).split("|")
            yield from ((said, 3 if isinstance(said, _Alone) else 5 if heads_a_table else 4) for cell in cells for said in (cell, *_parts(cell)))
    for comment in _COMMENT.finditer(split_frontmatter(text)[1]):
        for sentence in (words for line in comment[1].splitlines() for words in SENTENCE_END.split(line)):
            yield from ((said, 3) for said in (sentence, *_parts(sentence)))


def _sentences(text):
    """``(sentence, prints)`` of the body, without the prints of the names of other notes in it."""
    end = ""  # the last words of the line before
    for line, heads_a_table, goes_on in _body_lines(text):
        if heads_a_table or _HEADING.match(line):
            continue
        names = _note_names(line)
        if names and not re.search(r"\w", _LINK.sub("", line)):
            continue  # an entry of an index: the name of another note, and nothing about this one
        named = {found for name in names for words in (name, _Alone(name)) for found in _sentence_prints(words)}
        said = [_LINK.sub(r"\1\2", line)]
        if names and _FIRST_LINK.match(line):  # `- [[Clinic]] I moved to Pune`: the words behind the name say it alone
            said.append(_LINK.sub(r"\1\2", _FIRST_LINK.sub("", line)))
        sentences = [sentence for words in said for sentence in SENTENCE_END.split(words)]
        if goes_on:
            first = sentences[0]
            sentences[0] = f"{end} {first}"
            sentences += [first] if _length(first) > 4 else []
        # Of a sentence over many lines, seven words are enough for every window that crosses a line.
        end = " ".join(SENTENCE_END.split(said[0])[-1].split()[-7:])
        for sentence in sentences:
            yield from ((words, set(_sentence_prints(words)) - named) for words in (sentence, *_parts(sentence)))


def _length(sentence):
    """How many words it has. Two letters of a script without spaces count as one."""
    return max(len(_plain_words(sentence)), len(BY_LETTER.findall(sentence)) // 2)


def _prints_of_templates(vault):
    """What every note made from a template holds. It says nothing about one of them."""
    from knowledgeos.resources import toolkit_root

    found = set()
    for folder in (toolkit_root() / "Templates", Path(vault) / "Templates"):
        for path in folder.rglob("*.md"):
            with contextlib.suppress(OSError):
                text = path.read_text(encoding="utf-8", errors="replace")
                found.update(*(_sentence_prints(words) for words, _fewest in _heads(text)), *(prints for _words, prints in _sentences(text)))
    return found


def _fingerprints(text, common=frozenset()):
    """What a text says: ``{(kind, width, digest)}`` of its sentences, its title, its long headings.

    Two words such as "Next steps" stand in many notes that have nothing to do with this
    one. They count only when the text holds nothing longer. ``common`` is what the
    templates hold.
    """
    heads, telling, short = set(), set(), set()
    for words, fewest in _heads(text):
        if _length(words) >= fewest:
            heads.update(_sentence_prints(words))
    for sentence, prints in _sentences(text):
        long = len(_plain_words(sentence)) > 2 or BY_LETTER.search(sentence) and len(sentence.strip()) > 5
        (telling if long else short).update(prints)
    found = heads - common | (telling - common or short - common)
    if not found:
        frontmatter, body = split_frontmatter(text)
        title = frontmatter.get("title") or next((line[2:] for line in body.splitlines() if line.startswith("# ")), "")
        found = set(_sentence_prints(str(title)))
    return found


_LIST_SIGNS = re.compile(r"\A(?:[\s>*+-]|\[[ xX]\])+")
# How much the answer to `forget` names: letters of a sentence, notes for one, and sentences.
_LONGEST_LINE, _NAMED_NOTES, _NAMED_LINES = 300, 5, 10


class _Sentences:
    """Sentences by their digests, and which of them a text says.

    Two questions are asked with it: whether a text that is to be saved says a forgotten sentence, and which
    other notes share one with the note that is forgotten. No note is withheld by it, and none loses a word.
    """

    def __init__(self, prints):
        """``prints``: {(kind, width, digest)}."""
        self.by_kind = {}
        for kind, width, digest in prints:
            self.by_kind.setdefault((kind, width), set()).add(digest)

    def _found(self, text, anywhere):
        cuts = []
        # A list of 0.4 has words with the emphasis on them, and one of 0.6.3 words without their vowel signs.
        for cut in (_plain_words, _words, *(() if text.isascii() else (lambda part: _plain_words(part, _OLD_WORD), lambda part: _words(part, _OLD_WORD)))):
            words = cut(text)
            if words not in cuts:
                cuts.append(words)
        for units in map(_units, cuts):
            for (kind, width), digests in self.by_kind.items():
                if kind != _ALONE or anywhere:
                    yield from ((kind, width, digest) for digest in _window_digests(units, "words" if kind == _ALONE else kind, width) if digest in digests)
        # Only a text that holds the few words at all is asked whether they are said alone there.
        alone = {width: digests for (kind, width), digests in self.by_kind.items()
                 if kind == _ALONE and any(not digests.isdisjoint(_window_digests(_units(words), "words", width)) for words in cuts)}
        if alone:
            every = {digest: width for width, digests in alone.items() for digest in digests}
            yield from ((_ALONE, every[digest], digest) for digest in _said_alone(text, alone) if digest in every)

    def said_in(self, text, anywhere=False):
        """The prints of the sentences that the text says.

        ``anywhere``: also a few words that stand inside a longer sentence. A new text is not refused for those (`We had
        dinner with Jonas`), but a note in memory with `Mira says that Lena is pregnant` does tell `Lena is pregnant`.
        """
        return set(self._found(text, anywhere)) if self.by_kind else set()


def _name_said(relative):
    """What the name of a file says: `Inbox/2026-12-31-Maya-left.md` says `Maya left`."""
    return re.sub(r"\A[\d\s-]+(?=\D)", "", re.sub(r"[-_]+", " ", PurePosixPath(relative).stem)).strip()


def _print_kind(fingerprint):
    """``(kind, width)`` of one stored fingerprint, or an error for a form that is not known."""
    kind = next((name for name in (*_PRINTS, _ALONE) if isinstance(fingerprint, dict)
                 and set(fingerprint) == {name, "sha256"}), None)
    if kind is None or not _digest(fingerprint["sha256"]):
        raise ValueError("policy fingerprint")
    _joiner, fewest, window = _PRINTS.get(kind, ("", 1, 2 * _MOST_ALONE))
    if type(fingerprint[kind]) is not int or not fewest <= fingerprint[kind] <= window:
        raise ValueError("policy fingerprint")
    return kind, fingerprint[kind]


_INLINE_TAG = re.compile(r"(?<!\S)#(?=[^\s#]*[^\W\d])[^\s#]+")  # `#4532` is a number
_MOMENT = re.compile(r"^timestamp:[ \t]*[\"']?(\d{4}-\d\d-\d\d)[Tt ](\d\d:\d\d:\d\d\.\d{1,9})(?:[Zz]|\+00:00)?[\"']?\s*$", re.M)
_FORM = re.compile(r"[*_`\\]|~~|==|[.,;:!?]+(?=\s|\Z)")
_FOOTER = re.compile(r"(?<!#)#+ Links\s+[-+*] Inbox Index\s+[-+*] Self\s*\Z")
_MOST_SAID = 12


def _moment(text):
    """When the toolkit saved the note, in one form. A program that edits metadata can write it in another."""
    found = _MOMENT.search(text[:4000])
    # `T00:00:00.000Z` is a day, which many notes have.
    return f"{found[1]}T{found[2].rstrip('0')}Z" if found and found[2].partition(".")[2].strip("0") else ""


def _to_the_millisecond(moment):
    """The moment as a program writes it that knows no smaller part of a second."""
    return re.sub(r"(\.\d{3})\d*Z", r"\1", moment).rstrip("0") + "Z"


def known_by(text):
    """What a note is known by when it lies elsewhere: ``moment``, ``words`` with their ``size``, and ``says``.

    The moment at which the toolkit saved it, which no other note has, or "". A digest of what it says,
    without its form, links and tags. The digests of its first sentences.
    """
    from knowledgeos import answers

    frontmatter, body = split_frontmatter(text)
    body = answers.said(_FOOTER.sub("\n", _LINK.sub(r"\1\2", _INLINE_TAG.sub("", body))))
    words = _FORM.sub("", unicodedata.normalize("NFKC", body)).split()
    sentences = (_plain_words(sentence) for line in body.splitlines() for sentence in SENTENCE_END.split(line))
    return {"moment": _moment(text), "size": len(words),
            "words": hashlib.sha256("\0".join([answers.said_on(frontmatter), *words]).encode()).hexdigest() if words else "",
            "says": list(itertools.islice((hashlib.sha256(" ".join(said).encode()).hexdigest()[:16] for said in sentences if len(said) > 2), _MOST_SAID))}


def _is_known_by(value):
    return (isinstance(value, dict) and set(value) == {"moment", "words", "size", "says"} and isinstance(value["says"], list)
            and type(value["size"]) is int
            and len(value["says"]) <= _MOST_SAID and all(isinstance(part, str) and len(part) <= 64
                                                         for part in (value["moment"], value["words"], *value["says"])))


# What a program writes into the metadata, or a person to find the note: no part of what the note says.
_ABOUT_THE_NOTE = re.compile("title|description|id|schema|type|status|tags?|aliases|questions|source|project|privacy|permalink|timestamp|lastmod|mtime|ctime"
                             "|(?:date_?|last_?)*(?:created|updated|modified|edited)(?:_?(?:at|on|date|time))?")
_TOP = re.compile(r"\A\s*#[ \t]+")
# How a digest of a whole text begins. It stands among the digests of the sentences, and no sentence has one like it. A field of its own
# would be a new form of the list, and 0.6.3 on another computer of the person gives no memory at all when it cannot read the list.
_WHOLE_TEXT = "0" * 16


def text_key(text):
    """A digest of all that a note says: its title, its words and the metadata of its own. "" when it says nothing.

    A copy has the same, under any file name, and so has the note with another tag or saved on another day.
    """
    from knowledgeos import answers

    frontmatter, body = split_frontmatter(text)
    body = _TOP.sub("", answers.said(_FOOTER.sub("\n", _LINK.sub(r"\1\2", _INLINE_TAG.sub("", body)))))
    title, words = (_FORM.sub("", unicodedata.normalize("NFKC", part)).split() for part in (str(frontmatter.get("title") or ""), body))
    if [word.casefold() for word in words[:len(title)]] != [word.casefold() for word in title]:
        words = [*title, *words]
    own = sorted(f"{key}: {value}" for key, value in frontmatter.items() if value and not _ABOUT_THE_NOTE.fullmatch(marks.plain(key)))
    return _WHOLE_TEXT + hashlib.sha256("\0".join([*own, "", *words]).encode("utf-8", "surrogatepass")).hexdigest()[:48] if own or words else ""


def _texts_of(record):
    """The `text_key` of each version of a forgotten note. Empty for an entry that a version before 0.6.4 wrote."""
    return {fp["sha256"] for fp in record["fingerprints"] if fp["sha256"].startswith(_WHOLE_TEXT)}


def _print_of_text(key):
    return [{"words": 8, "sha256": key}] if key else []


class _ForgottenNotes:
    """Which notes are a forgotten one: the note itself, wherever it lies now, and each copy with the same text.

    Every other note is another note, also when it shares a sentence. Until 0.6.4 a program judged that by the
    words, in eight different ways, and each took ordinary notes away or left a copy behind.
    """

    def __init__(self, records, is_there):
        """``records``: {path: entry of the list}. ``is_there``: whether the note of an entry still lies at its path."""
        self.files = {record["sha256"] for record in records.values()}
        self.texts = {text for record in records.values() for text in _texts_of(record)}
        gone = [(path, record) for path, record in records.items() if not is_there(path, record.get("same"))]
        self.moments = {moment for _path, record in gone if "same" in record and record["same"]["moment"]
                        for moment in (record["same"]["moment"], _to_the_millisecond(record["same"]["moment"]))}
        # A note that a person wrote, moved with its name and written on: it says half of what only the forgotten one said.
        self.names = {}
        for path, record in gone:
            if "same" in record and not record["same"]["moment"] and record["same"]["says"]:
                self.names.setdefault(PurePosixPath(path).name.casefold(), []).append(set(record["same"]["says"]))
        # A version before 0.6.4 wrote only sentences down. Its note was moved before `learn` could look at it.
        self.older = [_Sentences({(*_print_kind(fp), fp["sha256"]) for fp in record["fingerprints"]}) for _path, record in gone if "same" not in record and not _texts_of(record)]
        self.older_words = {(record["same"]["moment"], record["same"]["words"]) for _path, record in gone if "same" in record and not _texts_of(record)}

    def has(self, path, sha256, text):
        if sha256 in self.files or self.texts and _of_this_text(text_key, sha256, text) in self.texts:
            return True
        if self.moments and _glance(sha256, text)[0] in self.moments:
            return True
        says = self.names.get(PurePosixPath(path).name.casefold(), ())
        if says and not _glance(sha256, text)[0]:
            known = set(_of_this_text(known_by, sha256, text)["says"])
            if any(2 * len(one & known) >= len(one) for one in says):
                return True
        if self.older_words:
            known = _of_this_text(known_by, sha256, text)
            if known["words"] and (known["moment"], known["words"]) in self.older_words:
                return True
        return any(_says_only(text, sentences) for sentences in self.older)


def _says_only(text, sentences):
    """Whether each sentence of the text is one of these. Two words say nothing."""
    said = [words for line, _heads_a_table, _goes_on in _body_lines(text) if not _HEADING.match(line) for words in SENTENCE_END.split(line) if _length(words) > 2]
    return bool(said) and all(sentences.said_in(words) for words in said)


class _Listed:
    """Listed notes, to be found again wherever they lie.

    The same words, saved at the same moment, are the same note or a copy of it. Only of a note that
    lies no more where the list says (`_is_there`) can more have changed: then the moment is enough, and
    for a note that a person wrote, its file name with half of its sentences.
    """

    def __init__(self, notes):
        """``notes``: (path, what it is known by, whether it lies there no more, what `find` gives)."""
        self.words, self.moments, self.names, notes = {}, {}, {}, list(notes)
        for path, known, gone, given in notes:
            for moment in {known["moment"], _to_the_millisecond(known["moment"]) if known["moment"] else ""}:
                if known["words"]:
                    self.words.setdefault((moment, known["words"]), given)
                if gone and moment:
                    self.moments.setdefault(moment, given)
            if gone and not known["moment"] and known["says"]:
                self.names.setdefault(PurePosixPath(path).name.casefold(), []).append((set(known["says"]), given))
        self.saved_at = {moment for moment, _words in self.words} | set(self.moments)
        # A copy has the same words, with some metadata, links and tags around them.
        self.longest = max((known["size"] + 200 for _path, known, _gone, _given in notes if not known["moment"]), default=0)

    def may_hold(self, path, glance):
        """The cheap question first: most notes are known by nothing in a list. See `_glance`."""
        moment, size = glance
        return moment in self.saved_at if moment else size < self.longest or PurePosixPath(path).name.casefold() in self.names

    def find(self, path, known):
        moment = known["moment"]
        found = self.words.get((moment, known["words"]))
        if found or moment:
            return found or self.moments.get(moment)
        return next((given for says, given in self.names.get(PurePosixPath(path).name.casefold(), ())
                     if 2 * len(says.intersection(known["says"])) >= len(says)), None)


_SEEN: dict = {}  # vault: {name of a note: SHA-256}, as `observe_sources` last saw it in this process
_OF_TEXTS: dict = {}  # (function, SHA-256): what the function gives for that text
_GLANCES: dict = {}  # SHA-256: `_glance` at that text


def _glance(sha256, text):
    """The moment of a note, and how many words it has at most."""
    if sha256 not in _GLANCES:
        if len(_GLANCES) >= 50_000:
            _GLANCES.clear()
        _GLANCES[sha256] = _moment(text), len(text.split())
    return _GLANCES[sha256]


def _of_this_text(ask, sha256, text):
    """`known_by` or `text_key` of a text, asked once in a process."""
    key = ask.__name__, sha256
    if key not in _OF_TEXTS:
        if len(_OF_TEXTS) >= 50_000:
            _OF_TEXTS.clear()
        _OF_TEXTS[key] = ask(text)
    return _OF_TEXTS[key]


def notes_seen(vault, notes):
    """What stands in the vault now. The place of a note that was moved is looked up here."""
    _SEEN[str(Path(vault).resolve())] = notes


_LEARNED: set = set()  # the vaults whose older entries were looked at in this process, see `learn`
_PROFILE = "people/self.md"  # no note: nothing but a yes of the person in a terminal changes what it says
_NOWHERE = ".knowledgeos/gone/"  # before the name of a listed note that is not in the vault any more


def _nothing():
    return {"version": 1, "forgotten": {}, "superseded": {}}


def _no_note(path):
    """The profile and its drafts. No correction leads from or to them, and the profile is not forgotten."""
    from knowledgeos.search import is_undecided_draft

    return path.casefold() == _PROFILE or is_undecided_draft(path)


def _with_additions(own, copy):
    """What this computer recorded, and what the copy in the vault withholds beside it.

    The copy can hold what another computer recorded, so it may add. It never takes away
    or changes an entry: anything that writes notes can write it.
    """
    both = {**own, "forgotten": dict(own["forgotten"]), "superseded": dict(own["superseded"])}
    for path, record in copy["forgotten"].items():
        if path.casefold() == _PROFILE:
            continue
        mine = both["forgotten"].setdefault(path, record)
        have = {tuple(sorted(fp.items())) for fp in mine["fingerprints"]}  # a long note has thousands
        added = [fp for fp in record["fingerprints"] if tuple(sorted(fp.items())) not in have]
        if added:  # each computer forgot another version of the note
            both["forgotten"][path] = {**mine, "fingerprints": [*mine["fingerprints"], *added]}
    for path, record in copy["superseded"].items():
        if _no_note(path) or _no_note(record["replacement"]):
            continue
        # A value can change several times. Only an entry that leads back to its own note is refused.
        if current_of(both["superseded"], record["replacement"]) != path:
            both["superseded"].setdefault(path, record)
    return both


class RememberingPolicy:
    """What is withheld from assistants, and the one judge of every text that goes in or out.

    The record is signed and lies outside the vault. A copy lies in the vault, where a
    synced folder brings it to the person's other computer. The record decides. The copy
    may only add to it, and what it adds is never signed here.
    """

    def __init__(self, vault):
        self.vault = Path(vault).absolute()
        self.path = self.vault / ".knowledgeos/remembering-policy.json"
        self._load()

    @property
    def state(self):
        return self._current

    @state.setter
    def state(self, state):
        self._current = state
        self._placed = self._by_text = self._listed = self._gone = self._sentences = None
        self._moved = {}

    @property
    def forgotten_sentences(self):
        """The sentences of everything that was forgotten. Only a save, the record of the chats and `doctor` ask for them."""
        if self._sentences is None:
            self._sentences = _Sentences({(*_print_kind(fp), fp["sha256"]) for record in self.state["forgotten"].values() for fp in record["fingerprints"]})
        return self._sentences

    def _checked(self):
        try:
            plain_vault_path(self.vault, self.path)
            folder = self.path.parent
            if folder.exists() and not folder.is_dir():
                raise ValueError("state parent is not a directory")
            if self.path.exists() and not self.path.is_file():
                raise ValueError("policy state is not a file")
            return self.path
        except (OSError, ValueError):
            raise PolicyError(UNAVAILABLE) from None

    def _state(self, state):
        try:
            if (not isinstance(state, dict) or set(state) != {"version", "forgotten", "superseded"}
                    or type(state["version"]) is not int or state["version"] != 1):
                raise ValueError("policy schema")
            for collection in ("forgotten", "superseded"):
                if not isinstance(state[collection], dict):
                    raise ValueError("policy collection")
                for path, record in state[collection].items():
                    if not _relative(path) or not isinstance(record, dict):
                        raise ValueError("policy source")
                    required = {"sha256", "recorded_at", "fingerprints"} if collection == "forgotten" else {
                        "sha256", "recorded_at", "replacement", "replacement_sha256"}
                    known = ({"same", "replacement_same"} if collection == "superseded" else {"same"}) & set(record)
                    if set(record) - known != required or not _digest(record["sha256"]):
                        raise ValueError("policy record")
                    if not all(_is_known_by(record[key]) for key in known):
                        raise ValueError("policy note")
                    when = record["recorded_at"]
                    if not isinstance(when, str) or datetime.datetime.fromisoformat(when).tzinfo is None:
                        raise ValueError("policy date")
                    if collection == "forgotten":
                        if not isinstance(record["fingerprints"], list):
                            raise ValueError("policy fingerprints")
                        for fp in record["fingerprints"]:
                            _print_kind(fp)
                    elif (not _relative(record["replacement"]) or path == record["replacement"]
                          or not _digest(record["replacement_sha256"])):
                        raise ValueError("policy replacement")
            return state
        except (ValueError, TypeError, KeyError, UnicodeError):
            raise PolicyError(UNAVAILABLE) from None

    def _authority(self):
        return self.record_path(self.vault)

    @staticmethod
    def record_path(vault):
        """Where the signed record of a vault lies, whether it exists or not."""
        from knowledgeos import gate

        vault, home = Path(vault).absolute(), gate._state_home().absolute()
        try:
            home.resolve().relative_to(vault.resolve())
        except ValueError:
            pass
        else:
            raise PolicyError(UNAVAILABLE)
        try:
            return home / "vaults" / gate.vault_key(vault) / "remembering-policy.json"
        except OSError:
            raise PolicyError(UNAVAILABLE) from None

    @staticmethod
    def _read_plain(path):
        from knowledgeos import gate

        return gate.read_plain(path)

    def _key(self, *, create=False):
        from knowledgeos import gate

        override = os.environ.get("KNOWLEDGEOS_GATE_KEY")
        if override:
            return override.encode("utf-8")
        path = gate._key_path()
        raw = self._read_plain(path)
        if raw is None and create:
            path.parent.mkdir(parents=True, exist_ok=True)
            gate._binding_file(path)
            try:
                atomic_create_bytes(path, secrets.token_bytes(32).hex().encode("ascii"), mode=0o600)
            except FileExistsError:
                pass
            raw = self._read_plain(path)
        if raw is None:
            raise PolicyError(UNAVAILABLE)
        text = raw.decode("ascii").strip()
        if len(text) < 32:
            raise PolicyError(UNAVAILABLE)
        try:
            return bytes.fromhex(text)
        except ValueError:
            return text.encode("ascii")

    @staticmethod
    def _mac(key, envelope):
        body = json.dumps({k: v for k, v in envelope.items() if k != "mac"},
                          sort_keys=True, separators=(",", ":")).encode("utf-8")
        return hmac.new(key, b"twinaatma.remembering/v2\0" + body, hashlib.sha256).hexdigest()

    def _open(self, raw, authority):
        """The state of the signed record. A record that this computer did not sign raises."""
        envelope = self._envelope(raw)
        if (envelope["vault_key"] != authority.parent.name
                or not hmac.compare_digest(envelope["mac"], self._mac(self._key(), envelope))):
            raise PolicyError(UNAVAILABLE)
        return envelope["state"]

    def _envelope(self, raw):
        envelope = json.loads(raw.decode("utf-8"), object_pairs_hook=_unique_object)
        if (not isinstance(envelope, dict)
                or set(envelope) != {"version", "policy", "vault_key", "state", "previous_sha256", "mac"}
                or type(envelope["version"]) is not int or envelope["version"] != 2
                or envelope["policy"] != POLICY or not _digest(envelope["mac"])
                or envelope["previous_sha256"] is not None and not _digest(envelope["previous_sha256"])):
            raise PolicyError(UNAVAILABLE)
        self._state(envelope["state"])
        return envelope

    def _load(self):
        """Read the record and the copy. ``trouble`` names what `doctor` has to tell.

        One of the two is enough. Without either, nobody can say what was forgotten, and
        only a vault that holds neither file has forgotten nothing. A record whose signature
        does not hold still withholds what it lists, for that can only add.
        """
        self.trouble, broken = [], (OSError, ValueError, TypeError, KeyError, UnicodeError)
        authority = self._authority()
        self._signed_bytes = own = copy = unverified = None
        self.record_unusable = False
        try:
            self._signed_bytes = self._read_plain(authority)
            if self._signed_bytes is not None:
                own = self._open(self._signed_bytes, authority)
        except broken:
            self.record_unusable = True
            self.trouble.append("record")
            with contextlib.suppress(*broken):
                unverified = self._envelope(self._signed_bytes or b"")["state"]
        try:
            raw = self._read_plain(self._checked())
            if raw is not None and own and raw == self._signed_bytes:
                copy = own  # the same bytes were just read
            elif raw is not None:
                copy = (self._envelope(raw)["state"] if b'"mac"' in raw else
                        self._state(json.loads(raw.decode("utf-8"), object_pairs_hook=_unique_object)))
        except broken:
            self.trouble.append("copy")
        if self.trouble and not (own or copy or unverified):
            raise PolicyError(UNAVAILABLE)
        self.signed = own or _nothing()
        self.state = _with_additions(_with_additions(self.signed, unverified or _nothing()), copy or _nothing())
        self._copy_behind = own is not None and copy != self.state
        # What the copy alone withholds. Another computer wrote it, or something in the vault.
        self.only_in_copy = sum(self.state[part][path] != self.signed[part].get(path)
                                for part in ("forgotten", "superseded") for path in self.state[part])
        if self.only_in_copy and not self.record_unusable:
            self.trouble.append("unsigned")

    @contextlib.contextmanager
    def _locks(self):
        from knowledgeos import gate

        self._checked().parent.mkdir(parents=True, exist_ok=True)
        local = self.path.parent / "remembering-policy.lock"
        plain_vault_path(self.vault, local)
        authority = self._authority()
        authority.parent.mkdir(parents=True, exist_ok=True)
        trusted = authority.with_suffix(".lock")
        gate._binding_file(trusted)
        gate._binding_file(trusted.with_name(trusted.name + ".guard"))
        with file_lock(local, timeout=10), file_lock(trusted, timeout=10):
            yield

    @contextlib.contextmanager
    def lock(self):
        with contextlib.ExitStack() as stack:
            try:
                stack.enter_context(self._locks())
                self._load()
                if self._copy_behind:
                    self._write_copy()
            except PolicyError:
                raise
            except (OSError, ValueError, TimeoutError):
                raise PolicyError(UNAVAILABLE) from None
            yield self

    def bring_copy_up_to_date(self):
        """After a backup was put back, the vault holds an older copy. It has to travel complete."""
        if self._copy_behind:
            with contextlib.suppress(PolicyError), self.lock():  # a vault that nobody may write
                pass

    def _write_copy(self):
        """The signed record again, or a plain list when the copy holds more than the record."""
        same = self.state == self.signed
        atomic_write_bytes(self._checked(), self._signed_bytes if same else
                           json.dumps(self.state, sort_keys=True).encode("utf-8"))
        self._copy_behind = False

    def _publish(self, part, path, record):
        """Sign one more entry. The entries that only the copy holds stay unsigned."""
        self._sign({**self.signed, part: {**self.signed[part], path: record}})

    def _sign(self, signed):
        if self.record_unusable:
            raise PolicyError(UNAVAILABLE)
        try:
            authority = self._authority()
            raw = self._read_plain(self._checked())
            envelope = {"version": 2, "policy": POLICY, "vault_key": authority.parent.name,
                        "state": self._state(signed),
                        "previous_sha256": hashlib.sha256(raw).hexdigest() if raw is not None else None}
            envelope["mac"] = self._mac(self._key(create=self._signed_bytes is None), envelope)
            authenticated = json.dumps(envelope, sort_keys=True).encode("utf-8")
            # Commit restrictions outside the vault before publishing their copy.
            atomic_write_bytes(authority, authenticated)
            self._signed_bytes, self.signed = authenticated, signed
            self.state = _with_additions(signed, self.state)
            self._write_copy()
        except (OSError, ValueError, TypeError, UnicodeError):
            raise PolicyError(UNAVAILABLE) from None

    def text_reason(self, text, metadata=None):
        text = str(text or "")
        if marked_excluded(text, metadata):
            return "explicit_exclusion"
        return self.content_reason(text)

    def content_reason(self, text):
        """Why the words themselves are given to nobody: a clear credential, and nothing else."""
        return "credential_pattern" if holds_credential(str(text or "")) else None

    def withheld_for(self, text, relative, sha256=""):
        """Why a note with this text and this name is given to nobody, or None. A guess is no reason.

        Only its own mark, a clear credential and the wish to forget this very note take a note away. Three releases also
        did it for what looked like a password, and eight for a sentence of a forgotten note, and ordinary notes were gone.
        """
        reason = metadata_reason(text) or self.content_reason(text) or self.content_reason(relative)
        if reason:
            return reason
        return "forgotten" if self._is_forgotten(relative, sha256 or hashlib.sha256(text.encode("utf-8", "surrogatepass")).hexdigest(), text) else None

    def require_text(self, text, metadata=None):
        """Refuse a text that is to be saved."""
        reason = self.text_reason(text, metadata)
        if reason:
            raise PolicyError(WHY_REFUSED.get(reason, EXCLUDED))
        self.refuse_forgotten(text)

    def refuse_forgotten(self, value):
        """Refuse words to be saved that say a forgotten sentence, as long as no note in memory says it.

        The people who were present at a forgotten meeting were present at others too. Nothing is lost here in
        silence: the assistant hears which sentence it is, and saves the rest.
        """
        if isinstance(value, dict):
            value = [*value, *(item for key, item in value.items() if key not in _LABELS)]
        if isinstance(value, (list, tuple)):
            for item in value:
                self.refuse_forgotten(item)
        elif isinstance(value, str) and (said := self._said_nowhere_else(value)):
            sentences = [words for line in value.splitlines() for words in SENTENCE_END.split(line) if re.search(r"\w", words)]
            those = [str(number) for number, words in enumerate(sentences, 1) if said.said_in(words)]
            which = f" It is sentence {' and '.join(those)} of {len(sentences)}: leave that out, and the rest can be saved." if those and len(sentences) > len(those) else ""
            raise PolicyError(WHY_REFUSED["forgotten"] + which)

    def _said_nowhere_else(self, text):
        """The forgotten sentences in the text that no note in memory says, or None."""
        from knowledgeos.indexer import iter_notes

        found = self.forgotten_sentences.said_in(text)
        for path in iter_notes(self.vault) if found else ():
            note = self.read(path)
            if note is not None:
                found -= _Sentences(found).said_in(note, anywhere=True)
                if not found:
                    break
        return _Sentences(found) if found else None

    def _observe_source(self, path, *, historical=True) -> _SourceObservation:
        found = self._read_source(path, historical=historical)
        if not isinstance(found, _AdmittedSource):
            return found
        relative = Path(os.path.abspath(path)).relative_to(self.vault).as_posix()
        reason = self.withheld_for(found.text, relative, found.signature.sha256)
        return _ExcludedSource(reason) if reason else found

    def _read_source(self, path, *, historical=True, errors="strict") -> _SourceObservation:
        """The text of one note as it is on disk. Its words are not judged yet."""
        path = Path(os.path.abspath(Path(path)))
        try:
            relative = path.relative_to(self.vault).as_posix()
        except ValueError:
            return _UnavailableSource("unreadable")
        if relative in self.state["forgotten"]:
            return _ExcludedSource("forgotten")
        listed = self.state["superseded"].get(relative)
        if not historical and listed and self._is_there(relative, listed.get("same")):
            return _ExcludedSource("superseded")  # the cheap question first
        for pause in (0.002, 0.02, 0):
            found = self._look(path)
            if found != "changing":
                break
            time.sleep(pause)
        if isinstance(found, str):
            return _UnavailableSource(found)
        raw, info = found
        signature = _SourceSignature(info.st_size, info.st_mtime_ns, hashlib.sha256(raw).hexdigest())
        try:
            text = raw.decode("utf-8", errors=errors)
        except UnicodeError:
            return _UnavailableSource("not_utf8")
        if not historical and self._correction_of(relative, signature.sha256, text):
            return _ExcludedSource("superseded")
        return _AdmittedSource(text, signature, path.stem)

    @staticmethod
    def _look(path):
        """``(bytes, status)`` of one whole look at a file, or the word that says why there is none."""
        from knowledgeos import gate

        def revision(info):
            return info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns, info.st_nlink

        try:
            expected = path.lstat()
            if not gate.is_plain(expected):
                return "second_name" if expected.st_nlink > 1 else "link"
            descriptor = os.open(path, os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0))
            with os.fdopen(descriptor, "rb") as handle:
                before = os.fstat(handle.fileno())
                if not gate.is_plain(before) or revision(before) != revision(expected):
                    return "changing"
                raw = handle.read()
                after = os.fstat(handle.fileno())
            # The folders are checked after the read, when they can have been swapped for a
            # link. That is enough: the file that was read is the one at this plain path.
            current = gate._binding_file(path)
        except FileNotFoundError:
            return "gone"
        except OSError:
            return "unreadable"
        if (revision(before) != revision(after) or before.st_ctime_ns != after.st_ctime_ns
                or len(raw) != after.st_size or current is None or revision(current) != revision(after)
                or current.st_ctime_ns != expected.st_ctime_ns):
            return "changing"
        return raw, after

    def source(self, path, *, historical=True) -> _AdmittedSource | None:
        """A note that may be given: its text on the disk, the text that is shown, and its digest."""
        observed = self._observe_source(path, historical=historical)
        return observed if isinstance(observed, _AdmittedSource) else None

    def read(self, path, *, historical=True):
        """The text of a note as an assistant gets it. Who writes the note again takes `source(...).text`."""
        found = self.source(path, historical=historical)
        return found.shown if found else None

    def read_by_line(self, path):
        """``(text, lines left out)`` of the profile, or ``(None, 0)`` when nothing of it may be given.

        One line that looks like a key does not take the other rules of the person away.
        Neither does an old sign that is no UTF-8.
        """
        found = self._read_source(path, errors="replace")
        if not isinstance(found, _AdmittedSource) or metadata_reason(found.text):
            return None, 0
        text = self._without_lines(found.text)
        return (None, 0) if text is None else (hide(text), found.text.count("\n") - text.count("\n"))

    def _correction_of(self, relative, sha256, text):
        """The correction of this note, wherever it lies now, or None. See `_Listed`."""
        listed = self.state["superseded"]
        if not listed or relative in listed and self._is_there(relative, listed[relative].get("same")):
            return listed.get(relative)
        if self._by_text is None:
            self._by_text = {record["sha256"]: record for record in listed.values()}
        return self._by_text.get(sha256) or self._found_in(self._listed_notes(), relative, sha256, text)

    def _listed_notes(self):
        if self._listed is None:
            self._listed = _Listed((path, record["same"], not self._is_there(path, record["same"]), record)
                                   for path, record in self.state["superseded"].items() if "same" in record)
        return self._listed

    def _forgotten_notes(self):
        if self._gone is None:
            self._gone = _ForgottenNotes(self.state["forgotten"], self._is_there)
        return self._gone

    def _is_forgotten(self, relative, sha256, text):
        """Whether this is a forgotten note in another place, or a copy of one."""
        return bool(self.state["forgotten"]) and relative.casefold() != _PROFILE and self._forgotten_notes().has(relative, sha256, text)

    def _found_in(self, listed, relative, sha256, text):
        return listed.find(relative, _of_this_text(known_by, sha256, text)) if listed.may_hold(relative, _glance(sha256, text)) else None

    def _is_there(self, relative, known):
        """Whether the listed note still lies at its path. Another one can have its name now, and was saved at another moment."""
        if not known or not known["moment"]:
            return os.path.lexists(self.vault / relative)
        look = self._look(self.vault / relative)
        if isinstance(look, str):
            return look != "gone"
        text = look[0].decode("utf-8", errors="replace")
        # Without any moment it is this note when its metadata was edited, and another one when it has none.
        return _moment(text) in (known["moment"], _to_the_millisecond(known["moment"])) or not _moment(text) and text.startswith("---")

    def _is_changed_there(self, relative, sha256, known):
        """Whether something else than the listed text lies at the path of a note that a person wrote."""
        look = self._look(self.vault / relative) if known and known["says"] and not known["moment"] else "saved"
        if isinstance(look, str) or hashlib.sha256(look[0]).hexdigest() == sha256:
            return False
        says = set(known_by(look[0].decode("utf-8", errors="replace"))["says"])
        return 2 * len(says.intersection(known["says"])) < len(known["says"])

    def learn(self):
        """What a note of the list is known by, for an entry that an older version made without it.

        The note has to lie at its path as it was decided about, so this is done before a person moves it.
        """
        def entry(path, sha256, ask=known_by):
            look = self._look(self.vault / path)
            return None if isinstance(look, str) or hashlib.sha256(look[0]).hexdigest() != sha256 else ask(look[0].decode("utf-8", errors="replace"))

        if self.record_unusable or str(self.vault) in _LEARNED:
            return
        _LEARNED.add(str(self.vault))
        before = self.signed
        signed, learned = {part: dict(self.signed[part]) for part in ("forgotten", "superseded")}, 0
        for path, record in self.signed["forgotten"].items():
            if "same" not in record or not _texts_of(record):
                known, key = entry(path, record["sha256"]), entry(path, record["sha256"], text_key)
                found = {**({"same": known} if known and "same" not in record else {}),
                         **({"fingerprints": [*record["fingerprints"], *_print_of_text(key)]} if key and not _texts_of(record) else {})}
                signed["forgotten"][path], learned = {**record, **found}, learned + len(found)
        for path, record in self.signed["superseded"].items():
            if "same" not in record or "replacement_same" not in record:
                found = {"same": entry(path, record["sha256"]), "replacement_same": entry(record["replacement"], record["replacement_sha256"])}
                found = {key: known for key, known in found.items() if known and key not in record}
                signed["superseded"][path], learned = {**record, **found}, learned + len(found)
        if learned:
            with contextlib.suppress(PolicyError), self.lock():  # a vault that nobody may write
                for part, entries in signed.items():
                    for path, record in entries.items():
                        now = self.signed[part].get(path)
                        if now is not None and now != record and now == before[part].get(path):
                            self.signed[part][path] = record
                self._sign(self.signed)

    @property
    def superseded(self):
        """The corrections by the place where each note lies now, for a question that starts from a name.

        A person tidies: a note of the list can lie elsewhere, and so can the one that replaced it.
        """
        if self._placed is None:
            self._placed = self._places()
        return self._placed

    def _places(self):
        listed = self.state["superseded"]
        placed, seen = dict(listed), _SEEN.get(str(self.vault.resolve()), {})
        if not placed or not seen:
            return placed
        by_text, missing, lasting, self._moved = {}, [], set(), {}
        for name, sha256 in seen.items():
            by_text.setdefault(sha256, []).append(name)
        ends = {}
        for path, record in listed.items():
            for name in by_text.get(record["sha256"], ()):
                placed.setdefault(name, record)
            ends.setdefault(path, (record["sha256"], record.get("same")))
            ends.setdefault(record["replacement"], (record["replacement_sha256"], record.get("replacement_same")))
        for name, (sha256, known) in ends.items():
            there = seen.get(name) == sha256 or self._is_there(name, known)
            if there and (seen.get(name) == sha256 or not self._is_changed_there(name, sha256, known)):
                continue
            self._moved[name] = next((other for other in by_text.get(sha256, ()) if os.path.lexists(self.vault / other)), "")
            if there and not self._moved[name]:
                lasting.add(name)
            if not self._moved[name] and known:
                missing.append((name, known, True, name))
        if missing:
            lost = _Listed(missing)
            for name, sha256 in seen.items():
                if sha256 in _GLANCES and not lost.may_hold(name, _GLANCES[sha256]):
                    continue
                if ("known_by", sha256) not in _OF_TEXTS:
                    look = self._look(self.vault / name)
                    if isinstance(look, str) or hashlib.sha256(look[0]).hexdigest() != sha256:
                        continue
                    _of_this_text(known_by, sha256, look[0].decode("utf-8", errors="replace"))
                found = lost.find(name, _OF_TEXTS["known_by", sha256])
                if found and found != name and not self._moved[found]:
                    self._moved[found] = name
        # Nothing else is that note: it was rewritten where it lies, or it is gone.
        self._moved = {name: now or (name if name in lasting else _NOWHERE + name) for name, now in self._moved.items()}
        for path, record in listed.items():
            if self._moved.get(path, path) != path:
                if os.path.lexists(self.vault / path):
                    del placed[path]  # another note has this name now
                placed.setdefault(self._moved[path], record)
        placed = {name: {**record, "replacement": self._moved.get(record["replacement"], record["replacement"])}
                  for name, record in placed.items()}
        # A copy of the newer note was corrected. What is true of the copy is true of the note.
        waiting = list(placed.values())
        while waiting:
            record = waiting.pop()
            newer, known = record["replacement"], record.get("replacement_same")
            if known and newer not in placed and self._listed_notes().words.get((known["moment"], known["words"])):
                found = self._listed_notes().words[known["moment"], known["words"]]
                if found["replacement"] != record["replacement"]:
                    placed[newer] = {**found, "replacement": self._moved.get(found["replacement"], found["replacement"])}
                    waiting.append(placed[newer])
        return placed

    def taken(self):
        """The names in the lists. A new note under one of them would be hidden, or pass for what
        replaced another, so a name stays taken when its file is gone."""
        listed = self.state["superseded"]
        return {*self.state["forgotten"], *listed, *(record["replacement"] for record in listed.values())}

    def attribution(self, path):
        relative = Path(path).relative_to(self.vault).as_posix()
        record = self.state["superseded"].get(relative)
        if self.state["superseded"]:
            found = self._read_source(path)
            if isinstance(found, _AdmittedSource):
                record = self._correction_of(relative, found.signature.sha256, found.text)
        if record and (not self._is_there(record["replacement"], record.get("replacement_same"))
                       or self._is_changed_there(record["replacement"], record["replacement_sha256"], record.get("replacement_same"))):
            from knowledgeos.indexer import observe_sources

            observe_sources(self.vault)  # a note is asked for by its name without a look at the others
            self._placed = self._places()
            record = {**record, "replacement": self._moved.get(record["replacement"], record["replacement"])}
        if record:
            # A newer note that is private, forgotten or gone is not named.
            replaced = {} if self.read(self.vault / record["replacement"]) is None else {
                "superseded_by": record["replacement"]}
            return {"memory_status": "historical", **replaced, "reviewed_sha256": record["sha256"]}
        return {"memory_status": "current"}

    def admit(self, value, label=False):
        """Refuse a value on its way in. ``label``: it only says where a text belongs or comes from, see `_LABELS`.

        A string that comes in is a whole text: a note to save, a patch, a question. It
        is judged with its own metadata block, and with a marked block that opens on a
        later line, so a private note that is pasted in is not saved as an ordinary one.
        A block that is not read gets its own message, because the text may be ordinary.
        """
        if isinstance(value, str):
            if value in self.state["forgotten"]:
                raise PolicyError(EXCLUDED)
            reason = metadata_reason(value)
            if reason == "not_understood":
                raise PolicyError(UNREAD_BLOCK)
            if reason or holds_marked_block(value):
                raise PolicyError(EXCLUDED)
            self.require(value)
            if not label:
                self.refuse_forgotten(value)
        elif isinstance(value, (list, tuple)):
            for item in value:
                self.admit(item, label)
        elif isinstance(value, dict):
            if metadata_excludes(value):
                raise PolicyError(EXCLUDED)
            for key, item in value.items():
                self.admit(key, label)
                self.admit(item, label or key in _LABELS)
        return value

    def refuse_a_password(self, *texts):
        """For words that are to be stored: they can still be said without the password. See `is_not_saved`."""
        if any(isinstance(text, str) and is_not_saved(text) for text in texts):
            raise PolicyError(WHY_REFUSED["credential_pattern"])
        if any(HIDDEN in str(text) for text in texts):
            raise PolicyError(WHY_REFUSED["hidden"])

    def scrub_record(self, value):
        """The record of the chats without what is excluded. It holds goals and titles that no note holds, so no forgotten sentence stays there."""
        if isinstance(value, str):
            return LEFT_OUT if self.forgotten_sentences.said_in(value) else self.scrub(value)
        if isinstance(value, list):
            return [self.scrub_record(item) for item in value]
        if isinstance(value, dict) and not metadata_excludes(value):
            return {str(self.scrub_record(key)): self.scrub_record(item) for key, item in value.items()}
        return self.scrub(value)

    def scrub(self, value):
        if isinstance(value, str):
            # A string on its way out is a piece of a note: a body, a snippet, a title.
            # Whether the note is private was decided when the whole file was read, from
            # its own metadata block. A body that begins with a YAML example is not a
            # metadata block, so only the content checks apply here. A value on its way
            # in goes through `admit`.
            if value in self.state["forgotten"] or self.content_reason(value):
                return LEFT_OUT
            return value
        if isinstance(value, list):
            return [self.scrub(item) for item in value]
        if isinstance(value, dict):
            if metadata_excludes(value):
                return LEFT_OUT
            return {str(self.scrub(key)): self.scrub(item) for key, item in value.items()}
        return value

    def require(self, value):
        """Refuse a value that holds anything excluded, whole."""
        if self.scrub(value) != value:
            raise PolicyError(WHY_REFUSED.get(self._first_reason(value), EXCLUDED))
        return value

    def _first_reason(self, value):
        """Why the first text in the value that is excluded for its words is."""
        if isinstance(value, dict):
            value = [*value, *value.values()]
        if isinstance(value, (list, tuple)):
            return next(filter(None, map(self._first_reason, value)), None)
        return self.content_reason(value) if isinstance(value, str) else None

    def release(self, value):
        """An answer on its way out, without the rows and lines that hold excluded text.

        One such line refuses nothing else: the answer to a question, a profile and the
        start of a chat hold many things that have nothing to do with it. A single note is
        refused whole, with `require`.
        """
        if isinstance(value, str):
            if value in self.state["forgotten"]:
                return LEFT_OUT
            left = self._without_lines(value)
            return LEFT_OUT if left is None else left
        if isinstance(value, (list, tuple)):
            return [self.release(item) for item in value if not self._row_is_excluded(item)]
        if isinstance(value, dict):
            if metadata_excludes(value):
                return LEFT_OUT
            return {str(key): self.release(item) for key, item in value.items() if self.scrub(str(key)) == str(key)}
        return value

    def _row_is_excluded(self, row):
        """A row stands for one thing. It goes when it is private or names a forgotten note.

        What looks like a credential takes the text away and not the row: a note that was read
        without one is never dropped in silence because its passage reads otherwise.
        """
        if isinstance(row, dict):
            return metadata_excludes(row) or any(
                not isinstance(item, (list, tuple)) and self._row_is_excluded(item) for item in row.values())
        return isinstance(row, str) and row in self.state["forgotten"]

    def _without_lines(self, text):
        """The text without its excluded lines, or ``None`` when that does not make it clean."""
        if not self.content_reason(text):
            return text
        lines = text.splitlines(keepends=True)
        if len(lines) < 2 or "-----BEGIN" in text:  # the lines of a key say nothing by themselves
            return None
        left = "".join(line for line in lines if not self.content_reason(line))
        return None if self.content_reason(left) else left

    def current_connection(self):
        """A disposable relational view of permitted current sources, never cache claims.

        A note that cannot be read, or whose title or tags are excluded, is left out alone.
        """
        import sqlite3
        from knowledgeos.indexer import iter_notes, _process_file, _SCHEMA, _INSERT_NOTE_SQL
        from knowledgeos.links import build_note_lookup

        files = [path for path in iter_notes(self.vault) if self.read(path, historical=False) is not None]
        lookup = build_note_lookup(files, self.vault)
        allowed = {path.relative_to(self.vault).as_posix() for path in files}
        conn = sqlite3.connect(":memory:")
        conn.row_factory = sqlite3.Row
        try:
            for statement in _SCHEMA:
                conn.execute(statement)
            for path in files:
                relative, parsed = _process_file((path, self.vault, lookup, self))
                if isinstance(parsed, Exception) or self.scrub(list(parsed[0])) != list(parsed[0]):
                    continue
                note, links, _fts, _signature = parsed
                conn.execute(_INSERT_NOTE_SQL, note)
                for destination, raw in links:
                    if destination in allowed and not self.text_reason(raw):
                        conn.execute("INSERT INTO links(source,destination,raw_destination) VALUES (?,?,?)",
                                     (relative, destination, raw))
            return conn
        except BaseException:
            conn.close()
            raise

    def _reviewed(self, path, expected):
        if not _digest(expected):
            raise PolicyError("A reviewed source SHA-256 is required; no memory changed.")
        try:
            path = plain_vault_path(self.vault, Path(path))
            relative = path.relative_to(self.vault).as_posix()
            if not _relative(relative) or relative.casefold() == "people/self.md":
                raise ValueError("protected or invalid source")
            raw = self._read_plain(path)
            if raw is None:
                raise OSError("missing reviewed source")
        except (OSError, ValueError):
            raise PolicyError("The reviewed source is unavailable or protected; no memory changed.") from None
        if hashlib.sha256(raw).hexdigest() != expected:
            raise PolicyError("The source changed since review; no memory changed.")
        try:
            return relative, raw.decode("utf-8", errors="strict")
        except UnicodeError:
            raise PolicyError("The reviewed source cannot be read safely; no memory changed.") from None

    def _beside(self, relative, text, own):
        """``(copies, shared, known, its_own)``: the notes with the same text, which other notes say a sentence of it, what
        all other notes are known by, and what only this one says.

        ``shared`` is {sentence: [path]}. No program can tell whether such a note tells the same fact, or only
        names the same people. So it stays, the assistant hears the sentence, and the person decides. Each note
        stands below the sentence that the fewest notes say: that one tells the most.
        """
        from knowledgeos.indexer import iter_notes

        same, copies, known = text_key(text), [], set()
        body = {" ".join(words.split()): prints for words, prints in _sentences(text) if prints and prints <= own}
        heads = ((words, set(_sentence_prints(words))) for words, fewest in _heads(text) if _length(words) >= fewest)
        sentences = {**{" ".join(words.split()): prints for words, prints in heads if prints and prints <= own}, **body}
        asked, says = _Sentences(own), {}
        for path in iter_notes(self.vault):
            other = path.relative_to(self.vault.resolve()).as_posix()
            note = self.source(path) if other != relative else None
            if note is None:
                continue
            if same and other.casefold() != _PROFILE and text_key(note.text) == same:
                copies.append(other)
                continue
            known.update(known_by(note.text)["says"])
            found = asked.said_in(note.text, anywhere=True) | asked.said_in(_name_said(other), anywhere=True)
            if found:
                says[other] = [words for words, prints in sentences.items() if prints & found]
        many = collections.Counter(words for said in says.values() for words in said)
        shared = {}
        for other, said in sorted(says.items()):
            shared.setdefault(min(said, key=lambda words: (many[words], -len(words)), default=""), []).append(other)
        return sorted(copies), dict(sorted(shared.items(), key=lambda row: (many[row[0]], row[0]))), known, "\n".join(words for words in body if words not in many) or text

    def forget(self, path, expected):
        """Forget one note and its copies. ``(answer, its_own)``: the answer names the copies, and which other notes share
        a sentence with it. ``its_own`` is what no other note says, without the title: a note that tells the same in other words is near to
        that, and `Weekly minutes` and the people who were present stand in each note of the series."""
        with self.lock():
            relative, text = self._reviewed(path, expected)
            record = self.signed["forgotten"].get(relative)
            if record is not None:
                if record["sha256"] != expected:
                    raise PolicyError("A different source version was already forgotten; no memory changed.")
                return {}, text
            own = _fingerprints(text, _prints_of_templates(self.vault))
            copies, shared, says, its_own = self._beside(relative, text, own)
            replaced = sorted(old for old, entry in self.superseded.items() if entry["replacement"] == relative and self.source(self.vault / old))
            known, key = known_by(text), text_key(text)
            # A note that a person wrote is known in another folder by its name and by what no other note says.
            known["says"] = [said for said in known["says"] if said not in says]
            self._publish("forgotten", relative, {
                "sha256": expected, "recorded_at": datetime.datetime.now(datetime.timezone.utc).isoformat(),
                "fingerprints": [*({kind: width, "sha256": digest} for kind, width, digest in sorted(own)), *_print_of_text(key)],
                "same": known,
            })
            rows = [{"text": hide(_LIST_SIGNS.sub("", words))[:_LONGEST_LINE], "paths": paths[:_NAMED_NOTES], **({"more": len(paths) - _NAMED_NOTES} if len(paths) > _NAMED_NOTES else {})}
                    for words, paths in shared.items()]
            return {name: found for name, found in (("also_forgotten", copies), ("was_replaced_by_it", replaced[:_NAMED_NOTES]), ("still_says", rows[:_NAMED_LINES]),
                                                    ("still_says_more", sum(map(len, list(shared.values())[_NAMED_LINES:])))) if found}, its_own

    def supersede(self, path, expected, replacement, replacement_expected):
        with self.lock():
            relative, text = self._reviewed(path, expected)
            current, current_text = self._reviewed(replacement, replacement_expected)
            if (relative == current or current in self.state["superseded"] or _no_note(relative) or _no_note(current)
                    or self.read(path, historical=True) is None or self.read(replacement, historical=False) is None):
                raise PolicyError("Correction needs two permitted, distinct reviewed sources; no memory changed.")
            existing = self.signed["superseded"].get(relative)
            if existing is None and relative not in self.state["superseded"]:  # the note was corrected, and moved since
                existing = self._correction_of(relative, expected, text)
            if existing:
                if (existing["sha256"], existing["replacement"], existing["replacement_sha256"]) != (
                        expected, current, replacement_expected):
                    raise PolicyError("This source already has a different correction; no memory changed.")
                return
            self._publish("superseded", relative, {
                "sha256": expected, "replacement": current, "replacement_sha256": replacement_expected,
                "same": known_by(text), "replacement_same": known_by(current_text),
                "recorded_at": datetime.datetime.now(datetime.timezone.utc).isoformat(),
            })


def current_database(db_path, **_options):
    """Report adapter with the existing connection shape and current source authority."""
    from knowledgeos.database import checked_database_path

    checked = checked_database_path(db_path)
    return RememberingPolicy(checked.parent).current_connection()


# What these store is refused when it holds excluded text. A question of any other tool is
# only read: it is answered, and its words are not kept.
SAVES = {"capture", "propose_self_update", "propose_note_update", "reject_self_update", "record_outcome",
         "session_end"}


def policy_boundary(method):
    """Apply the same rule to direct APIs, CLI adapters and protocol callers."""
    signature = inspect.signature(method)

    @functools.wraps(method)
    def guarded(self, *args, **kwargs):
        try:
            policy = RememberingPolicy(self.vault)
            if method.__name__ in SAVES:
                supplied = signature.bind(self, *args, **kwargs).arguments
                policy.require([value for key, value in supplied.items() if key != "self"])
                policy.refuse_forgotten({key: value for key, value in supplied.items() if key != "self"})
                policy.refuse_a_password(*(value for key, value in supplied.items() if key != "self"))
            result = method(self, *args, **kwargs)
            policy = RememberingPolicy(self.vault)
            return policy.require(result) if method.__name__ == "get_note" else policy.release(result)
        except PolicyError as error:
            return refusal(error)
    return guarded
