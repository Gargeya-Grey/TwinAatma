"""Shared frontmatter parser for KnowledgeOS (stdlib only).

KnowledgeOS-flavored YAML subset:
- key: value
- key: [a, b]
- key:\\n  - item
- booleans: true/false
- keys are normalized to lowercase
"""
from __future__ import annotations

import json
import re
from typing import Any

FRONTMATTER_RE = re.compile(r"^\ufeff?---\s*\n(.*?)\n---\s*(?:\n|$)", re.S)


_QUOTED = re.compile(r"""(?:"((?:[^"\\]|\\.)*)"|'((?:[^']|'')*)')[ \t]*(?:[ \t]#.*)?\Z""")
_LIST_ITEM = re.compile(r"""[ \t]*("(?:[^"\\]|\\.)*"|'(?:[^']|'')*'|[^,]*)[^,]*(?:,|\Z)""")


def _unquoted(raw: str) -> str | None:
    """The text inside a value that stands in quotes as a whole, else ``None``."""
    found = _QUOTED.match(raw)
    if not found:
        return None
    double, single = found.groups()
    if single is not None:
        return single.replace("''", "'")
    try:
        return json.loads(f'"{double}"')
    except ValueError:
        return double


def _item(raw: str) -> str:
    """One entry of a list. Quotes that do not match are dropped, as they say nothing."""
    text = _unquoted(raw.strip())
    return raw.strip().strip('"').strip("'") if text is None else text


def _parse_scalar(raw: str) -> Any:
    val = raw.strip()
    quoted = _unquoted(val)
    if quoted is not None:
        return quoted
    low = val.lower()
    if low in {"true", "yes", "on"}:
        return True
    if low in {"false", "no", "off"}:
        return False
    if val.startswith("[") and val.endswith("]"):
        return [_item(found[1]) for found in _LIST_ITEM.finditer(val[1:-1]) if found[1].strip()]
    return val


def parse_frontmatter_block(yaml_text: str) -> dict[str, Any]:
    data: dict[str, Any] = {}
    current_key: str | None = None
    for line in yaml_text.splitlines():
        stripped = line.strip()
        if not stripped or stripped.startswith("#"):
            continue
        if stripped.startswith("-") and current_key:
            val = _item(stripped[1:])
            existing = data.get(current_key)
            if isinstance(existing, list):
                existing.append(val)
            elif existing in ("", None):
                data[current_key] = [val]
            else:
                data[current_key] = [existing, val]
            continue
        if ":" in line:
            key, _, rest = line.partition(":")
            key = key.strip().lower()
            data[key] = _parse_scalar(rest)
            current_key = key
    return data


def split_frontmatter(text: str) -> tuple[dict[str, Any], str]:
    """Return (frontmatter_dict, body). Empty dict if no frontmatter.

    Words between two rule lines are part of the body.
    """
    from knowledgeos.remembering import opens_as_prose

    m = FRONTMATTER_RE.match(text)
    if not m or opens_as_prose(m.group(1).splitlines()):
        return {}, text
    fm = parse_frontmatter_block(m.group(1))
    body = text[m.end() :]
    return fm, body


def parse_frontmatter(text: str) -> dict[str, Any]:
    """Parse YAML frontmatter from a markdown note. Keys are lowercased."""
    fm, _ = split_frontmatter(text)
    return fm
