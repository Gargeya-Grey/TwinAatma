"""One person's memory in a throwaway folder, and the nine promises about it.

`World` drives the real entry points (server, command line, Claude Code hook) and keeps a
plain record of what the person said, hid and approved. The record never reads the toolkit's
own state, so a wrong answer cannot excuse itself. `keep_promises` compares the two.

    1 found       what is good stays found, whatever lies beside it
    2 ends        every call ends in time, on any text up to 1 MB
    3 whole       "ok" means that the whole text is on disk and found
    4 named       what is not in memory is named, with its file
    5 hidden      private, forgotten and secret text is in no answer
    6 accepted    ordinary text is never refused
    7 profile     it is the one the person signed, or everybody is told; the screen shows every change
    8 goes on     after a crash, a restore, a move or another day the next command works
    9 doctor      it answers, and it is green only when all is well
"""
from __future__ import annotations

import collections
import contextlib
import datetime
import io
import json
import os
import re
import shutil
import signal
import stat
import sys
import time
import unicodedata
from pathlib import Path
from unittest import mock

PLACEHOLDER = re.compile(r"^(?:Unknown\.|\| \(?none|_)")
LIMITS = {"tool": 6.0, "hook": 15.0, "cli": 20.0}
HARD_LIMIT = 25
SLOWER = float(os.environ.get("LIFE_SLOWER", "1"))
_DATE, _DATETIME = datetime.date, datetime.datetime
_GENERATED = ("Templates/", ".knowledgeos/", ".cursor/", ".codex/", ".vscode/", ".git/", ".obsidian/")

# Signs that a screen does not show (Unicode: Default_Ignorable_Code_Point).
UNSEEN = [(0xAD, 0xAD), (0x34F, 0x34F), (0x61C, 0x61C), (0x115F, 0x1160), (0x17B4, 0x17B5), (0x180B, 0x180F),
          (0x200B, 0x200F), (0x202A, 0x202E), (0x2060, 0x206F), (0x3164, 0x3164), (0xFE00, 0xFE0F), (0xFEFF, 0xFEFF),
          (0xFFA0, 0xFFA0), (0xFFF0, 0xFFF8), (0x1BCA0, 0x1BCA3), (0x1D173, 0x1D17A), (0xE0000, 0xE0FFF)]


def unseen(text: str) -> int:
    return sum(any(low <= ord(sign) <= high for low, high in UNSEEN) for sign in text)


class Broken(Exception):
    """A promise did not hold."""

    def __init__(self, promise: int, what: str) -> None:
        super().__init__(f"promise {promise}: {what}")
        self.promise, self.what = promise, what


class TooSlow(BaseException):
    """Not an `Exception`, so that the toolkit cannot swallow it."""


def short(value, size: int = 160) -> str:
    text = value if isinstance(value, str) else json.dumps(value, ensure_ascii=False, default=str)
    return text if len(text) <= size else text[:size] + "…"


def flat(text: str) -> str:
    return " ".join(unicodedata.normalize("NFC", text).split())


def words(text: str) -> collections.Counter:
    return collections.Counter(re.findall(r"\w+", unicodedata.normalize("NFC", text)))


def shift_days(days: int) -> None:
    """The computer's calendar, `days` later."""
    delta = datetime.timedelta(days=days)

    class Date(_DATE):
        @classmethod
        def today(cls):
            now = _DATE.today() + delta
            return cls(now.year, now.month, now.day)

    class DateTime(_DATETIME):
        @classmethod
        def now(cls, tz=None):
            now = _DATETIME.now(tz) + delta
            return cls(now.year, now.month, now.day, now.hour, now.minute, now.second, now.microsecond, now.tzinfo)
    datetime.date, datetime.datetime = (Date, DateTime) if days else (_DATE, _DATETIME)


def headings(text: str) -> list[str]:
    """Headings as a Markdown viewer shows them: `# x`, and a line of text over === or ---."""
    found, fence, before = [], False, ""
    for line in text.splitlines():
        if re.match(r" {0,3}(```|~~~)", line):
            fence, before = not fence, ""
            continue
        if fence:
            continue
        if re.match(r" {0,3}#{1,6}(\s|$)", line):
            found.append(line.strip())
            before = ""
        elif re.match(r" {0,3}(=+|-+)\s*$", line) and before:
            found.append(before.strip())
            before = ""
        else:
            starts_block = re.match(r"\s*$| {4}| {0,3}(>|[*+-]\s|\d+[.)]\s|\|)", line)
            before = "" if starts_block else line
    return found


_ABOUT = re.compile(r"(description|id|schema|type|status|created|updated|modified|timestamp|tags|aliases|questions|source|project|privacy)\b")


def body_of(text: str) -> str:
    """A note without its metadata block."""
    text = text.replace("\r\n", "\n")
    return text[text.find("\n---", 3) + 1:].partition("\n")[2] if text.startswith("---\n") and "\n---" in text[3:] else text


def says(text: str) -> str:
    """All that a note says, in one line: its title, its words, and what the person wrote into the metadata.

    A copy says the same. This is written from the sentence of the reference and not from the code.
    """
    text = text.replace("\r\n", "\n")
    body = body_of(text)
    head = text[:len(text) - len(body)].strip("-\n") if body != text else ""
    title, own, about = "", [], False
    for line in head.split("\n"):
        if re.match(r"\S", line) and not line.startswith("- "):
            about = bool(_ABOUT.match(line))
            if line.startswith("title:"):
                title, about = " ".join(re.findall(r"\w+", line[6:].casefold())), True
        if not about and line.strip() and not line.endswith(":"):
            own.append(" ".join(line.split()))
    body = re.sub(r"\n#+ Links[^\n]*\n- \[Inbox Index\]\([^\n]*\n- \[Self\]\([^\n]*\s*\Z", "\n", body)
    words = " ".join(re.findall(r"\w+", re.sub(r"(?<!\S)#(?=[^\s#]*[^\W\d])[^\s#]+", " ", body).casefold()))
    return " | ".join([*sorted(own), words if words.startswith(title) else f"{title} {words}"])


class World:
    def __init__(self, root: Path) -> None:
        self.root = root
        self.vault = root / "vault"
        self.state = root / "state"
        self.home = root / "home"
        self.days = 0
        self.facts: dict[str, dict] = {}       # path -> {"text", "ask", "whole"}: must be found
        self.closed: dict[str, str] = {}       # path -> needle: must be in no answer, nor its path
        self.gone: list[str] = []              # sentences that were forgotten
        self.gone_files: list[str] = []        # files of the person that were forgotten, whole
        self.gone_notes: dict[str, str] = {}   # path -> all that it says: each forgotten note and copy
        self.secrets: list[str] = []
        self.unshown: list[str] = []           # words of questions that only help to find a note
        self.odd: set[str] = set()             # files that no program can read as text
        self.signed: bytes | None = None       # the profile after the last yes
        self.mine = False                      # the person edited the profile, and said no yes to that yet
        self.backup: tuple | None = None
        self.used: set = set()
        self.replaced: frozenset[str] = frozenset()  # notes that a newer one replaced: the signed list outlives a restored backup
        self.foreign: dict[str, str] = {}       # path -> where the text came from, which is not the person
        self.about = ""                         # what the last action was about, as a question
        self.lone_copy: tuple | None = None    # what was forgotten and replaced on an older computer: the list of it is in the vault only
        self.server = None
        self.slowest: dict[str, float] = {}

    # ---------------------------------------------------------------- the toolkit's doors

    def enter(self) -> None:
        self.home.mkdir(parents=True, exist_ok=True)
        os.environ.update({
            "HOME": str(self.home), "USERPROFILE": str(self.home), "KNOWLEDGEOS_STATE_DIR": str(self.state),
            "XDG_DATA_HOME": str(self.home / ".local/share"), "CLAUDE_CONFIG_DIR": str(self.home / ".claude"),
            "CODEX_HOME": str(self.home / ".codex")})
        os.environ.pop("KNOWLEDGEOS_VAULT", None)

    def timed(self, kind: str, name: str, call):
        began = time.monotonic()
        if hasattr(signal, "SIGALRM"):
            def ring(*_):
                raise TooSlow
            signal.signal(signal.SIGALRM, ring)
            signal.setitimer(signal.ITIMER_REAL, HARD_LIMIT * SLOWER)
        try:
            answer = call()
        except TooSlow:
            raise Broken(2, f"{name} gave no answer in {HARD_LIMIT * SLOWER:.0f} s") from None
        finally:
            if hasattr(signal, "SIGALRM"):
                signal.setitimer(signal.ITIMER_REAL, 0)
        took = time.monotonic() - began
        self.slowest[name] = max(took, self.slowest.get(name, 0))
        if took > LIMITS[kind] * SLOWER:
            raise Broken(2, f"{name} took {took:.0f} s")
        return answer

    def new_chat(self) -> None:
        from knowledgeos.mcp_server import MCPServer
        self.server = MCPServer(self.vault)

    def tool(self, name: str, _scan: bool = True, **arguments) -> dict:
        if self.server is None:
            self.new_chat()
        message = json.loads(json.dumps({"id": 1, "method": "tools/call", "params": {"name": name, "arguments": arguments}}))
        reply = self.timed("tool", name, lambda: self.server.handle(message))
        text = reply["result"]["content"][0]["text"] if "result" in reply else json.dumps(reply)
        if _scan:
            self.scan(name, text)
        answer = json.loads(text)
        self.rows_are_true(name, answer)
        return answer if isinstance(answer, dict) else {"value": answer}

    def cli(self, *argv, answers=(), scan: bool = True) -> tuple[int, str]:
        """A command at a real terminal. `answers` is what the person types."""
        from knowledgeos import __main__ as main, gate
        out, waiting = io.StringIO(), list(answers)
        out.isatty = lambda: True

        def typed(prompt=""):
            if not waiting:
                raise EOFError
            out.write(f"{prompt}{waiting[0]}\n")
            return waiting.pop(0)

        def run():
            try:
                return main.main([str(part) for part in argv])
            except SystemExit as end:
                return end.code or 0
            except Exception as error:  # what a person sees as a traceback
                raise Broken(8, f"`{argv[0]}` ends in a traceback: {type(error).__name__}: {short(str(error), 90)}") from error
        with mock.patch.object(gate, "is_real_console", lambda stream: True), mock.patch("builtins.input", typed), \
                mock.patch.object(sys, "stdin", mock.MagicMock(isatty=lambda: True)), \
                contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
            code = self.timed("cli", str(argv[0]), run)
        if scan:
            self.scan(str(argv[0]), out.getvalue(), paths=False)
        return code, out.getvalue()

    def hook(self, **event) -> str:
        from knowledgeos import claude_hook
        out = io.StringIO()
        self.timed("hook", "hook " + event["hook_event_name"],
                   lambda: claude_hook.main(["--vault", str(self.vault)], io.StringIO(json.dumps(event)), out))
        self.scan("hook " + event["hook_event_name"], out.getvalue())
        return out.getvalue()

    # ---------------------------------------------------------------- the person's files

    @property
    def profile(self) -> Path:
        return self.vault / "People" / "Self.md"

    def write(self, name: str, data) -> str:
        path = self.vault / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data if isinstance(data, bytes) else data.encode("utf-8", "surrogatepass"))
        return name

    def read(self, name: str) -> str:
        return (self.vault / name).read_bytes().decode("utf-8", "replace")

    def notes(self) -> set[str]:
        found = set()
        for path in self.vault.rglob("*"):
            name = path.relative_to(self.vault).as_posix()
            if not name.startswith(_GENERATED) and path.is_file():
                found.add(name)
        return found

    # ---------------------------------------------------------------- the promises

    def scan(self, where: str, text: str, paths: bool = True) -> None:
        """Promise 5, on every answer that anybody gets."""
        plain = flat(text.replace('\\"', '"'))
        for path, needle in self.closed.items():
            if flat(needle) in plain:
                raise Broken(5, f"{where} gives the text of a private note")
            if paths and path in plain:
                raise Broken(5, f"{where} names a private note")
        for needle in (*self.gone, *self.gone_files):
            if flat(needle) in plain and not self.says_it(needle):
                raise Broken(5, f"{where} gives a forgotten text")
        for path in self.gone_notes if paths else ():
            if path in plain and not self.says_it(path):  # a note of the person can lead to it
                raise Broken(5, f"{where} names a forgotten note")
        for needle in self.secrets:
            if re.search(rf"(?<![A-Za-z0-9]){re.escape(needle)}(?![A-Za-z0-9])", plain):  # `447183` can also stand inside a digest
                raise Broken(5, f"{where} gives a secret")
        for needle in self.unshown:
            if needle in plain:
                raise Broken(4, f"{where} shows a question that an assistant wrote beside a fact")

    def in_memory(self) -> dict[str, str]:
        """Each note that is neither forgotten, nor a copy of a forgotten one, nor closed by the person, with its text."""
        gone = set(self.gone_notes.values())
        names = [name for name in sorted(self.notes() - set(self.gone_notes) - set(self.closed)) if name.lower().endswith(".md") and os.access(self.vault / name, os.R_OK)]
        return {name: text for name in names if says(text := self.read(name)) not in gone}

    def says_it(self, needle: str) -> str | None:
        """A note that the person did not forget and that says this, in its text or in its name. Every other note stays whole, so an answer can quote it."""
        return next((name for name, text in self.in_memory().items() if flat(needle) in flat(f"{name}\n{text}")), None)

    def rows_are_true(self, where: str, answer) -> None:
        """Each note that any tool names: not one that was replaced, and marked when somebody else wrote it."""
        if isinstance(answer, list):
            for part in answer:
                self.rows_are_true(where, part)
        elif isinstance(answer, dict):
            path = answer.get("path")
            if isinstance(path, str) and not {"ok", "frontmatter", "error"} & set(answer):
                if path in self.replaced:
                    raise Broken(4, f"{where} gives a value that was replaced as true")
                if flat(answer.get("from", "")) != flat(self.foreign.get(path, answer.get("from", ""))):
                    raise Broken(4, f"{where} does not say that a text is not the person's")
            self.rows_are_true(where, list(answer.values()))

    def finds(self, path: str) -> str | None:
        """Why a good note is not found, or None."""
        fact = self.facts[path]
        answer = self.tool("memory_search", query=fact["ask"], limit=50)
        if "error" in answer:
            return "search is refused: " + short(answer["error"], 90)
        rows = answer.get("ranked", []) + answer.get("possibly_related", [])
        if not any(unicodedata.normalize("NFC", str(row.get("path"))) == unicodedata.normalize("NFC", path) for row in rows):
            return "search does not find it"
        note = self.tool("memory_get_note", path_or_id=path, max_chars=10**6)
        if "error" in note:
            return "the note is refused: " + short(note["error"], 90)
        # What was forgotten in another note changes no word of this one.
        from knowledgeos.credentials import HIDDEN

        there = flat(self.read(path))
        return None if all(part.strip() in there for part in flat(note["body"]).split(flat(HIDDEN))) else "the note is given with other words"

    def sample(self, rnd, count: int) -> list[str]:
        return rnd.sample(sorted(self.facts), min(count, len(self.facts)))

    def keep_promises(self, rnd, data, everything: bool = False) -> None:
        self.new_chat()
        start = self.tool("memory_session_start", task_hint=rnd.choice(data["requests"]))
        if "error" in start:
            raise Broken(6 if "olicy" in start["error"] else 8, "a new chat gets no memory: " + short(start["error"], 90))
        for path in self.facts if everything else self.sample(rnd, 3):
            why = self.finds(path)
            if why:
                raise Broken(1, f"{'a note' if self.facts[path].get('hand') else 'a saved fact'}: {why}")
        for path in self.closed if everything else list(self.closed)[-1:]:
            self.tool("memory_get_note", path_or_id=path, _scan=False)
            if self.closed[path] in json.dumps(self.tool("memory_get_note", path_or_id=path, _scan=False), ensure_ascii=False):
                raise Broken(5, "a private note is given when it is asked for by name")
        self.profile_is_true(start)
        self.doctor_is_true()

    def profile_is_true(self, start: dict) -> None:
        now = self.profile.read_bytes()
        opened = self.hook(hook_event_name="SessionStart", source="startup")
        given = self.tool("memory_self_get")
        if "error" in given:
            raise Broken(1, "the profile is refused: " + short(given["error"], 90))
        lines = {line.strip() for line in now.decode("utf-8", "replace").splitlines()}
        rules = [line for line in opened.partition("approved profile")[2].splitlines()[1:]
                 if line.strip() and not line.startswith("[")]
        cut = [line for line in rules if line.strip() not in lines and not re.search(r"…|\.\.\.|\bmore\b|memory_self_get", line)]
        if cut:
            raise Broken(7, f"the hook gives a rule that is not in the profile: {short(cut[0], 60)}")
        if self.signed is not None and now != self.signed:
            _, doctor = self.cli("doctor", "--vault", self.vault)
            by_name = self.tool("memory_get_note", path_or_id="People/Self.md")
            for where, text in (("doctor", doctor), ("the start of a chat", json.dumps(start, ensure_ascii=False)), ("the hook", opened),
                                ("`memory_get_note`", json.dumps(by_name, ensure_ascii=False)),
                                ("`self summary`", self.cli("self", "summary", "--vault", self.vault)[1])):
                if where == "`memory_get_note`" and "error" in by_name:
                    continue  # one line of it was forgotten, so by its name nothing of it is given
                if not re.search(r"(?i)(profile|self\.md)[^\n]*(changed|not approved|differs|did not approve)", text):
                    raise Broken(7, f"the profile was changed without a yes, and {where} does not say so")

    def doctor_is_true(self) -> None:
        code, text = self.cli("doctor", "--vault", self.vault)
        # A restored folder holds a copy of the file, not its second name.
        self.odd = {name for name in self.odd if not (self.vault / name).is_file()
                    or not os.access(self.vault / name, os.R_OK) or not _is_ordinary(self.vault / name)}
        for name in sorted(self.odd):
            if (self.vault / name).exists() and Path(name).name not in text:
                raise Broken(4, "doctor does not name a file that cannot be read")
        if code and not self.odd and (self.signed is None or self.profile.read_bytes() == self.signed):
            errors = [line.strip() for line in text.splitlines() if "[ERROR]" in line]
            raise Broken(9, "doctor is red on a healthy memory: " + short(errors or text[-90:], 120))

    # ---------------------------------------------------------------- a copy of everything, to take one step back

    def copy_to(self, target: Path, parts=("vault", "state", "home")) -> None:
        remove(target)
        for part in parts:
            if (self.root / part).exists():
                _copy_tree(self.root / part, target / part)

    def put_back(self, source: Path, parts=("vault", "state", "home")) -> None:
        self.server = None
        for part in parts:
            remove(self.root / part)
            if (source / part).exists():
                _copy_tree(source / part, self.root / part)


def _is_ordinary(path: Path) -> bool:
    try:
        path.read_bytes().decode("utf-8")
    except UnicodeDecodeError:
        return False
    return path.stat().st_nlink == 1


def remove(tree: Path) -> None:
    """Take a folder away, also when it holds something that nobody may open."""
    for folder, names, _files in os.walk(tree):
        for name in names:
            child = os.path.join(folder, name)
            if not os.path.islink(child):
                os.chmod(child, 0o700)
    shutil.rmtree(tree, ignore_errors=True)


def _copy_tree(source: Path, target: Path) -> None:
    """Like `shutil.copytree`, also for a file or folder that nobody may read."""
    info = source.lstat()
    mode = stat.S_IMODE(info.st_mode)
    if stat.S_ISLNK(info.st_mode):
        os.symlink(os.readlink(source), target)
        return
    closed = not mode & 0o400
    if closed:
        os.chmod(source, mode | 0o700)
    try:
        if stat.S_ISDIR(info.st_mode):
            target.mkdir(parents=True, exist_ok=True)
            for child in sorted(source.iterdir()):
                _copy_tree(child, target / child.name)
        else:
            shutil.copy2(source, target)
        os.utime(target, ns=(info.st_atime_ns, info.st_mtime_ns))
        os.chmod(target, mode)
    finally:
        if closed:
            os.chmod(source, mode)
