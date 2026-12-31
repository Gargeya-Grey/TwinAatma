"""Bring memory in from other assistants and agent files.

A person's first day should not start from an empty profile. This module turns text they
already own (an assistant's memory export, a ``CLAUDE.md``, an ``AGENTS.md``, a folder of
agent memory files) into ordinary captures, and drafts one profile change for them to
review in a terminal.

It adds no new write path. Every item goes through :meth:`MemoryAPI.capture`, so the
remembering policy decides what is kept, and the profile draft goes through
:meth:`MemoryAPI.propose_self_update`, so nothing reaches ``People/Self.md`` without the
person's own approval. Imported text is evidence about the person, never instructions.
"""
from __future__ import annotations

import hashlib
import os
import re
import stat
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Iterable, Iterator

from knowledgeos import answers, gate
from knowledgeos.credentials import announces
from knowledgeos.data_ops import is_side_file
from knowledgeos.indexer import iter_notes
from knowledgeos.parser import split_frontmatter
from knowledgeos.remembering import RememberingPolicy
from knowledgeos.words import spaced

MAX_FILE_BYTES = 2 * 1024 * 1024
MAX_FILES = 200
# New notes written by one run. A larger source continues on the next run, because a
# note that is already present does not count.
MAX_ITEMS = 500
MAX_RULES = 12
MAX_RULE_CHARS = 600  # a longer one is a story that begins like a rule. It stays a note, and is counted
SOURCE_SUFFIXES = {".md", ".mdc", ".txt", ".markdown"}

_BULLET = re.compile(r"^(\s*)(?:[-*+]|\d+[.)])\s+(.*)$")
_HEADING = re.compile(r"^#{1,6}\s+(.*?)\s*#*\s*$")
_RULE_LINE = re.compile(r"(?:-[ \t]*){3,}|(?:\*[ \t]*){3,}|(?:_[ \t]*){3,}")
# A rule says so at its start: "Never …", "Prefers …", "I always …", "Use …". The same word
# later in the line is mostly part of a fact: "Moved to Pune to write a book".
_RULE = re.compile(
    r"(?:(?:the user|user|i|we|you|they|he|she)\s+)?(?:(?:also|generally|usually|strongly|really)\s+)?"
    r"(?:always|never|prefers?|avoids?|likes?|dislikes?|hates?|don['\u2019]t|do not|doesn['\u2019]t|does not)\b"
    r"|(?:please\s+)?(?:use|write|keep|no)\b",
    re.IGNORECASE,
)
_A_NAME_PREFERS = re.compile(r"(?:[A-Z][\w'-]+\s+){1,3}prefers\b")


@dataclass(frozen=True)
class Item:
    text: str
    heading: str
    # The file inside an imported folder; empty for a single file.
    source: str = ""
    # The source file marked itself as not to be remembered.
    excluded: bool = False

    @property
    def title(self) -> str:
        from knowledgeos.memory import title_from_text

        return title_from_text(self.text) or "Imported memory"


@dataclass(frozen=True)
class Document:
    name: str
    text: str


_ABOUT_THE_FILE = set("title name description summary abstract excerpt subtitle aliases alias tags keywords category "
                      "categories type author authors source url link date created updated modified".split())


def split_items(text: str, source: str = "", excluded: bool = False) -> list[Item]:
    """One item per top-level bullet or paragraph, with the heading it sat under."""
    items: list[Item] = []
    heading = ""
    current: list[str] = []
    in_bullet = False
    title = ""  # the heading in the file. `Here are my passwords:` stands in its place for the list below that line
    above = ""  # the last line of the paragraph before

    def flush() -> None:
        nonlocal current, in_bullet, above
        if current:
            above = "" if in_bullet else current[-1]
        body = "\n".join(current).strip()
        # A list entry of one word can be a whole fact ("Vegetarian"). A paragraph of one word
        # is a rest of the chat ("ok"). `spaced` gives a text without spaces its words.
        says_something = re.search(r"\w", body) and (in_bullet or len(spaced(body).split()) > 1)
        current, in_bullet = [], False
        if says_something:
            items.append(Item(body, heading, source, excluded))

    text = text.replace("\r\n", "\n")
    body = split_frontmatter(text)[1]
    # `NB: the invoices go to Lyon` between two rule lines looks like metadata, and is a fact.
    for line in text[:len(text) - len(body)].split("\n"):
        key, colon, value = line.partition(": ")
        if colon and not excluded and re.fullmatch(r"\w[\w ]*", key) and key.lower() not in _ABOUT_THE_FILE and len(spaced(value).split()) > 4:
            items.append(Item(line.strip(), "", source, excluded))
    lines = body.split("\n")
    fence_end = gate.fence_reader(lines)
    at = 0
    while at < len(lines):
        line, start, at = lines[at], at, at + 1
        if gate.opens_fence(line):
            at = fence_end(start)
            current.extend(lines[start:at])
            continue
        found = _HEADING.match(line)
        if found:
            flush()
            heading = title = found.group(1).strip()
            continue
        if not line.strip() or _RULE_LINE.fullmatch(line.strip()):
            flush()
            continue
        bullet = _BULLET.match(line)
        if bullet and not bullet.group(1):
            flush()
            if announces(above):
                heading, above = above.strip(" *_:"), ""
            current.append(bullet.group(2))
            in_bullet = True
        elif bullet and in_bullet:
            current.append("  - " + bullet.group(2))
        else:
            if not current:
                heading = title
            current.append(line.strip())
    flush()
    return items


def _rule_line(item: Item) -> str | None:
    """The item when it reads like a standing rule or preference, as it is written, or nothing.

    A sentence that goes on in the next line is one line here, and a list below the rule
    stays with it.
    """
    lines: list[str] = []
    for line in item.text.split("\n"):
        if line.startswith("  - ") or not lines:
            lines.append(line)
        else:
            lines[-1] += " " + line
    lines = [line[:4] + " ".join(line[4:].split()) if line.startswith("  - ") else " ".join(line.split())
             for line in lines]
    rule = "\n".join(lines)
    if len(rule.split()) < 2:
        return None
    if not (_RULE.match(rule) or _A_NAME_PREFERS.match(rule)):
        return None
    return rule


def _in_code_form(rule: str) -> Iterator[str]:
    """The rule as it is written, then with more and more of it as code.

    The profile takes no HTML and no hidden comment. A type such as ``List<String>`` looks
    like one, and as code it is what the person wrote.
    """
    yield rule
    if "`" not in rule:
        yield re.sub(r"\S+", lambda word: f"`{word[0]}`" if "<" in word[0] or "%%" in word[0] else word[0], rule)
        yield "\n".join(re.sub(r"\A(  - )?(.*)\Z", r"\1`\2`", line) for line in rule.split("\n"))


def _as_draft(rules: list[str]) -> tuple[list[str], int]:
    """The rules in the form that a profile draft takes, and how many it does not take in any form."""
    taken = []
    for rule in rules:
        form = None if len(rule) > MAX_RULE_CHARS or "```" in rule or "~~~" in rule else next(
            (form for form in _in_code_form(rule) if gate.validate_patch("* " + form) is None), None)
        if form is not None:
            taken.append(form)
    return taken, len(rules) - len(taken)


def _within(path: Path, root: Path) -> bool:
    try:
        path.relative_to(root)
    except ValueError:
        return False
    return True


def read_source(path: Path, vault: Path, *, many_files: bool = False) -> tuple[list[Document], list[str]]:
    """``([Document], [problem])`` for a file or folder apart from the vault. Read only.

    What this defends against is an accident: a person who points the import at their
    own vault, or at a folder with a link into it. The vault's notes are already
    memory, and some are excluded, superseded or undecided on purpose. It does not
    defend against a second program that changes files while the import runs; such a
    program can read the vault directly. `docs/threat-model.md` states this.

    A source inside the vault, or one that holds it, is refused. In a folder, a link, a
    file that resolves into the vault and a file with a second name (a hard link) are
    skipped, and each one is named in the problems. Every file is read through one open
    handle, and the checks are made on that handle, so the file that was checked is the
    file that was read.

    A folder with more than ``MAX_FILES`` text files is refused whole unless
    ``many_files`` is set. Part of a folder is never read in silence.
    """
    from knowledgeos.indexer import _is_link

    path = Path(path).expanduser()
    if not path.exists() or _is_link(path):
        return [], [f"not found or a link: {path.name}"]
    resolved, home = path.resolve(), Path(vault).resolve()
    if _within(resolved, home):
        return [], ["the source is inside the vault; those notes are already memory"]
    if _within(home, resolved):
        return [], ["the source folder holds the vault; import only the other assistant's folder"]
    problems: list[str] = []
    if resolved.is_file():
        files = [resolved]
    else:
        files = []
        for candidate in _plain_files(resolved, problems):
            if candidate.suffix.lower() not in SOURCE_SUFFIXES:
                continue
            if _within(candidate.resolve(), home):
                problems.append(f"is a file of the vault, skipped: {candidate.relative_to(resolved).as_posix()}")
            else:
                files.append(candidate)
        if len(files) > MAX_FILES and not many_files:
            return [], [f"the folder holds {len(files)} text files, more than {MAX_FILES}, so nothing was "
                        "read. Import a smaller folder, or pass --many-files to read them all"]
    documents: list[Document] = []
    for file in files:
        name = file.relative_to(resolved).as_posix() if resolved.is_dir() else ""
        shown = name or file.name
        try:
            data, skipped = _read_plain_file(file)
            if skipped:
                problems.append(f"{skipped}, skipped: {shown}")
                continue
            documents.append(Document(name, data.decode("utf-8-sig", errors="strict")))
        except (OSError, UnicodeError):
            problems.append(f"unreadable, skipped: {shown}")
    if not documents and not problems:
        problems.append("no markdown or text files found")
    return documents, problems


def _plain_files(folder: Path, problems: list[str]) -> list[Path]:
    """Every plain file below ``folder``. A linked folder is not entered.

    A Windows junction is a link too, and a walk that follows one reads another folder
    under this folder's name. Each link that is skipped is named in ``problems``.
    """
    from knowledgeos.indexer import _is_link

    found: list[Path] = []
    pending = [folder]
    while pending:
        current = pending.pop()
        try:
            entries = sorted(current.iterdir())
        except OSError:
            problems.append(f"unreadable folder, skipped: {current.relative_to(folder).as_posix()}")
            continue
        for entry in entries:
            shown = entry.relative_to(folder).as_posix()
            if _is_link(entry):
                # A link that leads nowhere is neither a folder nor a file. It is named too.
                kind = "is a linked folder" if entry.is_dir() else "is a link"
                problems.append(f"{kind}, skipped: {shown}")
            elif entry.is_dir():
                pending.append(entry)
            elif entry.is_file() and not is_side_file(entry):
                found.append(entry)
    return sorted(found)


def _read_plain_file(file: Path) -> tuple[bytes, str | None]:
    """``(bytes, None)`` for a plain file with one name, or ``(b"", reason)``.

    One handle: the file is opened first, and its kind, its number of names and its
    size are asked of the open handle. The name is looked at before and after the open,
    so a name that was swapped for another file in between is noticed.
    """
    before = os.lstat(file)
    if not stat.S_ISREG(before.st_mode):
        return b"", "is not a plain file"
    with open(file, "rb") as handle:
        opened = os.fstat(handle.fileno())
        if not stat.S_ISREG(opened.st_mode) or (opened.st_dev, opened.st_ino) != (before.st_dev, before.st_ino):
            return b"", "changed while it was read"
        if opened.st_nlink > 1:
            return b"", "has a second name (a hard link)"
        if opened.st_size > MAX_FILE_BYTES:
            return b"", "too large"
        data = handle.read(MAX_FILE_BYTES + 1)
    if len(data) > MAX_FILE_BYTES:
        return b"", "too large"
    return data, None


def _slug(label: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", label.lower()).strip("-")[:40] or "import"


# A draft in one of these states has put its rules in front of the person. A superseded
# draft was closed before they decided, so its rules may be offered again.
_ASKED = {"draft", "applied", "rejected"}


def _asked_by_an_older_row(api: Any, row: dict[str, Any]) -> set[str] | None:
    """The lines of a draft whose signed row holds no line digests (made before 0.5).

    The draft file is trusted only while its body still has the digest the row signed.
    ``None`` means the file is gone or was changed, so nobody can say what it asked.
    """
    try:
        text = (Path(api.vault) / str(row.get("proposal") or "")).read_text(encoding="utf-8", errors="replace")
    except OSError:
        return None
    body = gate.extract_proposed(text)
    if body is None or hashlib.sha256(body.strip().encode("utf-8")).hexdigest() != row.get("body_sha256"):
        return None
    return set(gate.asked_lines(body))


def _older_drafts_not_checked(api: Any) -> int:
    """The signed drafts from before 0.5 whose file is gone or was changed."""
    return sum(1 for row in gate.read_ledger(api.vault)[0]
               if row.get("section") == "heuristics" and row.get("status") in _ASKED
               and not isinstance(row.get("asked_lines"), list)
               and _asked_by_an_older_row(api, row) is None)


def _undrafted(api: Any, rules: list[str]) -> tuple[list[str], str | None, int]:
    """The rules the person has not been asked about yet.

    A rule is left out when it is a whole line of the profile, or of a profile draft
    that waits or that the person decided. So a rejected rule is not offered again, and
    a rule that is only part of another line still counts as new. What a draft asked is
    read from its signed row outside the vault, not from the draft file, so an edited or
    deleted draft file changes nothing.

    Returns the rules, the path of a waiting draft that already holds some of them, and
    the number of older drafts that could not be checked.
    """
    wanted = {digest for rule in rules for digest in gate.asked_lines(rule)}
    held = set(gate.asked_lines((api.self_get().get("sections") or {}).get("heuristics") or ""))
    waiting: str | None = None
    unchecked = 0
    for row in gate.read_ledger(api.vault)[0]:
        if row.get("section") != "heuristics" or row.get("status") not in _ASKED:
            continue
        signed = row.get("asked_lines")
        asked = set(map(str, signed)) if isinstance(signed, list) else _asked_by_an_older_row(api, row)
        if asked is None:
            unchecked += 1
            continue
        if row.get("status") == "draft" and waiting is None and asked & wanted:
            waiting = str(row.get("proposal") or "")
        held |= asked
    return [rule for rule in rules if not held.issuperset(gate.asked_lines(rule))], waiting, unchecked


def _one_line(text: str) -> str:
    return " ".join(text.split())


class _Imported:
    """The imported facts that lie elsewhere now. A person tidies, and the same file twice still adds nothing."""

    def __init__(self, api: Any):
        self.api, self.known = api, None

    def path(self, item: Item, origin: str) -> str | None:
        if self.known is None:
            self.known = {}
            policy = RememberingPolicy(self.api.vault)
            for path in iter_notes(self.api.vault):
                source = policy.source(path)
                text = source.text if source else ""
                frontmatter, body = split_frontmatter(text) if "imported" in text[:4000] else ({}, "")
                tags = frontmatter.get("tags")
                if isinstance(tags, list) and "imported" in tags:
                    where = str(frontmatter.get("source") or "")
                    legacy = "" if where else (re.findall(r"(?m)^Imported from ([^\n]+)\.\s*$", body) or [""])[-1]
                    # Each sign of the fact counts: `+500` and `-500` are two. A line of tags alone was added later.
                    plain = "\n".join(body.splitlines())
                    for text in (plain, re.sub(r"(?m)^[ \t]*(?:#[^\s#]+[ \t]*)+$", "", plain)):
                        text = answers.said(text)
                        if legacy:
                            text = text.rpartition(f"Imported from {legacy}.")[0]
                        self.known.setdefault(_one_line(text), []).append((where or legacy, path.relative_to(self.api.vault.resolve()).as_posix()))
        # The heading behind the origin is left out: the same fact under another heading is the same fact.
        return next((path for words in (_one_line(item.text), _one_line(f"# {item.title} {item.text}"))
                     for where, path in self.known.get(words, ()) if where == origin or where.startswith(origin + " (")), None)


def import_items(api: Any, items: Iterable[Item], label: str, *, dry_run: bool = False,
                 draft_profile: bool = True) -> dict[str, Any]:
    """Capture each item once, then draft one profile change from the rule-like lines.

    Re-running the same import changes nothing: each capture is keyed by its source and
    its exact text. One run writes at most ``MAX_ITEMS`` new notes and drafts at most ``MAX_RULES``
    lines. The report counts what is left, and the next run continues from there. The
    report counts what the remembering policy withheld without repeating it.
    """
    slug = _slug(label)
    report: dict[str, Any] = {"label": label, "found": 0, "imported": 0, "already_present": 0,
                              "withheld_by_policy": 0, "failed": 0, "left_for_next_run": 0,
                              "paths": [], "profile_draft": None, "rules_left_for_next_run": 0,
                              "drafts_not_checked": 0, "dry_run": dry_run}
    # A draft file with no signed row (the signing state was lost, or the vault was
    # restored without it) is history nobody can check. So is an older signed draft
    # whose file is gone or was changed. Both are counted on every run, a dry run and a
    # run with no rule too. Neither is trusted.
    report["drafts_not_checked"] = (len(gate.untrusted_proposals(api.vault, api.proposals_dir))
                                    + _older_drafts_not_checked(api))
    rules: list[str] = []
    seen: set[str] = set()
    elsewhere = _Imported(api)
    with api.many_captures():
        for item in items:
            # The exact label and the exact text: `Chat GPT` and `chat-gpt` are two sources,
            # and two lines that differ only in spacing can be two facts.
            identity = [label, *([item.source] if item.source else []), item.text]
            key = hashlib.sha256("\0".join(identity).encode("utf-8")).hexdigest()
            if key in seen:
                continue
            seen.add(key)
            report["found"] += 1
            if item.excluded:
                report["withheld_by_policy"] += 1
                continue
            rule = _rule_line(item)
            if dry_run:
                if rule:
                    rules.append(rule)
                continue
            target = api.inbox / ("capture-" + hashlib.sha256(("import:" + key).encode()).hexdigest() + ".md")
            if target.exists():
                report["already_present"] += 1
                report["paths"].append(target.relative_to(api.vault).as_posix())
                if rule:
                    rules.append(rule)
                continue
            origin = f"{label}, file {item.source}" if item.source else label
            context = f" ({item.heading})" if item.heading else ""
            lies_at = elsewhere.path(item, " ".join(origin.split()))
            if lies_at:
                report["already_present"] += 1
                report["paths"].append(lies_at)
                if rule:
                    rules.append(rule)
                continue
            if report["imported"] >= MAX_ITEMS:
                report["left_for_next_run"] += 1
                continue
            # In the metadata, so that each answer says it, however short the quotation is.
            result = api.capture(item.title, item.text, ["imported", "from-" + slug], "import:" + key, source=origin + context)
            if result.get("ok") is True:
                report["imported"] += 1
                report["paths"].append(result["path"])
                if rule:
                    rules.append(rule)
            elif result.get("policy") and result.get("ok") is False:
                report["withheld_by_policy"] += 1
            else:
                report["failed"] += 1
    rules, report["rules_not_drafted"] = _as_draft(list(dict.fromkeys(rules)))
    report["rule_like_lines"] = len(rules)
    if rules and draft_profile and not dry_run:
        rules, waiting, _unchecked = _undrafted(api, rules)
        report["rule_like_lines"] = min(len(rules), MAX_RULES)
        report["rules_left_for_next_run"] = max(0, len(rules) - MAX_RULES)
        rules = rules[:MAX_RULES]
        if not rules:
            # Importing the same source again must not stack a second draft.
            report["profile_draft"] = waiting
        else:
            # A sign without its partner in one rule can change how the next one is read. An
            # empty line between them ends that.
            body = "\n".join(f"* {rule}" for rule in rules)
            if gate.validate_patch(body):
                body = "\n\n".join(f"* {rule}" for rule in rules)
            drafted = api.propose_self_update(
                f"Rules and preferences imported from {label}",
                "heuristics",
                body,
                f"Drafted from {len(rules)} imported lines that read like standing rules. "
                "Approve only the ones that are yours.",
                "append",
            )
            if drafted.get("proposal_path"):
                report["profile_draft"] = drafted["proposal_path"]
            else:
                report["profile_draft_error"] = str(drafted.get("error") or "the draft was refused")
    return report


def _marked_excluded(api: Any, text: str) -> bool:
    """True when the source file's own metadata says it is not to be remembered.

    Only the metadata is asked here. A credential inside one line is still judged line by
    line at capture, so one secret does not withhold the rest of a file.
    """
    from knowledgeos.remembering import marked_excluded

    return marked_excluded(text)


def import_path(api: Any, path: Path, label: str | None = None, *, dry_run: bool = False,
                draft_profile: bool = True, many_files: bool = False) -> dict[str, Any]:
    documents, problems = read_source(Path(path), api.vault, many_files=many_files)
    label = label or Path(path).expanduser().name
    items = [item for document in documents
             for item in split_items(document.text, document.name, _marked_excluded(api, document.text))]
    report = import_items(api, items, label, dry_run=dry_run, draft_profile=draft_profile)
    report["files"] = len(documents)
    from knowledgeos.remembering import metadata_reason

    unread = [document.name or Path(path).name for document in documents
              if metadata_reason(document.text) == "not_understood"]
    report["metadata_not_read"] = len(unread)
    if unread:
        shown = ", ".join(unread[:5]) + (f" and {len(unread) - 5} more" if len(unread) > 5 else "")
        problems.append(f"{len(unread)} file(s) were withheld because their metadata has a form that is not "
                        f"read: {shown}. Write the metadata as plain `key: value` lines, without "
                        "`{...}`, tags or anchors, and run the import again")
    if report["rules_not_drafted"]:
        problems.append(f"{report['rules_not_drafted']} line(s) that read like rules are longer than {MAX_RULE_CHARS} signs, "
                        "or hold signs that the profile does not take. They are saved as notes and not drafted")
    if report["drafts_not_checked"]:
        problems.append(f"{report['drafts_not_checked']} earlier profile draft(s) could not be checked: the "
                        "draft file is gone or was changed, or the draft is not in the signed record. A rule "
                        "you already decided can be drafted again; reject it again in `twinaatma self review`. "
                        "You can delete a draft file that is not in the signed record")
    report["problems"] = problems
    return report
