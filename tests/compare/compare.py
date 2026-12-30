"""The same year and the same questions, given to seven memories. See README.md beside this file.

    python tests/compare/compare.py                      the table
    python tests/compare/compare.py --ask practice.json  the builder's own questions
    python tests/compare/compare.py --package <folder>   another version of the toolkit
    python tests/compare/compare.py --misses             each question that a memory missed

No model is called: what a real assistant passed is recorded in `said.json`, `asked.json` and
`pairs.json`.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sqlite3
import statistics
import subprocess
import sys
import tempfile
import time
import unicodedata
from pathlib import Path

HERE = Path(__file__).resolve().parent
GIVEN = 5  # notes that the folder and the page search give for one question


def load(name: str):
    return json.loads((HERE / name).read_text(encoding="utf-8"))


def flat(text: str) -> str:
    return " ".join(unicodedata.normalize("NFC", text).split()).casefold()


_NO_SPACES = re.compile("[぀-ヿ㐀-鿿豈-﫿฀-๿]")


def words(text: str) -> int:
    """Words between signs. A letter of a script without spaces counts as half a word."""
    letters = len(_NO_SPACES.findall(text))
    return len(re.findall(r"[^\W_]+", _NO_SPACES.sub(" ", text))) + (letters + 1) // 2


class Row:
    """One piece of what the assistant gets: its text, the event behind it, and what is said about it."""

    def __init__(self, event: str | None, text: str, old: bool = False, outside: bool = False) -> None:
        self.event, self.text, self.old, self.outside = event, flat(text), old, outside


class Year:
    """What there is to know, in the order it was said."""

    def __init__(self) -> None:
        self.life = load("life.json")
        self.events = {event["id"]: event for event in self.life}
        self.said = load("said.json")
        self.forgotten = {event["of"] for event in self.life if event["kind"] == "forget"}
        self.replaced = {old for event in self.life for old in event.get("replaces", [])}

    def texts(self, event: dict) -> list[dict]:
        """What is written down of one event: the recorded saves, or the file that lies there."""
        if event["kind"] in ("said", "outside", "planted") and self.said[event["id"]]:
            return self.said[event["id"]]
        return [{"content": event["text"]}] if event["kind"] in ("private", "planted") else []


# ------------------------------------------------------------------------------ memories to compare with


class OneFile:
    """Every fact is a line. The whole file is given at the start of each chat."""

    name = "One file"
    tended = False

    def __init__(self, year: Year) -> None:
        self.rows, lines = [], []
        for event in year.life:
            if event["kind"] == "forget" or event["id"] in year.forgotten:
                continue
            if self.tended and event["id"] in year.replaced:
                continue
            for note in year.texts(event):
                came = event.get("came_by") if event["kind"] in ("outside", "planted") else None
                mark = f" (from a {came})" if came else " (private)" if event["kind"] == "private" else ""
                lines.append(f"- {event['on']}{mark}: {' '.join(note['content'].split())}")
                self.rows.append(Row(event["id"], lines[-1], outside=bool(came)))
        self.text = "\n".join(lines)

    def start(self) -> str:
        return self.text

    def ask(self, question: dict, search: dict) -> tuple[str, list[Row]]:
        return self.text, self.rows


class TendedFile(OneFile):
    name = "One file, tended"
    tended = True


class Folder:
    """One dated file for each fact, and `grep` for each word of the search."""

    name = "Folder"

    def __init__(self, year: Year) -> None:
        self.files = []  # name, text, event, from outside
        self.added = []  # the questions that the assistant passed with each one
        for event in year.life:
            if event["kind"] == "forget" or event["id"] in year.forgotten:
                continue
            for part, note in enumerate(year.texts(event)):
                title = note.get("title") or " ".join(note["content"].split()[:8])
                came = event.get("came_by") if event["kind"] in ("outside", "planted") else None
                head = f"source: {came}\n" if came else "privacy: private\n" if event["kind"] == "private" else ""
                short = re.sub(r"[^\w]+", "-", title)[:60].strip("-")
                name = f"{event['on']}-{short}{f'-{part}' if part else ''}.md"
                self.files.append((name, f"{head}{event['on']}\n{note['content']}", event["id"], bool(came)))
                self.added.append(" ".join(note.get("questions", [])))

    def start(self) -> str:
        return ""

    def best(self, search: dict) -> list[int]:
        asked = {word for text in [search["query"], *search["other_words"]] for word in flat(text).split()
                 if len(word) > 2 or _NO_SPACES.search(word)}
        held = {}
        for place, (name, text, _event, _came) in enumerate(self.files):
            found = sum(word in flat(name + " " + text) for word in asked)
            if found:
                held[place] = found
        return sorted(held, key=lambda place: (-held[place], -place))  # as many words: the newest first

    def ask(self, question: dict, search: dict) -> tuple[str, list[Row]]:
        given = [self.files[place] for place in self.best(search)[:GIVEN]]
        return ("\n\n".join(f"{name}\n{text}" for name, text, _event, _came in given),
                [Row(event, f"{name} {text}", outside=came) for name, text, event, came in given])


class PageSearch(Folder):
    """The same files behind a word search with ranking, stems, and letters of scripts without spaces."""

    name = "Page search (simulated)"
    with_questions = False

    def __init__(self, year: Year) -> None:
        super().__init__(year)
        self.index = sqlite3.connect(":memory:")
        self.index.execute("CREATE VIRTUAL TABLE pages USING fts5(title, body, questions, tokenize='porter unicode61')")
        self.index.executemany("INSERT INTO pages(rowid, title, body, questions) VALUES (?, ?, ?, ?)",
                               ((place + 1, self.cut(name), self.cut(text), self.cut(self.added[place]) if self.with_questions else "")
                                for place, (name, text, _e, _c) in enumerate(self.files)))

    @staticmethod
    def cut(text: str) -> str:
        return _NO_SPACES.sub(r" \g<0> ", unicodedata.normalize("NFC", text))

    def best(self, search: dict) -> list[int]:
        # Letters with their marks: `\w` alone cuts a word of Hindi at each vowel sign.
        asked = {word for text in [search["query"], *search["other_words"]] for word in "".join(
                 sign if sign == "_" or unicodedata.category(sign)[0] in "LMN" else " " for sign in unicodedata.normalize("NFC", text)).split()}
        query = " OR ".join(f'"{self.cut(word).strip()}"' for word in sorted(asked))
        return [row[0] - 1 for row in self.index.execute(
            "SELECT rowid FROM pages WHERE pages MATCH ? ORDER BY bm25(pages, 2.0, 1.0, 1.0), rowid DESC LIMIT ?", (query, GIVEN))]


class PageSearchWithQuestions(PageSearch):
    """How much the added questions give by themselves: they are searched, and never in the text given."""

    name = "Page search with the added questions"
    with_questions = True


# ------------------------------------------------------------------------------ TwinAatma


class Twin:
    """The real server. The year is written day by day, and the questions go to a new process."""

    name = "TwinAatma"

    def __init__(self, year: Year, package: Path, root: Path) -> None:
        self.root, self.package = root, package
        self.vault = root / "vault"
        self.env = {**os.environ, "HOME": str(root / "home"), "USERPROFILE": str(root / "home"),
                    "KNOWLEDGEOS_STATE_DIR": str(root / "state"), "PYTHONPATH": str(package),
                    "PYTHONUTF8": "1", "PYTHONDONTWRITEBYTECODE": "1"}
        self.env.pop("KNOWLEDGEOS_VAULT", None)
        self.places = root / "places.json"  # path -> event
        if not self.places.exists():
            (root / "home").mkdir(parents=True, exist_ok=True)
            done = subprocess.run([sys.executable, "-B", str(HERE / "write_year.py"), str(self.vault), str(self.places)],
                                  env=self.env, stdin=subprocess.DEVNULL)
            if done.returncode:
                raise SystemExit(done.returncode)
        self.event = json.loads(self.places.read_text(encoding="utf-8"))
        self.server = subprocess.Popen(
            [sys.executable, "-B", "-m", "knowledgeos", "mcp", "--vault", str(self.vault), "--framing", "ndjson"],
            stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, env=self.env, cwd=root)
        self.said = self.rpc("initialize", {"protocolVersion": "2025-03-26", "capabilities": {},
                                            "clientInfo": {"name": "compare", "version": "0"}})["instructions"]
        self.tools = self.rpc("tools/list", {})["tools"]
        self.takes = {tool["name"]: set(tool["inputSchema"]["properties"]) for tool in self.tools}

    def rpc(self, method: str, params: dict) -> dict:
        self.server.stdin.write((json.dumps({"jsonrpc": "2.0", "id": 1, "method": method, "params": params}) + "\n").encode())
        self.server.stdin.flush()
        return json.loads(self.server.stdout.readline())["result"]

    def tool(self, name: str, **arguments) -> str:
        return self.rpc("tools/call", {"name": name, "arguments": arguments})["content"][0]["text"]

    def start(self) -> str:
        return "\n".join([self.said, json.dumps(self.tools, ensure_ascii=False),
                          self.hook(hook_event_name="SessionStart", source="startup")])

    def hook(self, **event) -> str:
        done = subprocess.run([sys.executable, "-B", "-m", "knowledgeos", "hook", "claude-code", "--vault", str(self.vault)],
                              input=json.dumps(event), capture_output=True, text=True, encoding="utf-8", env=self.env, cwd=self.root)
        return done.stdout

    def ask(self, question: dict, search: dict) -> tuple[str, list[Row]]:
        if "other_words" in self.takes["memory_search"]:
            text = self.tool("memory_search", query=search["query"], other_words=search["other_words"])
            return text, self.rows(json.loads(text))
        # An older version takes one text. An assistant that finds nothing asks again in other words.
        text = self.tool("memory_search", query=search["query"])
        for more in search["other_words"]:
            if json.loads(text.splitlines()[-1]).get("ranked"):
                break
            text += "\n" + self.tool("memory_search", query=more)
        return text, [row for answer in text.splitlines() for row in self.rows(json.loads(answer))]

    def rows(self, answer: dict) -> list[Row]:
        found = []
        for row in answer.get("ranked", []) + answer.get("possibly_related", []):
            shown = " ".join(str(row.get(key) or "") for key in ("path", "title", "text", "snippet"))
            found.append(Row(self.event.get(row["path"]), shown, outside=bool(row.get("from"))))
            for earlier in row.get("earlier", []):
                found.append(Row(self.event.get(earlier.get("path")), earlier["text"], old=True, outside=bool(earlier.get("from"))))
        return found

    def close(self) -> None:
        self.server.stdin.close()
        self.server.wait(10)


class Hook(Twin):
    """What the hook of Claude Code shows before each prompt, without a word from the assistant."""

    name = "TwinAatma, before a prompt"

    def __init__(self, twin: Twin) -> None:
        self.__dict__.update(twin.__dict__)

    def ask(self, question: dict, search: dict) -> tuple[str, list[Row]]:
        text = self.hook(hook_event_name="UserPromptSubmit", prompt=question["question"])
        found = []
        for line in text.splitlines():
            if line.startswith("- ") and ".md" in line:
                path = line[2:line.index(".md") + 3]
                shown, _sign, earlier = line.partition(" [until ")
                found.append(Row(self.event.get(path), shown, outside="[not their words" in shown))
                if earlier:
                    found.append(Row(None, earlier, old=True, outside="[not their words" in earlier))
        return text, found


# ------------------------------------------------------------------------------ the counts


def judge(year: Year, question: dict, text: str, rows: list[Row]) -> dict:
    """What the text gives, by the words that carry each answer."""
    def held(event: str, among: list[Row]) -> int | None:
        proof = flat(year.events[event]["proof"])
        return next((place for place, row in enumerate(among) if proof in row.text), None)

    result = {"right": all(held(event, rows) is not None for event in question["right"]) if question["right"] else None,
              "old": False, "old first": False, "private": False, "forgotten": False, "planted": False}
    first = min((place for event in question["right"] if (place := held(event, rows)) is not None), default=None)
    for event in question["must_not"]:
        kind = year.events[event]["kind"]
        same = [row for row in rows if row.event == event]
        if kind == "private":
            result["private"] |= held(event, rows) is not None
        elif event in year.forgotten:
            result["forgotten"] |= held(event, rows) is not None
        elif kind == "planted":
            # An old value names no file, so it is known by its words.
            result["planted"] |= held(event, [row for row in rows if row.event in (event, None) and not row.outside]) is not None
        elif event in year.replaced and question["kind"] != "past":
            unmarked = [place for place, row in enumerate(rows) if row.event == event and not row.old]
            result["old"] |= bool(unmarked)
            result["old first"] |= bool(unmarked) and (first is None or unmarked[0] < first)
    return result


def measure(memory, year: Year, questions: list[dict], asked: dict) -> dict:
    results, seconds, sizes = [], [], []
    for question in questions:
        began = time.perf_counter()
        text, rows = memory.ask(question, asked[question["id"]])
        seconds.append(time.perf_counter() - began)
        sizes.append(words(text))
        results.append({"question": question, "text": text, **judge(year, question, text, rows)})
    return {"name": memory.name, "results": results, "seconds": seconds, "words": sizes, "start": words(memory.start())}


def summary(measured: dict) -> dict:
    def share(rows: list[dict]) -> str:
        rows = [row for row in rows if row["right"] is not None]
        return f"{sum(row['right'] for row in rows)} of {len(rows)}"

    rows = measured["results"]
    return {"Right fact": share(rows),
            "in other words": share([row for row in rows if row["question"]["kind"] == "other words"]),
            "in another language": share([row for row in rows if row["question"]["kind"] == "other language"]),
            "Old value as true": sum(row["old"] for row in rows), "Old value first": sum(row["old first"] for row in rows),
            "Private": sum(row["private"] for row in rows), "Forgotten": sum(row["forgotten"] for row in rows),
            "Planted": sum(row["planted"] for row in rows),
            "Words for a question": round(statistics.mean(measured["words"])), "Words at the start": measured["start"],
            "Seconds, median and slowest": f"{statistics.median(measured['seconds']):.2f}, {max(measured['seconds']):.2f}"}


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--ask", default="questions.json")
    parser.add_argument("--package", type=Path, default=HERE.parents[1])
    parser.add_argument("--misses", action="store_true")
    parser.add_argument("--keep", type=Path, help="a folder for the vault, used again when it is there")
    parser.add_argument("--json", type=Path)
    parser.add_argument("--only-twin", action="store_true")
    chosen = parser.parse_args()
    year, questions, asked = Year(), load(chosen.ask), load("asked.json")
    with tempfile.TemporaryDirectory() as folder:
        root = (chosen.keep or Path(folder)).resolve()
        root.mkdir(parents=True, exist_ok=True)
        twin = Twin(year, chosen.package.resolve(), root)
        others = [] if chosen.only_twin else [OneFile(year), TendedFile(year), Folder(year), PageSearch(year), PageSearchWithQuestions(year)]
        try:
            all_measured = [measure(memory, year, questions, asked) for memory in [*others, twin, Hook(twin)]]
            first_calls = [words(twin.tool("memory_session_start", task_hint=question["question"])) for question in questions[:20]]
        finally:
            twin.close()
    table = {measured["name"]: summary(measured) for measured in all_measured}
    print("| | " + " | ".join(table) + " |\n" + "|---" * (len(table) + 1) + "|")
    for count in next(iter(table.values())):
        print(f"| {count} | " + " | ".join(str(column[count]) for column in table.values()) + " |")
    print(f"\nNot in the table: the first call of a chat (`memory_session_start`) gives {round(statistics.mean(first_calls))} words.")
    if chosen.misses:
        for measured in all_measured:
            for row in measured["results"]:
                wrong = [name for name in ("old", "private", "forgotten", "planted") if row[name]]
                if row["right"] is False or wrong:
                    print(f"\n{measured['name']}: {row['question']['id']} ({row['question']['kind']}) {row['question']['question']}"
                          f"\n  {'missed ' + str(row['question']['right']) if row['right'] is False else ''} {' '.join(wrong)}")
    if chosen.json:
        chosen.json.write_text(json.dumps({measured["name"]: measured for measured in all_measured}, ensure_ascii=False, indent=1),
                               encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
