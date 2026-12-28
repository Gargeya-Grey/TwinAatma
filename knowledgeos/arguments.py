"""The arguments of a tool call, read by the tool's own schema.

A model writes them, so a list arrives where a text belongs, a word where a number
belongs, and `null` where nothing was meant. Every tool gets its arguments through
`read`. A value that has one clear meaning is used in that meaning. Any other value is
refused with the name of the argument, so that nothing is dropped behind an "ok".
"""
from __future__ import annotations

import json
import math
from typing import Any

_YES, _NO = {"true", "yes", "on", "1"}, {"false", "no", "off", "0", ""}
# More than any vault holds, and still a number that a date and a database can take.
_MOST = {"days": 36500}
_MOST_OF_ALL = 10_000_000


class BadArgument(ValueError):
    """One sentence for the assistant that sent it."""


def _text(name: str, value: Any) -> str:
    if isinstance(value, str):
        # A lone half of a sign cannot be written to a file.
        return value.encode("utf-8", errors="replace").decode("utf-8")
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        return str(value)
    raise BadArgument(f"`{name}` must be one text, not {_kind(value)}. Nothing was done.")


def _count(name: str, value: Any, default: int) -> int:
    """How many. A value that is no count of one or more means "as usual"."""
    try:
        number = float(value)
    except (TypeError, ValueError, OverflowError):
        return default
    if isinstance(value, bool) or not math.isfinite(number) or number < 1:
        return default
    return int(min(number, _MOST.get(name, _MOST_OF_ALL)))


def _yes_or_no(name: str, value: Any) -> bool:
    if isinstance(value, bool):
        return value
    word = str(value).strip().lower() if isinstance(value, (str, int)) else None
    if word in _YES or word in _NO:
        return word in _YES
    raise BadArgument(f"`{name}` must be true or false. Nothing was done.")


def _words(name: str, value: Any) -> list[str]:
    if isinstance(value, str):
        try:
            listed = json.loads(value) if value.strip().startswith("[") else None
        except ValueError:
            listed = None
        value = listed if isinstance(listed, list) else value.split(",")
    if not isinstance(value, list):
        raise BadArgument(f"`{name}` must be a list of texts, not {_kind(value)}. Nothing was done.")
    return [word for word in (_text(name, item).strip() for item in value if item is not None) if word]


def _kind(value: Any) -> str:
    return {list: "a list", dict: "an object", bool: "true or false", type(None): "nothing"}.get(type(value), "a number")


def read(schema: dict[str, Any], given: Any, *, strict: bool) -> dict[str, Any]:
    """The arguments in the types of the schema. A `null` counts as not given.

    With ``strict``, for a tool that saves, a name that the tool does not know is refused:
    behind it may stand the text that the person wanted to keep.
    """
    if given is None:
        given = {}
    if not isinstance(given, dict):
        raise BadArgument(f"The arguments must be an object with named values, not {_kind(given)}. Nothing was done.")
    known = schema.get("properties") or {}
    unknown = [str(name) for name in given if name not in known and given[name] is not None]
    if strict and unknown:
        raise BadArgument(f"This tool has no argument `{unknown[0]}`. It takes: {', '.join(known)}. Nothing was done.")
    taken: dict[str, Any] = {name: given[name] for name in given if name not in known}
    for name, rule in known.items():
        value = given.get(name)
        if value is None:
            continue
        kind = rule.get("type")
        if kind == "integer":
            taken[name] = _count(name, value, rule.get("default", 1))
        elif kind == "boolean":
            taken[name] = _yes_or_no(name, value)
        elif kind == "array":
            taken[name] = _words(name, value)
        else:
            taken[name] = _text(name, value)
    return taken
