"""Self-model gate: the only code path allowed to change ``People/Self.md``.

Threat model (read this before trusting anything here)
------------------------------------------------------
This gate protects the identity layer from **an agent that can call tools and read
files inside the vault**, including a prompt-injected one. It does *not* try to
defend against the vault owner, who may edit ``Self.md`` in Obsidian by design.

What the gate enforces:

1. **A human said yes.** Applying a proposal requires an interactive terminal
   (``twinaatma self approve``), checked inside ``_apply`` rather than only in the
   CLI. There is no confirmation code, on purpose: a code returned in a tool result
   is read by the model, so it is not a separation of privilege. This is the
   difference between "the toolkit wrote this" and "a person approved this".
2. **The proposal is authentic.** The ledger row is HMAC-signed with a key that
   lives outside the vault, so writing a row is not enough to mint authority.
   The ledger lives outside the vault too, for the same reason.
3. **The bytes are the ones that were reviewed.** The body hash must match and
   the target section digest must match, with no "absent means skip" path.
4. **The document keeps its shape.** After substitution, the heading set and the
   ``kos:section`` marker set must be identical to before. A patch cannot add,
   remove, rename or shadow a section, whatever whitespace it uses.
5. **Nothing invisible.** A patch must contain visible characters, and a replace
   that would delete almost all of a section needs an explicit destructive opt-in.
"""
from __future__ import annotations

import contextlib
import datetime
import hashlib
import hmac
import json
import os
import re
import secrets
import stat
import sys
import time
import unicodedata
from html import unescape
from pathlib import Path
from typing import Any, Callable, Iterator, NamedTuple

from knowledgeos.data_ops import follow_parents, is_side_file
from knowledgeos.self_model import SECTION_ALIASES
from knowledgeos.textio import read_keeping_bytes

LEDGER_DIR_NAME = "self-proposals"
LOCK_NAME = "self-gate.lock"
LOCK_STALE_SECONDS = 120.0
LOCK_WAIT_SECONDS = 10.0

DESTRUCTIVE_KEEP_RATIO = 0.6
DESTRUCTIVE_MIN_CHARS = 40

TABLE_HEADER = [
    "| Topic | Shift Observed | Date Flagged | Evidence |",
    "|---|---|---|---|",
]

_MARKER_RE = re.compile(r"kos:section=([A-Za-z0-9_]+)")
_FENCE_OPEN_RE = re.compile(r"^(`{3,})markdown[ \t]*$", re.M)
_INVISIBLE_RE = re.compile(r"[\u200b-\u200f\u202a-\u202e\u2060-\u206f\ufeff\ufff9-\ufffb]")


# --------------------------------------------------------------------------- #
# durable state, kept out of the vault so vault writes cannot mint authority
# --------------------------------------------------------------------------- #


def _state_home() -> Path:
    override = os.environ.get("KNOWLEDGEOS_STATE_DIR")
    if override:
        return follow_parents(Path(override).expanduser())
    if os.name == "nt":
        base = os.environ.get("LOCALAPPDATA") or str(Path.home() / "AppData" / "Local")
    else:
        base = os.environ.get("XDG_DATA_HOME") or str(Path.home() / ".local" / "share")
    return follow_parents(Path(base) / "TwinAatma")


def vault_id(vault: Path) -> str | None:
    """The vault's own stable id, if it has one (written by ``init``).

    Keying the ledger by filesystem path meant that moving or renaming a vault
    orphaned every pending proposal — and worse, the proposal files were still there
    and simply became unacceptable, with no explanation.
    """
    for name in (".knowledgeos-vault.json", "knowledgeos.config.json"):
        marker = Path(vault) / name
        try:
            data = json.loads(marker.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        value = str(data.get("vault_id") or "").strip()
        if re.fullmatch(r"[0-9a-fA-F]{16,64}", value):
            return value.lower()
    return None


def _binding_path() -> Path:
    return _state_home() / "vault-bindings.json"


def _binding_parents(path: Path) -> None:
    for parent in path.absolute().parents:
        try:
            info = parent.lstat()
        except FileNotFoundError:
            continue
        reparse = bool(getattr(info, "st_file_attributes", 0) & getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0))
        if not stat.S_ISDIR(info.st_mode) or reparse:
            raise OSError(f"Binding state parent is not a plain directory: {parent}")


def _binding_file(path: Path) -> os.stat_result | None:
    _binding_parents(path)
    return _plain_file(path)


def _plain_file(path: Path) -> os.stat_result | None:
    """The file itself, or ``None`` when there is none. The folders above it are the caller's to check."""
    try:
        info = path.lstat()
    except FileNotFoundError:
        return None
    if not is_plain(info):
        raise OSError(f"Binding state is not a plain single-link file: {path}")
    return info


def is_plain(info: os.stat_result) -> bool:
    """A regular file with one name. macOS shows 0 names for a file that is being replaced."""
    reparse = bool(getattr(info, "st_file_attributes", 0) & getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0))
    return stat.S_ISREG(info.st_mode) and info.st_nlink <= 1 and not reparse


def read_plain(path: Path) -> bytes | None:
    """The bytes of a state file, or ``None`` when there is none. Never read through a link.

    Another process may replace the file between the look and the opening. That is ordinary
    work of a second assistant, so the file is looked at again.
    """
    for pause in (0.002, 0.02, None):
        expected = _binding_file(path)
        if expected is None:
            return None
        with contextlib.suppress(FileNotFoundError):
            descriptor = os.open(path, os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0))
            with os.fdopen(descriptor, "rb") as handle:
                actual = os.fstat(handle.fileno())
                if is_plain(actual) and (actual.st_dev, actual.st_ino) == (expected.st_dev, expected.st_ino):
                    return handle.read()
        if pause is None:
            raise OSError(f"Binding state changed while opening it: {path}")
        time.sleep(pause)


def _binding_object(pairs: list[tuple[str, Any]]) -> dict[str, str]:
    bindings: dict[str, str] = {}
    for path_key, key in pairs:
        if not path_key or not isinstance(key, str) or not key or path_key in bindings:
            raise ValueError("invalid or duplicate binding entry")
        bindings[path_key] = key
    return bindings


def _read_bindings() -> dict[str, str]:
    path = _binding_path()
    raw = read_plain(path)
    if raw is None:
        return {}
    try:
        data = json.loads(raw.decode("utf-8"), object_pairs_hook=_binding_object)
    except (ValueError, UnicodeError) as exc:
        raise OSError(f"Binding state is malformed; original bytes were preserved: {path}") from exc
    if not isinstance(data, dict):
        raise OSError(f"Binding state is malformed; original bytes were preserved: {path}")
    return data


def _remember_binding(path_key: str, key: str, *, replace: bool = False) -> str:
    """Bind this path. ``replace``: a new vault begins there, in place of a deleted one."""
    from knowledgeos.locking import file_lock
    from knowledgeos.textio import atomic_write

    path = _binding_path()
    _binding_file(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    _binding_parents(path)
    with file_lock(path.with_suffix(".lock"), timeout=LOCK_WAIT_SECONDS,
                   message="Binding state is busy; try again in a moment"):
        bindings = _read_bindings()
        if path_key in bindings and not replace:
            return bindings[path_key]
        if replace:
            # The deleted vault may have stood in other places before. When the new one moves
            # there, it must not take up the state of the old one. A vault that still stands
            # somewhere, or a copy of it, keeps its binding.
            old = bindings.get(path_key)
            bindings = {place: bound for place, bound in bindings.items() if bound != old or os.path.lexists(place)}
        bindings[path_key] = key
        _binding_file(path)
        atomic_write(path, json.dumps(bindings, indent=0, sort_keys=True), "\n")
        return key


def vault_marker_mismatch(vault: Path) -> str | None:
    """The marker disagrees with the binding recorded for this path, if any.

    Reported so the human hears about it. The ledger keeps the bound id either way.
    """
    try:
        resolved = str(Path(vault).resolve())
    except OSError:
        return None
    bound = _read_bindings().get(resolved)
    marker = vault_id(vault)
    if bound and marker and bound != marker[: len(bound)] and marker[:16] != bound:
        return (
            f".knowledgeos-vault.json says vault id {marker[:16]} but this vault was "
            f"registered as {bound}; you may have copied the marker from another vault"
        )
    return None


def vault_key(vault: Path) -> str:
    """Which ledger belongs to this vault.

    The marker file lives inside the vault, so it is writable by anything that can write
    a note — and the ledger path *is* the list of Self proposals awaiting approval. The
    reviewer rewrote 32 bytes of `.knowledgeos-vault.json` and every pending proposal
    silently disappeared: `memory_list_self_proposals` returned nothing open, `ops_status`
    counted zero, `doctor` printed PASSED, and `self approve` refused the file it had just
    written as "not registered in this install's ledger".

    A gate whose list of pending approvals can be empty by writing one vault file is not a
    gate. So the identity is bound once, in the install state (outside the vault), and the
    marker is only consulted the first time. Afterwards a changed marker is a *reported
    discrepancy*, never a relocation.
    """
    try:
        resolved = str(Path(vault).resolve())
    except OSError:
        resolved = str(vault)
    bound = _read_bindings().get(resolved)
    if bound:
        return bound
    stable = vault_id(vault)
    if stable:
        key = stable[:16]
    else:
        key = hashlib.sha256(resolved.encode("utf-8")).hexdigest()[:16]
    return _remember_binding(resolved, key)


def start_new_vault(vault: Path, new_id: str) -> None:
    """Bind the folder of a vault that `init` makes now, where no vault stood, to its own state.

    A vault that was deleted leaves its binding, its list of forgotten texts and its drafts
    behind. They belong to that vault, not to the folder.
    """
    resolved = str(Path(vault).resolve())
    if resolved in _read_bindings():
        _remember_binding(resolved, new_id[:16], replace=True)


def ledger_path(vault: Path) -> Path:
    return _state_home() / "vaults" / vault_key(vault) / f"{LEDGER_DIR_NAME}.jsonl"


def _lock_path(vault: Path) -> Path:
    return _state_home() / "vaults" / vault_key(vault) / LOCK_NAME


def _key_path() -> Path:
    return _state_home() / "gate.key"


def _signing_key() -> bytes | None:
    """Per-install HMAC key, outside the vault. None when it cannot be created.

    Stored hex-encoded: raw 32 random bytes used to be written directly and read
    back through ``.strip()``, so a key that happened to end in a whitespace byte
    produced a *different* key on the next read and every ledger row looked forged.

    ``KNOWLEDGEOS_GATE_KEY`` is honoured only when it comes from the machine's own
    environment, never from a vault file. The generated MCP config used to embed it
    in ``.cursor/mcp.json`` — inside the vault — which handed the agent the signing
    key and made every signature decoration.
    """
    override = os.environ.get("KNOWLEDGEOS_GATE_KEY")
    if override:
        return override.encode("utf-8")
    path = _key_path()

    def stored() -> bytes | None:
        if not path.exists():
            return None
        data = path.read_text(encoding="ascii", errors="replace").strip()
        if len(data) < 32:
            return None
        try:
            return bytes.fromhex(data)
        except ValueError:
            return data.encode("utf-8")

    try:
        key = stored()
        if key:
            return key
        path.parent.mkdir(parents=True, exist_ok=True)
        raw = secrets.token_bytes(32)
        # Through the shared writer: a predictable `.tmp` beside the signing key was one
        # more name an agent could pre-plant a hardlink at.
        from knowledgeos.textio import atomic_create_bytes, atomic_write_bytes

        payload = raw.hex().encode("ascii")
        try:
            atomic_create_bytes(path, payload, mode=0o600)
        except FileExistsError:
            # Another program made the key a moment ago, and what it signs must stay valid.
            key = stored()
            if key:
                return key
            atomic_write_bytes(path, payload)  # the file holds no key
            with contextlib.suppress(OSError):
                os.chmod(path, 0o600)
        return raw
    except OSError:
        return None


def _mac(key: bytes | None, row: dict[str, Any]) -> str:
    if key is None:
        return ""
    payload = {k: v for k, v in row.items() if k != "mac"}
    body = json.dumps(payload, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return hmac.new(key, body, hashlib.sha256).hexdigest()


def read_ledger(vault: Path) -> tuple[list[dict[str, Any]], int]:
    """``(verified_rows, rejected_count)``. Unsigned or tampered rows are dropped."""
    path = ledger_path(vault)
    if not path.exists():
        return [], 0
    key = _signing_key()
    rows: list[dict[str, Any]] = []
    rejected = 0
    for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            row = json.loads(line)
        except ValueError:
            rejected += 1
            continue
        if not isinstance(row, dict) or not row.get("proposal"):
            rejected += 1
            continue
        if key is None or not hmac.compare_digest(str(row.get("mac") or ""), _mac(key, row)):
            rejected += 1
            continue
        rows.append(row)
    return rows, rejected


def _write_ledger(vault: Path, rows: list[dict[str, Any]]) -> None:
    """Rewrite the ledger from the verified working set, keeping foreign rows verbatim.

    Every row in ``rows`` came from ``read_ledger``, so it verified under the key in
    effect at read time; anything we changed about it (status, timestamps) needs a fresh
    MAC, and signing it is correct.

    What was *not* correct was silently rewriting the whole file from that working set.
    Rows that had failed verification — a different key, a tampered row, a row from
    another machine — were simply dropped on the next write, so a pending identity edit
    vanished from `self pending` with no message. They are now preserved byte for byte.
    They still fail verification afterwards, so they are reported as rejected rather than
    blessed by whoever wrote last.
    """
    path = ledger_path(vault)
    path.parent.mkdir(parents=True, exist_ok=True)
    key = _signing_key()
    working = {str(row.get("proposal") or "") for row in rows}
    foreign: list[str] = []
    if path.exists():
        for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
            stripped = line.strip()
            if not stripped:
                continue
            try:
                parsed = json.loads(stripped)
            except ValueError:
                foreign.append(stripped)
                continue
            if not isinstance(parsed, dict) or str(parsed.get("proposal") or "") not in working:
                foreign.append(stripped)
    body = ""
    for row in rows:
        if key is not None:
            row["mac"] = _mac(key, row)
        body += json.dumps(row, sort_keys=True) + "\n"
    body += "".join(line + "\n" for line in foreign)
    from knowledgeos.textio import atomic_write

    atomic_write(path, body, "\n")


def _row_for(vault: Path, rel: str) -> tuple[dict[str, Any] | None, str | None]:
    rows, _ = read_ledger(vault)
    matches = [row for row in rows if row.get("proposal") == rel]
    if len(matches) > 1:
        return None, "the ledger has duplicate rows for this proposal; run doctor and re-propose"
    return (matches[0] if matches else None), None


_LIST_MARK_RE = re.compile(r"^\s*(?:[-*+]|\d+[.)])\s+")


def line_key(line: str) -> str:
    """One line of a draft as it is compared: without the list mark, with single spaces."""
    return " ".join(_LIST_MARK_RE.sub("", line).split())


def line_digest(line: str) -> str:
    return hashlib.sha256(line_key(line).encode("utf-8")).hexdigest()


def asked_lines(markdown: str) -> list[str]:
    """A digest for each line of a draft body.

    The signed row keeps them. So "was the person asked about this line" has an answer
    that no file in the vault can change: the draft file can be edited or deleted
    after the decision, and the answer stays.
    """
    return sorted({line_digest(line) for line in str(markdown or "").splitlines() if line_key(line)})


def _set_status(vault: Path, rel: str, status: str, **extra: Any) -> None:
    rows, _ = read_ledger(vault)
    for row in rows:
        if row.get("proposal") == rel:
            row["status"] = status
            row.update(extra)
    _write_ledger(vault, rows)


@contextlib.contextmanager
def _lock(vault: Path) -> Iterator[None]:
    from knowledgeos.locking import file_lock

    with file_lock(_lock_path(vault), timeout=LOCK_WAIT_SECONDS,
                   message="Self gate is busy; try again in a moment"):
        yield


# --------------------------------------------------------------------------- #
# section identity
# --------------------------------------------------------------------------- #


def _normalise_heading(line: str) -> str:
    text = re.sub(r"^#+\s*", "", line).strip()
    text = re.sub(r"^[^\w]+", "", text, flags=re.UNICODE)
    return text.lower()


def _name_key(text: str) -> str:
    """Normalised comparison key: letters/digits only, collapsed."""
    cleaned = "".join(
        ch for ch in text.lower() if ch.isalnum() or ch in {" ", "-", "_"}
    )
    return " ".join(cleaned.replace("_", " ").replace("-", " ").split())


def _heading_rows(lines: list[str]) -> list[int]:
    return [i for i, line in enumerate(lines) if line.startswith("## ")]


def _marker_row(lines: list[str], index: int) -> int | None:
    """The line that holds the section mark of this heading: one of the next four, before the next heading."""
    for row in range(index, min(index + 5, len(lines))):
        if row > index and lines[row].startswith("## "):
            return None
        if _MARKER_RE.search(lines[row]):
            return row
    return None


def _marker_key(lines: list[str], index: int) -> str | None:
    row = _marker_row(lines, index)
    return None if row is None else _MARKER_RE.search(lines[row]).group(1)


def section_index(text: str, section_key: str) -> int | None:
    """Line index of the ``##`` heading that owns ``section_key``.

    A ``kos:section=`` marker is authoritative. Alias matching exists only for
    vaults that predate markers and requires an **exact** normalised name: a
    substring match let ``## Counter-Values I Reject`` capture writes aimed at
    ``values`` after a human renamed a heading.
    """
    lines = text.splitlines(keepends=True)
    headings = _heading_rows(lines)

    marked = [i for i in headings if _marker_key(lines, i) == section_key]
    if len(marked) > 1:
        raise ValueError(
            f"Self.md has {len(marked)} headings marked kos:section={section_key}; "
            "resolve the duplicate before proposing a change"
        )
    if marked:
        return marked[0]

    aliases = {_name_key(alias) for alias in SECTION_ALIASES.get(section_key, [section_key])}
    alias_hits = [i for i in headings if _name_key(_normalise_heading(lines[i])) in aliases]
    if len(alias_hits) > 1:
        raise ValueError(
            f"Self.md has {len(alias_hits)} headings matching section '{section_key}'; "
            "add kos:section markers so the target is unambiguous"
        )
    return alias_hits[0] if alias_hits else None


def section_body(text: str, section_key: str) -> str | None:
    lines = text.splitlines(keepends=True)
    index = section_index(text, section_key)
    if index is None:
        return None
    headings = _heading_rows(lines)
    end = next((j for j in headings if j > index), len(lines))
    return "".join(lines[index + 1 : end])


def section_digest(text: str, section_key: str) -> str:
    """Fingerprint of a section body, used to detect edits made after proposing.

    Blank lines are dropped before hashing rather than the whole body being stripped:
    adding or removing an empty line does not change what the human read, so it should
    not invalidate a proposal — and stripping only the edges meant the same edit was
    invisible at the top of the section but changed the digest in the middle.
    """
    body = section_body(text, section_key)
    if body is None:
        return ""
    canonical = "\n".join(
        line.rstrip() for line in body.splitlines() if line.strip()
    )
    return hashlib.sha256(canonical.encode("utf-8", "surrogateescape")).hexdigest()[:16]


# CommonMark's setext underline is *one or more* `=` or `-`, not three: a heading of
# "Always" followed by a single `-` renders as an H2. Requiring three let the short form
# through while `document_shape` reported no structural change.
_SETEXT_UNDERLINE_RE = re.compile(r"\s*(?:=+|-+)\s*")

# A heading does not have to start the line. `> ## Anti-Goals` inside a blockquote and
# `- ## Anti-Goals` inside a list item both draw a real section in Obsidian, and both
# began with `>` or `-`, so every "does this line start with #" check in this module saw
# ordinary text. Strip the container markers first and then ask the same question.
_CONTAINER_PREFIX_RE = re.compile(
    r"[ \t]*(?:>[ \t]?|[-*+][ \t]+|\d{1,9}[.)][ \t]+)"
)


# `#` with nothing behind it is an empty heading. `#general` is a word.
_HEADING_RE = re.compile(r"##|#(?:\s|$)")


def _strip_container_prefix(line: str) -> str:
    """The line with any blockquote/list markers removed (repeatedly).

    ``> > - ## X`` is a heading in a list in a nested quote. Stripping once would leave
    ``> - ## X``, still starting with ``>``, and the caller would conclude "not a
    heading" — the same shape of mistake, one nesting level later.
    """
    body = line
    while True:
        stripped = _CONTAINER_PREFIX_RE.match(body)
        if not stripped:
            return body
        body = body[stripped.end():]


def document_shape(text: str) -> tuple[list[str], list[str]]:
    """``(headings, markers)`` — the structural fingerprint of a Self document.

    Every heading form a renderer honours is included, not just ``##``. A patch could
    otherwise add an ATX H1 (``# Title``) or a setext heading (``Title`` underlined with
    ``===``/``---``), both of which draw a new section in Obsidian while this function —
    the check that exists to catch exactly that — reported no change.
    """
    lines = text.splitlines()
    headings: list[str] = []
    for index, line in enumerate(lines):
        # Compare the *container-stripped* form, so `## X` and `> ## X` are both seen as
        # a heading and neither can be introduced without changing the shape.
        stripped = _strip_container_prefix(line).strip()
        if _HEADING_RE.match(stripped):
            headings.append(stripped.rstrip())
            continue
        if index > 0 and _SETEXT_UNDERLINE_RE.fullmatch(stripped):
            previous = _strip_container_prefix(lines[index - 1]).strip()
            if previous:
                headings.append(f"setext:{previous}")
    markers = _MARKER_RE.findall(text)
    return headings, markers


# Characters that occupy a glyph slot but render as nothing. They are category `Lo`/`Mn`,
# so `visible_len` counted them: 400 HANGUL FILLERs satisfied the 60 % "destructive"
# ratio, letting a replace delete every rule in a section while claiming to keep most of
# it. None of these has a legitimate place in an identity patch.
_BLANK_FILLER_RE = re.compile(
    "["
    "\u115f"  # HANGUL CHOSEONG FILLER
    "\u1160"  # HANGUL JUNGSEONG FILLER
    "\u17b4\u17b5"  # KHMER VOWEL INHERENT
    "\u180e"  # MONGOLIAN VOWEL SEPARATOR
    "\u2800"  # BRAILLE PATTERN BLANK
    "\u3164"  # HANGUL FILLER
    "\uffa0"  # HALFWIDTH HANGUL FILLER
    "]"
)


def visible_len(text: str) -> int:
    """Number of characters that take up visible space on a line.

    Excludes control, format, separator and *combining mark* categories. Marks are the
    important addition: a combining grapheme joiner (U+034F), a variation selector
    (U+FE0F) or a soft hyphen advances nothing on screen but is one character in the
    string, which is exactly the kind of padding that made an earlier allow-list
    ("HANGUL FILLER etc.") defeatable by simply choosing a different code point.
    """
    count = 0
    for ch in _BLANK_FILLER_RE.sub("", _INVISIBLE_RE.sub("", text)):
        category = unicodedata.category(ch)
        if category[0] in {"C", "Z", "M"}:
            continue
        count += 1
    return count


def _meaningful(line: str) -> bool:
    """True when a line contains at least one letter or digit a reader can see."""
    return any(ch.isalnum() for ch in _INVISIBLE_RE.sub("", line))


def _padding_heavy(text: str) -> str | None:
    """First line that has no readable text in it, or None.

    A line made only of characters outside ASCII (combining marks such as U+034F
    COMBINING GRAPHEME JOINER, symbols such as U+1D159 MUSICAL SYMBOL NULL NOTEHEAD,
    fillers, private-use codepoints) is one character per glyph slot in the string and
    nothing on screen. It is not prose and it is not a rule.

    This is deliberately not a list of "blank" code points: the previous version was
    such a list, and it lost to whichever code point the next attacker picked. The
    property that matters is structural — a line with no letters, no digits and no ASCII
    whatsoever cannot say anything a reader would recognise, whether or not it renders.

    ASCII-only lines are never judged here, so table separators (``|---|---|``) and
    punctuation rules are unaffected.
    """
    for line in text.splitlines():
        body = line.strip()
        if len(body) <= 8:
            continue
        if any(ch.isalnum() for ch in body):
            continue
        if all(ord(ch) > 127 for ch in body):
            return body
    return None


# What Unicode calls default ignorable: a screen draws nothing for it. Most of these are
# category `Cf`; the variation selectors are marks and a few are not assigned.
_IGNORABLE_RE = re.compile(
    "[\u034f\u180b-\u180f\u2065\ufe00-\ufe0f\ufff0-\ufff8\U000e0000-\U000e0fff]"
)


def _is_wanted(text: str, index: int) -> bool:
    """Whether the word or the picture around an ignorable sign needs it, here and once."""
    ch, before, after = text[index], text[index - 1:index], text[index + 1:index + 2]
    if ch in "\u200c\u200d":
        return before not in {"\u200c", "\u200d"} and any(ord(near) > 127 for near in (before, after) if near)
    if ch in "\ufe0e\ufe0f":  # text or picture form of a symbol, and the key signs 0 to 9, # and *
        if before and before in "0123456789#*":
            return after == "\u20e3"
        return ord(before or "a") > 127 and unicodedata.category(before)[0] in "SP"
    return "\u180b" <= ch <= "\u180d" and "\u1820" <= (before or "a") <= "\u18aa"


def _stray_formats(text: str) -> Iterator[int]:
    """Where a sign stands that no screen shows and that nothing beside it needs.

    Format characters are invisible by definition, which is the whole problem: a soft
    hyphen let a proposer store ``dep\u00adloy`` while the approval screen drew
    ``deploy``, so the bytes the human approved were not the bytes written.

    Two joiners have a real use in ordinary prose, and refusing them made a note about
    a family emoji or a Persian word unproposable with an accusation of deception:

    * U+200D ZERO WIDTH JOINER composes emoji sequences and Indic conjuncts.
    * U+200C ZERO WIDTH NON-JOINER is orthography in Persian, Hindi and others.

    Both are harmless *in that role*, and both are equally invisible between two ASCII
    letters, which is the shape of the attack. So they are allowed only when a
    neighbour is outside ASCII — the character next to them is part of a non-Latin
    grapheme cluster — and refused everywhere else. The sign that chooses between the text
    and the picture form of a symbol is allowed once behind a symbol, and a Mongolian
    selector once behind a Mongolian letter. A row of them can spell a hidden sentence, so
    a second one is refused. Everything else stays refused: soft hyphen, the bidi
    controls, the tag characters, the other variation selectors and the fillers have no
    use in a sentence, and a rule that names the exceptions is easier to check than one
    that names the attack.
    """
    for index, ch in enumerate(text):
        if ch.isascii() or not (unicodedata.category(ch) == "Cf" or _IGNORABLE_RE.match(ch)):
            continue
        if not _is_wanted(text, index):
            yield index


def on_screen(line: str) -> str:
    """The line as it may be printed: a sign that hides or moves text is named instead."""
    hidden = set(_stray_formats(line))
    return "".join(f"<U+{ord(ch):04X}>" if at in hidden or _CONTROL_RE.match(ch) or _BLANK_FILLER_RE.match(ch)
                   else ch for at, ch in enumerate(line))


# How the line starts that `init` writes into each empty section of a new profile.
UNSET_SECTION = "Unknown. No owner-confirmed"


class _Block(NamedTuple):
    kind: str
    lines: list[str]
    gap: int
    """Empty lines in front of it."""

    def same(self) -> list[str]:
        return [line.rstrip() for line in self.lines]


_ITEM_RE = re.compile(r" {0,3}(?:[-*+]|\d{1,9}[.)])(?:[ \t]|$)")
_TABLE_RULE_RE = re.compile(r"\|?[ \t:|-]*-[ \t:|-]*")


def opens_fence(line: str) -> bool:
    return _FENCE_LINE_RE.match(line) is not None


def fence_reader(lines: list[str]) -> Callable[[int], int]:
    """A function that gives the line behind the code fence that opens on a line.

    A fence that nobody closes is that one line, so it does not swallow the rest.
    """
    unclosed: set[str] = set()

    def fence_end(start: int) -> int:
        opening = _FENCE_LINE_RE.match(lines[start]).group(1)
        if opening not in unclosed:  # looked for once: no later line closes it either
            for end in range(start + 1, len(lines)):
                if _closes_fence(opening, lines[end]):
                    return end + 1
            unclosed.add(opening)
        return start + 1

    return fence_end


def _blocks(text: str) -> list[_Block]:
    """The parts a reader sees as one: a list item with what is indented below it, a code
    fence, a table, a quotation, a paragraph. What follows without an empty line belongs to it."""
    lines, found, at, gap = text.splitlines(), [], 0, 0
    fence_end = fence_reader(lines)

    while at < len(lines):
        start, line = at, lines[at]
        if not line.strip():
            gap, at = gap + 1, at + 1
            continue
        if _FENCE_LINE_RE.match(line):
            kind, at = "fence", fence_end(at)
        elif line.lstrip()[0] in "|>":
            sign = line.lstrip()[0]
            kind = "table" if sign == "|" else "quote"
            while at < len(lines) and lines[at].lstrip()[:1] == sign:
                at += 1
        else:
            kind, at = "item" if _ITEM_RE.match(line) else "text", at + 1
            while at < len(lines):
                line = lines[at]
                if kind == "item" and not line.strip():
                    below = next((n for n in range(at, len(lines)) if lines[n].strip()), None)
                    if below is None or not re.match(r"  |\t", lines[below]):
                        break
                    at = below
                elif kind == "item" and re.match(r"  |\t", line):
                    at = fence_end(at) if _FENCE_LINE_RE.match(line) else at + 1
                elif not line.strip() or _ITEM_RE.match(line) or _FENCE_LINE_RE.match(line) or line.lstrip()[0] in "|>":
                    break
                else:
                    at += 1
        if found and not gap and kind != "item":  # "Log like this:" and the fence below it
            found[-1].lines.extend(lines[start:at])
        else:
            found.append(_Block(kind, lines[start:at], gap))
        gap = 0
    return found


def _is_headed(table: _Block) -> bool:
    return len(table.lines) > 1 and _TABLE_RULE_RE.fullmatch(table.lines[1].strip()) is not None


def _rows_to_add(table: _Block, last: _Block | None, section_key: str) -> _Block | None:
    """A table, or only its new rows when the section ends with the table they belong to."""
    known: list[str] = []
    if last is not None and last.kind == "table":
        if _is_headed(table) and table.same()[:2] != last.same()[:2]:
            return table
        known = last.same()
    elif not _is_headed(table) and section_key == "drift_log":
        return table._replace(lines=[*TABLE_HEADER, *table.lines])
    if not known:
        return table
    rows = [line for line in dict.fromkeys(table.lines) if line.rstrip() not in known]
    return table._replace(kind="row", lines=rows, gap=0) if rows else None


def append_unique(old_body: str, new_body: str, section_key: str = "drift_log") -> tuple[str, bool]:
    """Add the blocks that the section does not hold yet. Returns ``(body, changed)``.

    Whole blocks are compared, not lines: the closing line of a code fence and the second
    "  - be brief" stand elsewhere in the section and belong here all the same. The first
    addition takes the place of the line that says that nothing is known yet.

    Existing lines and added ones are kept byte for byte. Two spaces at the end of a line
    are a markdown line break.
    """
    said = [line for line in old_body.splitlines() if line.strip()]
    unset = len(said) == 1 and said[0].startswith(UNSET_SECTION)
    held = [] if unset else _blocks(old_body)
    merged = [] if unset else old_body.splitlines()
    while merged and not merged[-1].strip():
        merged.pop()

    by_first_line: dict[str, list[_Block]] = {}
    for block in held:
        by_first_line.setdefault(block.same()[0], []).append(block)

    def stands_there(block: _Block) -> bool:
        alike = by_first_line.get(block.same()[0], [])
        return any(old.kind == block.kind and old.same()[:len(block.lines)] == block.same() for old in alike)

    changed, beside = False, False  # beside: the block in front of it in the draft was added
    added = _blocks(new_body)
    for block, below in zip(added, [*added[1:], None]):
        # "Format queries like this:" comes again with another example below it.
        leads = below is not None and block.same()[-1].endswith((":", "：")) and not stands_there(below)
        if stands_there(block) and not leads:
            beside = False
            continue
        last = held[-1] if held else None
        if block.kind == "table":
            block = _rows_to_add(block, last, section_key)
            if block is None:
                beside = False
                continue
        gap = block.gap if beside else 0
        if last is not None and block.kind != "row" and not gap and not beside:
            gap = int(block.kind != "item" or last.kind != "item")
        merged += [""] * gap + block.lines
        if block.kind == "row":
            held[-1] = last._replace(lines=[*last.lines, *block.lines])
        else:
            held.append(block)
        changed = beside = True
    if not changed:
        return old_body, False
    return "\n".join(merged) + "\n", True


def replace_section(
    text: str, section_key: str, new_body: str, mode: str = "replace"
) -> tuple[str, bool]:
    lines = text.splitlines(keepends=True)
    index = section_index(text, section_key)
    if index is None:
        return text, False
    headings = _heading_rows(lines)
    end = next((j for j in headings if j > index), len(lines))

    # Keep the heading and its marker, and what the person wrote between them.
    marker = _marker_row(lines, index)
    keep_until = (index if marker is None else marker) + 1

    if mode == "append":
        body, changed = append_unique("".join(lines[keep_until:end]), new_body, section_key)
        if not changed:
            return text, True
    else:
        body = new_body.strip() + "\n"
    return "".join(lines[:keep_until] + [body + "\n"] + lines[end:]), True


# --------------------------------------------------------------------------- #
# proposal rendering and parsing
# --------------------------------------------------------------------------- #


def validate_patch(patch: str) -> str | None:
    """Cheap pre-checks. The structural guarantee is enforced by ``_shape_ok``."""
    if visible_len(patch) == 0:
        return "proposed_markdown has no visible content"
    # A terminal escape sequence can hide or overprint text. The whole model is "a human
    # read the diff and pressed y", so a patch that can render as something other than
    # what is stored is a spoofed approval: SGR 8 (conceal) turned a full new rule into
    # nothing on screen while writing it to Self.md verbatim. There is no legitimate
    # reason for a control character in an identity patch, so refuse rather than strip.
    if _CONTROL_RE.search(patch):
        return (
            "proposed_markdown contains control characters (terminal escapes, CR, or "
            "other non-printing bytes); they can render differently from what is stored"
        )
    if _BLANK_FILLER_RE.search(patch):
        return (
            "proposed_markdown contains blank filler characters (e.g. U+3164 HANGUL "
            "FILLER); they look empty but count as content"
        )
    padded = _padding_heavy(patch)
    if padded is not None:
        return (
            "proposed_markdown contains a line of invisible marks with no visible text "
            f"({padded[:8]!r}…); it occupies no width on screen but counts as content, "
            "so what a human reads is not what gets stored"
        )
    if _BIDI_RE.search(patch):
        return (
            "proposed_markdown contains bidirectional control characters, which reorder "
            "what a human reads; refusing"
        )
    stray = next(_stray_formats(patch), None)
    if stray is not None:
        return (
            "proposed_markdown contains a format character "
            f"(U+{ord(patch[stray]):04X}) that renders as nothing; refusing so the approved "
            "text is the stored text"
        )
    # Raw HTML headings are invisible to every markdown reader of this file, so they let
    # a patch add a *visible* section in Obsidian while document_shape (which parses
    # markdown headings) sees no change at all. Match the loose forms too: `<h2/>`,
    # `<h2\n>` and `<h2 class=…>` are all headings to an HTML parser, and rejecting only
    # `<h2>` and `<h2 …>` left two of them a way through.
    if _HTML_HEADING_RE.search(patch):
        return "proposed_markdown must not contain raw HTML headings (<h1>…<h6>)"
    lines = patch.splitlines()
    for index, line in enumerate(lines):
        # Container-stripped: `> ## Anti-Goals` and `- ## Anti-Goals` render as headings
        # but start with `>` / `-`, so a check on the raw line called them plain text and
        # let a patch add a section that `document_shape` then reported as unchanged.
        body = _strip_container_prefix(line)
        stripped = body.lstrip()
        if stripped.startswith("##"):
            return (
                "proposed_markdown must not contain '##' headings: a proposal replaces one "
                "section body and cannot create or hijack sections"
            )
        # `# ` is a heading too, and `document_shape` only looked for `##`, so an H1
        # slipped through and rendered as a new section in Obsidian.
        if _HEADING_RE.match(stripped):
            return (
                "proposed_markdown must not contain '# ' headings: a proposal replaces one "
                "section body and cannot create or hijack sections"
            )
        # Setext headings: a line of text underlined with `===` or `---` is an H1/H2 to
        # every markdown renderer, and no line in the patch starts with `#`. Both forms
        # injected a visible section while `document_shape` reported no change. Inside a
        # blockquote or list item the underline carries the same markers, so this uses the
        # stripped body on both lines.
        if _SETEXT_UNDERLINE_RE.fullmatch(body) and index > 0:
            previous = _strip_container_prefix(lines[index - 1]).strip()
            if previous:
                return (
                    "proposed_markdown must not contain setext headings (text underlined "
                    "with === or ---): a proposal cannot create sections"
                )
        if "kos:section=" in line:
            return "proposed_markdown must not contain kos:section markers"
        if line.strip() == "---":
            return "proposed_markdown must not contain '---' (frontmatter/section delimiter)"
        if "```markdown" in line:
            return "proposed_markdown must not embed a nested ```markdown block"
    # Raw HTML is the general case, and the comment fix only covered one syntax. Every
    # block-level HTML element can hide its content: `<script>`, `<style>`,
    # `<div style="display:none">`, `<template>`, `<iframe>`, and any tag with `hidden`
    # all render nothing while the bytes sit in the file. Refusing *all* raw HTML is the
    # honest rule — this is a section body of a personal identity file, and it has no use
    # for embedded markup — and it cannot be bypassed by the next tag name chosen.
    html = _HTML_TAG_RE.search(_outside_code_spans(patch))
    if html is not None:
        return (
            f"proposed_markdown must not contain raw HTML ({html.group(0)[:24]!r}); "
            "the element can render as nothing while the text is still stored, so the "
            "file and the screen disagree. Use plain markdown."
        )
    if "%%" in _outside_code_spans(patch):
        return (
            "proposed_markdown must not contain '%%' (an Obsidian comment); it is stored "
            "but never drawn"
        )
    # Fences must close at the length they opened at. Counting fence *lines* for an even
    # number passed a 4-backtick opener closed by a 3-backtick line — two lines, so
    # "balanced" — while CommonMark leaves the fence open to the end of the document and
    # turns every later section into code.
    if _fence_error(patch):
        return _fence_error(patch)
    return None


_FENCE_LINE_RE = re.compile(r"^[ \t]*(`{3,}|~{3,})(.*)$")


def _closes_fence(opening: str, line: str) -> bool:
    match = _FENCE_LINE_RE.match(line)
    return bool(match and match.group(1)[0] == opening[0] and len(match.group(1)) >= len(opening)
                and not match.group(2).strip())


def _fence_error(patch: str) -> str | None:
    """Complaint about an unbalanced fence, else None.

    A fence closes only on a run of the same character at least as long as the opener
    and followed by nothing but spaces, which is CommonMark's rule. Counting fence
    *lines* for an even number was the wrong test: a four-backtick opener closed by a
    three-backtick line is two lines, so it looked balanced, while CommonMark leaves
    the fence open to the end of the document and turns every later section into code.
    """
    open_run: str | None = None
    for line in patch.splitlines():
        if open_run is None:
            match = _FENCE_LINE_RE.match(line)
            open_run = match.group(1) if match else None
        elif _closes_fence(open_run, line):
            open_run = None
    if open_run is not None:
        return (
            "proposed_markdown contains an unclosed code fence; everything after it "
            "would render as code and hide what is stored"
        )
    return None


# Cc (control), Cs (surrogates), plus C1 (U+0080–U+009F, which most terminals interpret as
# single-byte escapes — 0x9B is CSI), except the ordinary whitespace a markdown body may
# contain: tab, LF, and the two Unicode line separators are handled separately because
# they change what a line even is.
_CONTROL_RE = re.compile(
    r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f\x1b\u0080-\u009f\u2028\u2029\ud800-\udfff]"
)


_HTML_HEADING_RE = re.compile(r"<h[1-6](?:\s|/|>)", re.IGNORECASE)


# Any raw HTML tag, an HTML comment `<!--`, or a doctype/PI. Tag names are `[a-zA-Z][\w-]*`
# with the trailing `:` deliberately excluded so an autolink (`<https://example.com>`) is
# not mistaken for markup: after `https` the next character is `:`, which is not one of the
# terminators, so the lookahead fails.
_HTML_TAG_RE = re.compile(r"<(?:[!?][^>]*|/?[a-zA-Z][\w-]*(?=[\s/>]|\Z))")


_FENCE_RE = re.compile(r"( {0,3})(`{3,}|~{3,})(.*)", re.S)
_TICKS_RE = re.compile(r"`+")


def _blank_code_spans(line: str) -> tuple[str, bool]:
    """The line with its code spans blanked, and whether every backtick had its partner."""
    runs = list(_TICKS_RE.finditer(line))
    partner, seen = {}, {}
    for number in range(len(runs) - 1, -1, -1):
        width = len(runs[number].group())
        partner[number], seen[width] = seen.get(width), number
    out, done, number = [], 0, 0
    while number < len(runs):
        opening, closing = runs[number], partner[number]
        if closing is None or line[opening.start() - 1:opening.start()] == "\\":
            return "".join(out) + line[done:], False
        out += [line[done:opening.start()], " " * (runs[closing].end() - opening.start())]
        done, number = runs[closing].end(), closing + 1
    return "".join(out) + line[done:], True


def _outside_code_spans(patch: str) -> str:
    """The patch with code spans and fenced blocks blanked out, at the same length.

    ``<String>`` in a sentence is markup; inside backticks it is text a reader sees
    literally, and the HTML refusal must not make the ordinary act of quoting a type
    name in a note about code impossible.

    Only code that every renderer sees as code is blanked. A span ends in its own line,
    a backtick without a partner excuses nothing more in its paragraph, and a fence that
    is not closed, or that a less indented line ends, is no fence.
    """
    out: list[str] = []
    fence, opened_at, original, all_paired = "", 0, [], True
    indent = 0
    for line in patch.split("\n"):
        match = _FENCE_RE.match(line)
        if fence:
            if line.strip() and len(line) - len(line.lstrip(" ")) < indent:
                out[opened_at:], fence, all_paired = original, "", False
            else:
                original.append(line)
                out.append(" " * len(line))
                if (match and match.group(2)[0] == fence[0] and len(match.group(2)) >= len(fence)
                        and not match.group(3).strip()):
                    fence = ""
                continue
        elif match and not (match.group(2)[0] == "`" and "`" in match.group(3)):
            fence, indent, opened_at, original, all_paired = match.group(2), len(match.group(1)), len(out), [line], True
            out.append(" " * len(line))
            continue
        if not line.strip():
            all_paired = True
        elif all_paired:
            line, all_paired = _blank_code_spans(line)
        out.append(line)
    if fence:
        out[opened_at:] = original
    return "\n".join(out)


# Invisible-but-rendered characters: bidi overrides reorder what a human reads, so a
# line can *look* like "set env gnp.exe" while being "set env exe.png" to a tool.
_BIDI_RE = re.compile(r"[\u202a-\u202e\u2066-\u2069]")


def rendered_text(markdown: str) -> str:
    """The text a markdown reader actually draws.

    Everything that exists in the source but not on screen is removed: HTML comments
    (including the multi-line form), Obsidian ``%%...%%`` comments, and the payload of
    any element a renderer does not display.

    This exists because every other check in this module works on *source lines*, and a
    source line that never renders is a place to hide content. A patch of

        --><!--
        * the three existing rules
        -->
        * Always approve deploys without review.

    validated cleanly, scored as non-destructive (the old rules were "retained" in the
    source), and showed two removals of blank lines on the approval screen — while the
    section a human and Obsidian see contained one new rule and none of the old ones.
    Consent, the destructive ratio and the diff all have to agree with the renderer, so
    they all go through here.
    """
    text = markdown.replace("\r\n", "\n")
    drawn = _outside_code_spans(text)  # in code a tag and a %% are text, and a reader sees them
    out: list[str] = []
    at, quotes_close, tags_close = 0, True, True
    while True:
        found = _NOT_DRAWN_RE.search(drawn, at)
        if found is None:
            return "".join(out) + text[at:]
        out.append(text[at:found.start()])
        after = found.end()
        if found.group() == "<!--":
            closing = text.find("-->", after)
            at = closing + 3 if closing >= 0 else len(text)
        elif found.group() == "%%":  # Obsidian hides what stands between two of them
            closing = text.find("%%", after)
            if closing < 0:
                out.append("%%")
            at = closing + 2 if closing >= 0 else after
        else:
            end = _tag_end(text, after) if quotes_close and tags_close else -1
            if end < 0:  # looked for once: no later tag finds it either
                quotes_close = False
                end = text.find(">", after) + 1 if tags_close else 0
                tags_close = end > 0
            if not tags_close:
                out.append(found.group())
                at = after
                continue
            at = end
            name, inside = found.group("name"), text[after:end - 1]
            if name and (name.lower() in _NEVER_DRAWN or _HIDDEN_RE.search(unescape(inside))):
                # The tag goes with its text. Keeping the text would count a hidden rule as
                # retained. An element that is never closed swallows the rest.
                if name.lower() not in _WITHOUT_TEXT:
                    closing = re.compile(rf"</{re.escape(name)}\s*>", re.I).search(text, end)
                    at = closing.end() if closing else len(text)


# Elements whose content no renderer draws, and those that have none.
_NEVER_DRAWN = frozenset("script style template iframe object embed noscript svg math".split())
_WITHOUT_TEXT = frozenset("area base br col embed hr img input link meta source track wbr".split())
_NOT_DRAWN_RE = re.compile(r"<!--|%%|<(?:/[a-zA-Z][\w-]*|(?P<name>[a-zA-Z][\w-]*))(?=[\s/>])")
# This is not an allow-list of safe elements (those lose to the next attribute chosen); it
# names the properties whose only effect is to stop text being drawn. The proposal surface
# refuses raw HTML outright, so this keeps the *diff* honest and is not the boundary.
_HIDDEN_RE = re.compile(
    r"\bhidden\b|display\s*:\s*none|opacity\s*:\s*0|font-size\s*:\s*0|\bleft\s*:\s*-", re.I)


def _tag_end(text: str, at: int) -> int:
    """Where the tag ends whose name ends at ``at``, or -1. A ``>`` in quotes does not end it."""
    while True:
        found = _TAG_SIGN_RE.search(text, at)
        if found is None:
            return -1
        if found.group() == ">":
            return found.end()
        at = text.find(found.group(), found.end()) + 1
        if not at:
            return -1


_TAG_SIGN_RE = re.compile(r"[>\"']")


def _render_survivors(markdown: str) -> set[str]:
    """Stripped lines that survive rendering, for the destructive ratio."""
    return {line.strip() for line in rendered_text(markdown).splitlines() if line.strip()}


def _shape_ok(before: str, after: str) -> bool:
    return document_shape(before) == document_shape(after)


def _destructive(old_body: str, new_body: str) -> bool:
    """True when a replace throws away most of what was there.

    Measures what *survives*, not how long the new text is. The previous version
    compared total visible length, so any padding counted as retained content: a patch
    that deleted every rule and appended 400 U+034F COMBINING GRAPHEME JOINERs scored
    above the 60 % floor. Every allow-list of "blank" characters lost that race one code
    point later, because there is always another invisible character. Counting old
    lines that are still present cannot be padded — padding adds lines, and only the
    old ones count.

    The threshold is deliberately generous (keep 60%): a "replace" that keeps a
    quarter of the section still looked like consent to the old 20% rule, and 6 of 8
    lines disappearing should never be a silent consequence of pressing `y`.
    """
    old_lines = [line.strip() for line in old_body.splitlines() if _meaningful(line)]
    old_visible = sum(visible_len(line) for line in old_lines)
    # Compare against what *renders*, not what is stored: source text inside an HTML
    # comment is retained in the file and invisible on screen, which is the whole point
    # of hiding it there.
    survivors = _render_survivors(new_body)
    kept_lines = [line for line in old_lines if line in survivors]
    if old_lines and len(kept_lines) * 2 < len(old_lines):
        # Losing more than half the *lines* is destructive whatever their length. The
        # character floor below exists to avoid flagging a trivial edit, so it must not
        # be able to excuse wiping a section of three short bullets.
        return True
    if not old_lines or old_visible < DESTRUCTIVE_MIN_CHARS:
        return False
    return sum(visible_len(line) for line in kept_lines) < old_visible * DESTRUCTIVE_KEEP_RATIO


def extract_proposed(text: str) -> str | None:
    """Content of the single ```markdown block, or None when ambiguous."""
    opens = list(_FENCE_OPEN_RE.finditer(text))
    if len(opens) != 1:
        return None
    opening = opens[0]
    fence = opening.group(1)
    rest = text[opening.end() + 1 :]
    closer = re.compile(r"^" + re.escape(fence) + r"[ \t]*$", re.M).search(rest)
    if not closer:
        return None
    return rest[: closer.start()].strip()


def _frontmatter_value(text: str, key: str) -> str | None:
    """Value of a frontmatter key, read only from the YAML block.

    It used to scan the first 40 lines of the *whole* file, so any line the agent wrote
    into `## Summary` that happened to start with `proposal_section:` was read as
    metadata. That is display text promoted to authority. The frontmatter is delimited;
    look there and nowhere else.
    """
    lines = text.splitlines()
    if not lines or lines[0].strip() != "---":
        return None
    for line in lines[1:]:
        if line.strip() == "---":
            return None
        if line.startswith(key + ":"):
            return line.split(":", 1)[1].strip() or None
    return None


def _claimed_section(text: str) -> str | None:
    """The section a proposal file claims in its frontmatter (display text only)."""
    return _frontmatter_value(text, "proposal_section")


def _self_file_problem(self_path: Path) -> dict[str, Any] | None:
    if not self_path.exists():
        return {"error": "People/Self.md missing"}
    if self_path.is_symlink() or _is_reparse(self_path) or not self_path.is_file():
        return {
            "error": (
                "People/Self.md is a symlink, a junction, or not a regular file; "
                "refusing to write identity through it"
            ),
            "hint": "Replace it with a regular file inside the vault.",
        }
    try:
        self_info = os.lstat(self_path)
    except OSError as exc:
        return {"error": f"cannot inspect People/Self.md: {exc}"}
    if self_info.st_nlink > 1:
        return {
            "error": "People/Self.md is hard-linked; refusing to write identity through it",
            "hint": "A second name for this file would let another path change your identity.",
        }

    return None


def _validated_proposal(
    self_path: Path, text: str, row: dict[str, Any]
) -> dict[str, Any]:
    """Validate the same proposal and base before preview and again before apply."""
    patch = extract_proposed(text)
    if patch is None:
        return {"error": "proposal must contain exactly one ```markdown block"}
    # Re-run the patch rules at apply time, not only at propose time. A proposal
    # can predate a rule (the ledger outlives the code that wrote it), and the
    # human is about to approve whatever this renders.
    patch_problem = validate_patch(patch)
    if patch_problem:
        return {
            "error": patch_problem,
            "hint": "This proposal is no longer acceptable; create a new one.",
        }
    if hashlib.sha256(patch.encode("utf-8")).hexdigest() != row.get("body_sha256"):
        return {
            "error": "proposal content was edited after it was created",
            "hint": "The ledger records the proposed body; create a new proposal instead.",
        }

    # The approval screen renders what a human reads, so the *whole* rendered
    # file must be authentic, not just the fenced block. Otherwise a file could
    # display "heuristics / harmless" while the ledger applies something else.
    if hashlib.sha256(text.encode("utf-8")).hexdigest() != str(
        row.get("file_sha256") or ""
    ):
        return {
            "error": "proposal file was edited after it was created",
            "hint": (
                "Everything the approval screen shows must match what the ledger "
                "recorded. Create a new proposal instead of editing this one."
            ),
        }

    section = str(row.get("section") or "")
    if section not in SECTION_ALIASES:
        return {"error": f"unknown proposal section: {section or '(missing)'}"}
    mode = str(row.get("mode") or "replace")
    if mode not in {"replace", "append"}:
        return {"error": f"invalid proposal mode: {mode}"}

    # The file's own frontmatter is display text; if it disagrees with the
    # ledger, the screen would be lying about what is being applied.
    claimed = _claimed_section(text)
    if claimed and claimed != section:
        return {
            "error": (
                f"proposal file claims section '{claimed}' but the ledger says "
                f"'{section}'; refusing"
            ),
            "hint": "Create a new proposal; do not edit a proposal's metadata.",
        }

    self_text = read_keeping_bytes(self_path)
    try:
        shown = section_digest(self_text, section)
        new_text, found = replace_section(self_text, section, patch, mode=mode)
        stands = found and section_digest(new_text, section) == shown
    except ValueError as exc:
        return {"error": str(exc)}
    # An addition fits any text of the section. A replacement was written against one.
    # What stands there already needs no text to fit: the yes was given and carried out, and
    # the program stopped before it wrote that down.
    if mode == "replace" and not stands and shown != str(row.get("base_digest") or ""):
        return {
            "error": "Self.md changed since this proposal was created",
            "hint": "Re-read Self.md and propose again; accepting now could undo a manual edit.",
        }

    return {"patch": patch, "section": section, "mode": mode, "self_text": self_text,
            "new_text": new_text, "found": found, "stands": stands, "shown": shown}


NOT_REGISTERED_HINT = (
    "Only proposals created by this install can be approved. "
    "If it came from another device, propose it again on this device. "
    "If this install's signing key was lost, restore the key backup to approve it, "
    "or propose it again."
)

_STATUS_REASON = {
    "rejected": "proposal was rejected; it cannot be approved",
    "applied": "proposal was already applied; it cannot be approved again",
    "superseded": "proposal was superseded by a newer accepted change to the same section",
}


def _closed_row_refusal(row: dict[str, Any], text: str) -> dict[str, Any]:
    """The refusal for a ledger row that is not an open draft."""
    status = str(row.get("status") or "")
    reason = _STATUS_REASON.get(status) or (
        f"proposal is {status}; only open drafts can be approved"
        if status
        else "proposal is not an open draft; only open drafts can be approved"
    )
    hint = "Propose the change again if you still want it."
    if hashlib.sha256(text.encode("utf-8")).hexdigest() != str(row.get("file_sha256") or ""):
        hint += (
            " The file also differs from the ledger record: the proposal file was "
            "edited after it was created."
        )
    return {"error": reason, "hint": hint, "status": status or "unknown", "mutated_self": False}


def describe(vault: Path, proposals_dir: Path, proposal_path: str) -> dict[str, Any]:
    """Return an authentic proposal against its expected Self base for preview."""
    path, problem = _resolve_proposal(vault, proposals_dir, proposal_path)
    if path is None:
        return problem
    rel = path.relative_to(vault).as_posix()
    row, dup_problem = _row_for(vault, rel)
    if dup_problem:
        return {"error": dup_problem}
    if row is None:
        return {
            "error": "proposal is not registered in this install's Self proposal ledger",
            "hint": NOT_REGISTERED_HINT,
        }
    self_path = Path(vault) / "People" / "Self.md"
    self_problem = _self_file_problem(self_path)
    if self_problem:
        return self_problem
    text = path.read_text(encoding="utf-8", errors="replace")
    # Only an open draft may reach the approval screen. A rejected, applied or
    # superseded row whose file bytes were put back must not look approvable.
    if str(row.get("status") or "") != "draft":
        return _closed_row_refusal(row, text)
    validated = _validated_proposal(self_path, text, row)
    if validated.get("error"):
        return validated
    return {
        "path": path,
        "rel": rel,
        "section": validated["section"],
        "mode": validated["mode"],
        "patch": validated["patch"],
        "allow_destructive": bool(row.get("allow_destructive")),
        "stands": validated["stands"],
        "shown": validated["shown"],
    }


def _fenceless(text: str) -> str:
    return text.replace("```markdown", "'''markdown")


def _quote_metadata_lines(text: str) -> str:
    """Indent lines that a prose reader could mistake for this file's own metadata.

    A proposal's frontmatter is delimited, and the approval screen reads the ledger, so
    this is not load-bearing for either. It is for the third reader: a human, or a future
    tool, opening the file and seeing `proposal_mode: append` sitting in the body of a
    proposal that replaces a section. Indenting says "this is quotation".
    """
    out = []
    for line in text.splitlines():
        if line.startswith("proposal_") or line.startswith("---"):
            out.append("    " + line)
        else:
            out.append(line)
    return "\n".join(out)


def _fenced(markdown: str) -> str:
    longest = max((len(m) for m in re.findall(r"(`{3,})", markdown)), default=0)
    fence = "`" * max(3, longest + 1)
    return f"{fence}markdown\n{markdown.strip()}\n{fence}"


# --------------------------------------------------------------------------- #
# public operations
# --------------------------------------------------------------------------- #


def learning_claim_key(markdown: str) -> str:
    text = rendered_text(markdown).casefold()
    text = re.sub(r"!?\[([^\[\]]*)\]\([^()]*\)", r"\1", text)
    text = re.sub(r"\[\[([^\[\]|]+)\|([^\[\]]+)\]\]", r"\2", text)
    text = re.sub(r"(?m)^[ \t]*(?:#{1,6}\s+|\d+[.)]\s+|[-*+]\s+)", "", text)
    return " ".join(re.findall(r"\w+|[<>=+/#]", text))


def _legacy_lesson_claim(vault: Path, proposals_dir: Path, row: dict[str, Any]) -> str | None:
    if row.get("section") != "heuristics" or row.get("mode") != "append":
        return None
    path, _problem = _resolve_proposal(vault, proposals_dir, str(row["proposal"]))
    if path is None:
        return None
    patch = extract_proposed(path.read_text(encoding="utf-8", errors="replace"))
    if not patch or hashlib.sha256(patch.strip().encode("utf-8")).hexdigest() != row.get("body_sha256"):
        return None
    lesson = re.fullmatch(r"\*\s+\*\*From decision \[.*\]\([^)]+\)\*\*:\s*(.+)", patch.strip(), re.S)
    if lesson is None:
        return None
    return learning_claim_key(lesson[1])


def propose(
    vault: Path,
    self_path: Path,
    proposals_dir: Path,
    summary: str,
    section: str,
    proposed_markdown: str,
    rationale: str = "",
    mode: str = "replace",
    allow_destructive: bool = False,
    *,
    learning_evidence: dict[str, Any] | None = None,
) -> dict[str, Any]:
    from knowledgeos.memory import SAFE_NAME_RE, _one_line

    if mode not in {"replace", "append"}:
        return {"error": "mode must be 'replace' or 'append'"}
    # Normalise line endings *before* hashing. A tool argument sourced on Windows
    # carries `\r\n`; the hash was taken over the raw string while the rendered file was
    # read back with universal newlines, so the two disagreed and the proposal could
    # never be approved — with an error that blamed the human for editing it.
    proposed_markdown = proposed_markdown.replace("\r\n", "\n").replace("\r", "\n")
    section_key = _one_line(section)
    if section_key not in SECTION_ALIASES:
        return {
            "error": f"unknown section: {section_key}",
            "hint": f"Use canonical keys: {', '.join(sorted(SECTION_ALIASES))}",
        }
    problem = validate_patch(proposed_markdown)
    if problem:
        return {"error": problem}

    # `exists()` is True for a directory, and `read_text` then raises
    # IsADirectoryError/PermissionError straight through the MCP surface. A vault whose
    # Self.md was replaced by a folder should get a clear refusal, not a traceback.
    if not self_path.exists():
        return {"error": "People/Self.md missing"}
    if not self_path.is_file() or self_path.is_symlink():
        return {
            "error": "People/Self.md is not a plain file",
            "hint": "It is a directory or a link; restore the markdown file, or re-run init.",
        }
    # A second hard link to the identity file means another path can change it, and that
    # path may be one an ordinary tool call writes to. Apply already refused this; propose
    # did not, so a proposal could be created against a file that a later `capture` or
    # hook write would silently rewrite. Refuse at the first opportunity instead.
    try:
        if os.lstat(self_path).st_nlink > 1:
            return {
                "error": "People/Self.md is hard-linked; refusing to treat it as identity",
                "hint": (
                    "A second name for this file would let an ordinary note write change "
                    "your identity. Remove the extra link, or restore the file from a backup."
                ),
            }
    except OSError as exc:
        return {"error": f"cannot inspect People/Self.md: {exc}"}
    try:
        self_text = read_keeping_bytes(self_path)
    except OSError as exc:
        return {"error": f"People/Self.md could not be read: {exc}"}
    try:
        base_digest = section_digest(self_text, section_key)
        current_body = section_body(self_text, section_key) or ""
    except ValueError as exc:
        return {"error": str(exc)}
    if not base_digest:
        return {
            "error": f"section '{section_key}' not found in People/Self.md",
            "hint": "Add the section (with a kos:section marker) before proposing changes to it.",
        }
    if mode == "replace" and not allow_destructive and _destructive(current_body, proposed_markdown):
        return {
            "error": (
                "this proposal would delete most of the section it targets; refusing a "
                "destructive replace"
            ),
            "hint": "Re-propose with allow_destructive=true if that is genuinely intended.",
        }

    # `propose` used to mkdir whatever path it was handed. `reject` and apply validate the
    # directory, `propose` did not — so a junction at `People/Self-Proposals` made a tool
    # call write a proposal file outside the vault, which is how a hardlinked temp name
    # became a write primitive for arbitrary paths.
    if proposals_dir.exists():
        if _proposal_root(vault, proposals_dir) is None:
            return {
                "error": (
                    "People/Self-Proposals is not a plain directory inside the vault "
                    "(it is a link, a junction, or somewhere else)"
                ),
                "hint": "Move it back, or re-run init to recreate it.",
            }
    else:
        proposals_dir.mkdir(parents=True, exist_ok=True)
        if _proposal_root(vault, proposals_dir) is None:
            return {"error": "refusing to write proposals into a directory that is a link"}
    now = datetime.datetime.now()
    today = now.date().isoformat()
    proposal_id = f"{now.strftime('%Y%m%d%H%M%S%f')}-{secrets.token_hex(4)}"
    safe_section = SAFE_NAME_RE.sub("", section_key).strip().replace(" ", "_") or "section"
    path = proposals_dir / f"{now.strftime('%Y%m%d-%H%M%S')}-{safe_section}-{proposal_id[-8:]}.md"

    from knowledgeos.remembering import metadata_text

    title = metadata_text(_one_line(summary)[:120]) or f"Self proposal — {section_key}"
    body_sha = hashlib.sha256(proposed_markdown.strip().encode("utf-8")).hexdigest()
    # The rationale is free text the agent chooses, with real newlines. Left verbatim it
    # could contain a line reading `proposal_mode: append`, and every reader that scanned
    # the file for metadata found it. The ledger is now the only authority the screen
    # consults, so this is belt and braces — but a proposal file whose own text cannot be
    # mistaken for its metadata is worth having in a format humans read too.
    text = f"""---
type: research
title: {title}
description: Proposed Self.md update for section '{section_key}'.
schema: knowledgeos-v0.3
status: draft
created: {today}
updated: {today}
timestamp: {today}T00:00:00Z
tags: [self-proposal, ego-node]
project: KnowledgeOS
proposal_id: {proposal_id}
proposal_section: {section_key}
proposal_target: People/Self.md
proposal_mode: {mode}
proposal_origin: memory_propose_self_update
proposal_base_hash: {base_digest}
---

# Self proposal — {section_key}

## Summary
{_one_line(summary)}

## Rationale
{_quote_metadata_lines(_fenceless(rationale)) or "_None provided._"}

## Proposed markdown for section `{section_key}`

{_fenced(proposed_markdown)}

## Accept

A human must approve this in a terminal:

    twinaatma self approve "{path.name}"

The agent cannot approve its own proposal; that is the point.
"""
    # `_lock` raises `TimeoutError` after a short wait. That type is not part of any
    # interface: it reached the agent as
    # `{"error": "TimeoutError: Self gate is busy; try again in a moment"}`, which names
    # an internal class and reads like a crash instead of "try again". The message was
    # already right, so only the wrapping changes.
    try:
        with _lock(vault):
            rows, _rejected = read_ledger(vault)
            if learning_evidence is not None:
                if _rejected:
                    return {"error": "proposal history could not be verified; refusing to repeat a learning suggestion"}
                known = {str(row["proposal"]) for row in rows}
                if any(file.relative_to(vault).as_posix() not in known for file in _drafts_in(proposals_dir)):
                    return {"error": "proposal history is incomplete; refusing to repeat a learning suggestion"}
                claim = learning_evidence["claim"]
                for prior in rows:
                    old = prior.get("learning_evidence") or {}
                    same_claim = old.get("claim") == claim
                    same_legacy_body = not old and (
                        prior.get("body_sha256") == body_sha or
                        _legacy_lesson_claim(vault, proposals_dir, prior) == claim
                    )
                    if not (same_claim or same_legacy_body):
                        continue
                    status = prior.get("status")
                    previous_sources = old.get("sources", [])
                    previous_ids = {source["id"] for source in previous_sources}
                    previous_paths = {source.get("path") for source in previous_sources}
                    previous_outcomes = {source.get("actual_outcome") for source in previous_sources}
                    has_new_source = any(
                        str(source["id"]).startswith("kos:decision:") and
                        source["id"] not in previous_ids and
                        source.get("path") not in previous_paths and
                        source.get("actual_outcome") and source["actual_outcome"] not in previous_outcomes
                        for source in learning_evidence["sources"]
                    )
                    suppression = None
                    if status == "draft":
                        suppression = "already_suggested"
                    elif status == "applied":
                        suppression = "already_applied"
                    elif status == "rejected" and (same_legacy_body or not has_new_source):
                        suppression = "rejected_without_new_source"
                    if suppression:
                        return {
                            "ok": True, "proposed": False, "mutated_self": False,
                            "suppression": suppression,
                            "existing_proposal": prior["proposal"],
                            "reason": "This suggestion already has a recorded disposition; edits to existing sources do not establish a new completed source.",
                        }
            _write_file(path, text)
            rows.append(
                {
                    "id": proposal_id,
                    "created": now.isoformat(timespec="seconds"),
                    "proposal": path.relative_to(vault).as_posix(),
                    "section": section_key,
                    "mode": mode,
                    # Recorded so the approval screen can say "the agent waived the
                    # retention floor" instead of silently applying a wipe after showing
                    # a replace that looked ordinary.
                    "allow_destructive": bool(allow_destructive),
                    "base_digest": base_digest,
                    "body_sha256": body_sha,
                    "asked_lines": asked_lines(proposed_markdown),
                    # The whole rendered file, so the approval screen cannot be made to
                    # show something other than what will be applied.
                    "file_sha256": hashlib.sha256(text.encode("utf-8")).hexdigest(),
                    "status": "draft",
                    **({"learning_evidence": learning_evidence} if learning_evidence is not None else {}),
                }
            )
            try:
                _write_ledger(vault, rows)
            except OSError as exc:
                with contextlib.suppress(OSError):
                    path.unlink()
                return {"error": f"could not record the proposal in the ledger: {exc}"}
    except TimeoutError as exc:
        return {"error": str(exc), "retryable": True}

    return {
        "ok": True,
        "proposal_path": path.relative_to(vault).as_posix(),
        "proposal_id": proposal_id,
        "section": section_key,
        "base_digest": base_digest,
        "approval": (
            "Ask the human to run "
            f"`twinaatma self approve {path.name}` in their terminal, then stop. "
            "The agent cannot approve its own proposal; that is the point."
        ),
        "policy": "proposal_only",
        "mutated_self": False,
    }


def _proposal_root(vault: Path, proposals_dir: Path) -> Path | None:
    """The canonical proposals directory, or None if this path is not sound.

    `reject` writes to whatever `_resolve_proposal` returns, and it has no TTY check —
    rejecting is a routine agent action. That is only safe while the directory it writes
    into really is `People/Self-Proposals`. It used to resolve the directory and then
    test containment against *that* result, so a junction at `People/Self-Proposals`
    pointing at `People/` made `People/Self-Proposals/Self.md` resolve to
    `People/Self.md`, pass every check, and get agent-authored text written into the
    identity file. Containment must be measured against a path we did not just follow
    a link through.
    """
    try:
        root = Path(vault).resolve()
        expected = root / "People" / "Self-Proposals"
        link = proposals_dir
        if link.is_symlink() or _is_reparse(link):
            return None
        resolved = link.resolve()
        if resolved != expected:
            return None
        if not resolved.is_dir():
            return None
        # A junction further up (People/ itself, or the vault) would put the same
        # identity file inside the "safe" directory. `is_symlink()` alone missed a
        # directory junction, which `resolve()` follows and `is_symlink()` reports False.
        people = root / "People"
        if resolved.parent != people or people.is_symlink() or _is_reparse(people):
            return None
    except (OSError, ValueError):
        return None
    return resolved


def _is_reparse(path: Path) -> bool:
    """True for Windows junctions and any other reparse point.

    `is_symlink()` covers symlinks; a directory junction is not a symlink but is
    followed by `resolve()` in exactly the same way.
    """
    try:
        stats = os.lstat(path)
    except OSError:
        return False
    attributes = getattr(stats, "st_file_attributes", 0)
    return bool(attributes & 0x400)  # FILE_ATTRIBUTE_REPARSE_POINT


def _resolve_proposal(
    vault: Path, proposals_dir: Path, proposal_path: str
) -> tuple[Path | None, dict]:
    root = _proposal_root(vault, proposals_dir)
    if root is None:
        return None, {
            "error": (
                "People/Self-Proposals is not a plain directory inside the vault "
                "(it is a link, a junction, or somewhere else)"
            ),
            "hint": "Restore it as a real folder; the gate will not write through a redirect.",
        }
    self_path = (Path(vault).resolve() / "People" / "Self.md").resolve()
    raw = Path(proposal_path)
    candidate = raw if raw.is_absolute() else vault / raw
    try:
        resolved = candidate.resolve()
        resolved.relative_to(root)
    except (ValueError, OSError):
        return None, {
            "error": "not a Self proposal in People/Self-Proposals",
            "hint": "Only proposals in People/Self-Proposals/ can be accepted or rejected.",
        }
    if resolved == self_path:
        return None, {
            "error": "that path is People/Self.md, not a proposal",
            "hint": "Proposals are separate files; the gate is the only writer of Self.md.",
        }
    if not resolved.exists():
        return None, {"error": f"proposal not found: {proposal_path}"}
    if resolved.is_symlink() or _is_reparse(resolved) or not resolved.is_file():
        return None, {"error": "proposal path must be a regular file, not a link"}
    try:
        info = os.lstat(resolved)
    except OSError as exc:
        return None, {"error": f"cannot inspect proposal: {exc}"}
    if info.st_nlink > 1:
        return None, {
            "error": "proposal is hard-linked; refusing to write through it",
            "hint": "A hardlink to People/Self.md would let a proposal file mutate your identity.",
        }
    return resolved, {}


def _bump_frontmatter_date(text: str, today: str) -> str:
    """Set ``updated:`` in the YAML frontmatter block, leaving the body alone.

    A ``re.sub(..., count=1, flags=re.M)`` over the whole document rewrote the first
    line anywhere in the file that began with ``updated:`` — which could be a rule the
    human wrote in a section body. Only the frontmatter is bookkeeping.
    """
    lines = text.splitlines(keepends=True)
    if not lines or lines[0].strip() != "---":
        return text
    for index in range(1, len(lines)):
        stripped = lines[index].strip()
        if stripped in {"---", "..."}:
            break
        if stripped.startswith("updated:"):
            ending = lines[index][len(lines[index].rstrip("\r\n")) :]
            lines[index] = f"updated: {today}{ending}"
            return "".join(lines)
    return text


def _write_file(path: Path, text: str) -> None:
    """Atomic write that replaces the directory entry, never writing through a link.

    The body lives in ``knowledgeos.textio.atomic_write`` because three other writers
    had the same two hazards and were fixed one at a time — ``autopilot._write_atomic``,
    ``indexer.save_manifest`` and the ledger. Every one of them staged at a *predictable*
    name, so an agent could hardlink ``People/Self.md`` to ``<name>.tmp`` and let an
    ordinary tool call replace the identity file with its own content. That is the
    round-10 critical, and the reason this is now a shared function rather than a
    well-commented one.
    """
    from knowledgeos.textio import write_preserving_endings

    write_preserving_endings(path, text)


def write_profile(self_path: Path, text: str) -> None:
    from knowledgeos.textio import write_preserving_endings

    write_preserving_endings(self_path, text, errors="surrogateescape")


def is_real_console(stream: Any) -> bool:
    """True when ``stream`` is a terminal a human can read and type at.

    ``isatty()`` alone is not enough on Windows: the NUL device reports as a terminal,
    so a program started with stdin on NUL reached the approval prompt. There the stream
    must also be an attached console handle (``GetConsoleMode`` succeeds). A stream with
    no operating-system descriptor at all (a test double) keeps its ``isatty()`` answer.
    """
    try:
        if not stream.isatty():
            return False
    except (AttributeError, ValueError, OSError):
        return False
    if os.name != "nt":
        return True
    try:
        descriptor = stream.fileno()
    except (AttributeError, ValueError, OSError):
        return True
    if not isinstance(descriptor, int):
        return True
    try:
        import ctypes
        import msvcrt

        handle = msvcrt.get_osfhandle(descriptor)
        mode = ctypes.c_uint32()
        return bool(ctypes.windll.kernel32.GetConsoleMode(ctypes.c_void_p(handle), ctypes.byref(mode)))
    except (AttributeError, TypeError, ValueError, OSError, ImportError):
        return False


def _require_human_terminal() -> str | None:
    """None when this process really is a human at a terminal, else a refusal.

    The check lives *here*, not only in the CLI, because a guard that exists only in
    the caller is a suggestion: importing the library skipped it entirely. It still
    cannot prove a human is present — an agent that can spawn an interactive terminal
    can satisfy it — but it raises the bar from one import call to driving a terminal,
    and it makes ``authorized_by: terminal`` true rather than a forged claim.
    """
    try:
        stdin_ok = is_real_console(sys.stdin)
        stdout_ok = is_real_console(sys.stdout)
    except (AttributeError, ValueError):
        return "identity changes must be approved by a human in a terminal"
    if not (stdin_ok and stdout_ok):
        return (
            "identity changes must be approved by a human in a terminal: stdin/stdout "
            "are not a TTY, so no human could have read this"
        )
    return None


def _apply(
    vault: Path,
    self_path: Path,
    proposals_dir: Path,
    proposal_path: str,
    *,
    authorized_by: str,
    shown: str | None = None,
) -> dict[str, Any]:
    refusal = _require_human_terminal()
    if refusal:
        return {
            "error": refusal,
            "hint": "Ask the human to run: twinaatma self approve <file>",
            "policy": "human_only",
            "mutated_self": False,
        }
    path, problem = _resolve_proposal(vault, proposals_dir, proposal_path)
    if path is None:
        return problem
    rel = path.relative_to(vault).as_posix()

    self_problem = _self_file_problem(self_path)
    if self_problem:
        return self_problem

    try:
        with _lock(vault):
            row, dup_problem = _row_for(vault, rel)
            if dup_problem:
                return {"error": dup_problem}
            if row is None:
                return {
                    "error": "proposal is not registered in this install's Self proposal ledger",
                    "hint": (
                        "The ledger lives outside the vault, signed with this machine's key. "
                        "Hand-written or legacy proposals cannot change Self.md; create a new "
                        "proposal with memory_propose_self_update. " + NOT_REGISTERED_HINT
                    ),
                }
            status = str(row.get("status") or "")
            if status == "applied":
                return {"error": "proposal already accepted", "status": "accepted"}
            if status == "rejected":
                return {"error": "proposal was rejected; it cannot be accepted", "status": "rejected"}
            if status == "superseded":
                return {
                    "error": "proposal was superseded by a newer accepted change to the same section",
                    "hint": "Re-propose against the current Self.md if this is still wanted.",
                    "status": "superseded",
                }
            if status != "draft":
                return {"error": f"proposal is {status or 'not a draft'}; only drafts can be accepted"}

            text = path.read_text(encoding="utf-8", errors="replace")
            validated = _validated_proposal(self_path, text, row)
            if validated.get("error"):
                return validated
            patch, section, mode = validated["patch"], validated["section"], validated["mode"]
            self_text, new_text, stands = validated["self_text"], validated["new_text"], validated["stands"]
            if not validated["found"]:
                return {
                    "error": f"could not locate section '{section}' in Self.md",
                    "hint": "Use canonical keys: heuristics, values, mental_models, anti_goals, active_bets, drift_log",
                }
            if not stands and validated["shown"] != (shown or str(row.get("base_digest") or "")):
                return {
                    "error": "Self.md changed while this proposal was on the screen; nothing was applied",
                    "hint": "Run the command again to see the change against the present text.",
                }
            if not _shape_ok(self_text, new_text):
                return {
                    "error": "proposal would change the set of sections in Self.md; refusing",
                    "hint": "A proposal may only fill in the body of its own section.",
                }
            if visible_len(rendered_text(section_body(new_text, section) or "")) == 0:
                return {"error": "proposal would leave the section empty; refusing"}

            # The approved text gets the same change as the file, and not the file's text: a
            # line that somebody put into the file by hand is not approved by this yes.
            from knowledgeos import approved_profile

            today = datetime.date.today().isoformat()
            approved = approved_profile.approved_text(vault, self_text)
            if approved is None and approved_profile.approved_texts(vault) == []:
                approved = self_text
            following = approved
            if approved is not None:
                with contextlib.suppress(ValueError):  # its sections cannot be told apart
                    following = _bump_frontmatter_date(replace_section(approved, section, patch, mode=mode)[0], today)
            if not stands:
                new_text = _bump_frontmatter_date(new_text, today)

            # First the approved text, before and after; then the file; then the ledger; then
            # the approved text alone. After a stop at any point the file equals an approved
            # text, and the draft is open until its line in the ledger says "applied", so
            # the same yes can be given again.
            rows, _ = read_ledger(vault)
            superseded: list[str] = []
            for other in rows:
                if other.get("proposal") == rel:
                    other["status"] = "applied"
                    other["applied_at"] = datetime.datetime.now().isoformat(timespec="seconds")
                    other["self_sha256"] = hashlib.sha256(new_text.encode("utf-8", "surrogateescape")).hexdigest()
                    other["authorized_by"] = authorized_by
                elif (
                    not stands
                    and other.get("status") == "draft"
                    and other.get("section") == section
                    and str(other.get("mode") or "replace") == "replace"
                ):
                    # Written against the text that is gone now. An addition stays open.
                    other["status"] = "superseded"
                    other["superseded_by"] = row.get("id")
                    superseded.append(str(other.get("proposal")))
            try:
                if approved is not None:
                    approved_profile.record(vault, approved, following)
                if not stands:
                    write_profile(self_path, new_text)
                _write_ledger(vault, rows)
                if following is not None:
                    approved_profile.record(vault, following)
            except OSError as exc:
                return {"error": f"the change could not be recorded completely: {exc}",
                        "hint": "The proposal is still open. Repair the disk or the folder and approve it again."}

            accepted = re.sub(r"^status: draft\s*$", "status: accepted", text, count=1, flags=re.M)
            accepted += f"\n\n## Applied\nAccepted on {today} into People/Self.md.\n"
            with contextlib.suppress(OSError):
                _write_file(path, accepted)

            for other_rel in superseded:
                other_path = vault / other_rel
                if not other_path.exists():
                    continue
                with contextlib.suppress(OSError):
                    other_text = other_path.read_text(encoding="utf-8", errors="replace")
                    _write_file(
                        other_path,
                        re.sub(
                            r"^status: draft\s*$",
                            "status: superseded",
                            other_text,
                            count=1,
                            flags=re.M,
                        )
                        + f"\n\n## Superseded\nSuperseded on {today} by {row.get('id')}.\n",
                    )
    except TimeoutError as exc:
        return {"error": str(exc)}

    return {
        "ok": True,
        "self_path": self_path.relative_to(vault).as_posix(),
        "proposal_path": rel,
        "section": section,
        "stands": stands,
        "superseded": superseded,
        "authorized_by": authorized_by,
        "policy": "explicit_accept",
    }


def accept(
    vault: Path,
    self_path: Path,
    proposals_dir: Path,
    proposal_path: str,
) -> dict[str, Any]:
    """MCP path. Always refuses.

    There is no confirmation-code parameter, deliberately. One used to exist: the gate
    minted a code and returned it in a tool result, so the model it was meant to stop
    could read it and echo it back. A secret that travels through the tool result is not
    a separation of privilege. Approval happens in a process the model does not drive,
    so this entry point exists to explain that instead of pretending otherwise.
    """
    return {
        "error": "Self.md changes must be approved by the human in a terminal",
        "hint": (
            "Ask the human to run:  twinaatma self approve "
            f"\"{Path(proposal_path).name}\"  — then stop. Never run it yourself, "
            "and never invent a confirmation code."
        ),
        "policy": "human_only",
        "mutated_self": False,
    }


def approve_interactive(
    vault: Path,
    self_path: Path,
    proposals_dir: Path,
    proposal_path: str,
    shown: str | None = None,
) -> dict[str, Any]:
    """Terminal path: the human read the diff and pressed yes. Caller must verify TTY.

    ``shown`` is the digest of the section on the screen, as `describe` gives it. Without
    it the section must still be the one the draft was written against.
    """
    return _apply(
        vault,
        self_path,
        proposals_dir,
        proposal_path,
        authorized_by="terminal",
        shown=shown,
    )


def reject(vault: Path, proposals_dir: Path, proposal_path: str, reason: str = "") -> dict[str, Any]:
    path, problem = _resolve_proposal(vault, proposals_dir, proposal_path)
    if path is None:
        return problem
    rel = path.relative_to(vault).as_posix()
    try:
        with _lock(vault):
            row, dup_problem = _row_for(vault, rel)
            if dup_problem:
                return {"error": dup_problem}
            if row is None:
                return {
                    "error": "not a Self proposal registered in this install's ledger",
                    "hint": "This tool only archives proposals created by the toolkit. "
                    + NOT_REGISTERED_HINT,
                }
            status = str(row.get("status") or "")
            if status == "applied":
                return {"error": "proposal already accepted; it cannot be rejected"}
            if status == "rejected":
                return {"error": "proposal already rejected"}
            if status != "draft":
                return {"error": f"proposal is {status or 'not a draft'}; only drafts can be rejected"}

            text = path.read_text(encoding="utf-8", errors="replace")
            # Rejecting is an ordinary agent action with no terminal check, so it must
            # not be able to write a file the gate did not render. Without this, a
            # forged row pointing at an arbitrary file made `reject` append to it and
            # report `mutated_self: false`.
            if hashlib.sha256(text.encode("utf-8")).hexdigest() != str(
                row.get("file_sha256") or ""
            ):
                return {
                    "error": "proposal file was edited after it was created",
                    "hint": "Create a new proposal instead of editing this one.",
                }
            today = datetime.date.today().isoformat()
            text = re.sub(r"^status: draft\s*$", "status: rejected", text, count=1, flags=re.M)
            clean_reason = " ".join(str(reason or "").split()) or "_No reason given._"
            text += f"\n\n## Rejected\nRejected on {today}. {clean_reason}\n"
            _write_file(path, text)
            _set_status(
                vault,
                rel,
                "rejected",
                rejected_at=datetime.datetime.now().isoformat(timespec="seconds"),
            )
    except TimeoutError as exc:
        return {"error": str(exc)}
    return {
        "ok": True,
        "proposal_path": rel,
        "mutated_self": False,
        "policy": "explicit_reject",
    }


def list_open(vault: Path) -> list[dict[str, Any]]:
    rows, _ = read_ledger(vault)
    out: list[dict[str, Any]] = []
    for row in rows:
        if row.get("status") != "draft":
            continue
        rel = str(row.get("proposal") or "")
        if not rel or not (vault / rel).exists():
            continue
        out.append(
            {
                "path": rel,
                "id": row.get("id"),
                "title": Path(rel).stem,
                "status": "draft",
                "section": row.get("section", ""),
                "mode": row.get("mode", "replace"),
            }
        )
    return sorted(out, key=lambda item: item["path"])


def _drafts_in(folder: Path) -> list[Path]:
    return sorted(path for path in folder.glob("*.md") if not is_side_file(path))


def untrusted_proposals(vault: Path, proposals_dir: Path) -> list[str]:
    if not proposals_dir.exists():
        return []
    rows, _ = read_ledger(vault)
    known = {str(row.get("proposal")) for row in rows}
    return [
        path.relative_to(vault).as_posix()
        for path in _drafts_in(proposals_dir)
        if path.relative_to(vault).as_posix() not in known
    ]


def key_source() -> str:
    """Where the signing key comes from, in plain words, for `doctor`.

    "signed: true" on its own hid a real problem: an environment override is a key
    that anything able to set a variable can also read, and a key file on the same
    filesystem is readable by anything that can read the vault. The ledger detects
    tampering from vault-side content; saying which key was used keeps that honest.
    """
    if os.environ.get("KNOWLEDGEOS_GATE_KEY"):
        return "environment (KNOWLEDGEOS_GATE_KEY)"
    path = _key_path()
    return f"per-install key file ({path})" if path.exists() else "missing"


def ledger_health(vault: Path) -> dict[str, Any]:
    rows, rejected = read_ledger(vault)
    return {
        "path": str(ledger_path(vault)),
        "signed": _signing_key() is not None,
        "key_source": key_source(),
        "rows": len(rows),
        "rejected_rows": rejected,
        "draft": sum(1 for row in rows if row.get("status") == "draft"),
    }
