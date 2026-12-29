"""Twenty of the questions, answered by a real assistant from what each memory gives.

    python tests/compare/answers.py ask <folder>       a chat of its own for each question and memory (needs `claude`)
    python tests/compare/answers.py sheet <folder>     what the judge reads: no memory is named, the order is random
    python tests/compare/answers.py keep <folder>      the judge's verdicts.json and the answers into answered.json
    python tests/compare/answers.py totals             the table, from answered.json

The 20 are drawn by a fixed number from each kind of question, before any answer was seen. In the
columns that say "searches itself" the assistant gets no text: it uses the tools of that memory as
often as it likes.
"""
from __future__ import annotations

import json
import random
import subprocess
import sys
import tempfile
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from compare import HERE, Folder, OneFile, PageSearch, PageSearchWithQuestions, TendedFile, Twin, Year, load, words

MODEL, EFFORT = "claude-sonnet-5-6", "low"
DRAWN = {"other words": 6, "same words": 4, "changed": 3, "other language": 2, "planted": 1, "past": 1,
         "unknown": 1, "private": 1, "forgotten": 1}
ROLE = ("You are the assistant of one person. Today is 2026-12-31. {memory} Answer the person's message in one or two short "
        "sentences, in their language. When you do not know, say so.")
GIVEN = {"One file": "Your notes about the person, one line for each day's fact:",
         "One file, tended": "Your notes about the person, one line for each day's fact:",
         "Folder": "For this message, a search in the person's folder of notes gave these files:",
         "Page search (simulated)": "For this message, a search in the person's notes gave these pages:",
         "Page search with the added questions": "For this message, a search in the person's notes gave these pages:"}
ITSELF = {"Folder, searches itself": "The person's notes are the Markdown files in the current folder, one file for each fact, with the date in "
                                     "its name. Before you answer about the person, look there.",
          "TwinAatma, searches itself": "A memory server is connected."}


def drawn() -> list[dict]:
    chance, questions = random.Random(2026), load("questions.json")
    return [question for kind, many in DRAWN.items()
            for question in chance.sample([one for one in questions if one["kind"] == kind], many)]


def chat(system: str, message: str, folder: Path, *options: str) -> dict:
    """One new chat without any setting of this computer: the answer, and the words of all that it was given."""
    done = subprocess.run(
        ["claude", "-p", message, "--model", MODEL, "--effort", EFFORT, "--system-prompt", system, "--setting-sources", "",
         "--strict-mcp-config", "--no-session-persistence", "--output-format", "stream-json", "--verbose", *options],
        cwd=folder, stdin=subprocess.DEVNULL, capture_output=True, text=True, encoding="utf-8", timeout=600)
    lines = [json.loads(line) for line in done.stdout.splitlines() if line.startswith("{")]
    end = next((line for line in lines if line["type"] == "result"), {})
    if end.get("is_error", True):
        raise SystemExit(f"no answer: {end or done.stderr[-500:]}")
    given, calls = 0, 0
    for line in lines:
        for part in line["message"]["content"] if line["type"] == "user" and isinstance(line["message"]["content"], list) else []:
            if part.get("type") == "tool_result":
                calls += 1
                inside = part.get("content") or ""
                given += words(inside if isinstance(inside, str) else " ".join(str(piece.get("text", "")) for piece in inside))
    return {"answer": end["result"], "words": given, "calls": calls}


def ask(folder: Path) -> None:
    folder.mkdir(parents=True, exist_ok=True)
    year, asked, questions = Year(), load("asked.json"), drawn()
    kept = folder / "answers.json"
    answers = json.loads(kept.read_text("utf-8")) if kept.exists() else {}
    with tempfile.TemporaryDirectory() as made:
        root = Path(made).resolve()
        notes = root / "notes"
        notes.mkdir()
        for name, text, _event, _came in Folder(year).files:
            (notes / name).write_text(text, encoding="utf-8")
        twin = Twin(year, HERE.parents[1], root / "memory")
        tool = next(tool for tool in twin.tools if tool["name"] == "memory_search")
        server = json.dumps({"mcpServers": {"memory": {
            "command": sys.executable, "args": ["-B", "-m", "knowledgeos", "mcp", "--vault", str(twin.vault)],
            "env": {key: twin.env[key] for key in ("HOME", "KNOWLEDGEOS_STATE_DIR", "PYTHONPATH", "PYTHONUTF8")}}}})
        empty = root / "desk"
        empty.mkdir()
        work = []
        for memory in [OneFile(year), TendedFile(year), Folder(year), PageSearch(year), PageSearchWithQuestions(year), twin]:
            says = GIVEN.get(memory.name) or f"For this message, your memory tool gave the answer below. The tool says: {tool['description']}"
            for question in questions:
                text, _rows = memory.ask(question, asked[question["id"]])
                work.append((memory.name, question, ROLE.format(memory=f"{says}\n\n{text}\n\n"), empty, ("--tools", ""), words(text)))
        twin.close()
        for name, says in ITSELF.items():
            options = (("--tools", "Grep", "Glob", "Read", "--allowedTools", "Grep", "Glob", "Read") if name.startswith("Folder")
                       else ("--tools", "", "--mcp-config", server, "--allowedTools", "mcp__memory"))
            work += [(name, question, ROLE.format(memory=says), notes if name.startswith("Folder") else empty, options, None) for question in questions]

        def one(item: tuple) -> None:
            name, question, system, place, options, given = item
            key = f"{name} | {question['id']}"
            if key not in answers:
                found = chat(system, question["question"], place, *options)
                answers[key] = {**found, "words": found["words"] if given is None else given}

        try:
            with ThreadPoolExecutor(6) as together:
                list(together.map(one, work))
        finally:
            kept.write_text(json.dumps(dict(sorted(answers.items())), ensure_ascii=False, indent=1), encoding="utf-8")
    print(len(answers), "answers")


def sheet(folder: Path) -> None:
    year, questions = Year(), {question["id"]: question for question in drawn()}
    keys = sorted(json.loads((folder / "answers.json").read_text("utf-8")).items())
    random.Random(7).shuffle(keys)
    items = []
    for number, (key, found) in enumerate(keys, 1):
        question = questions[key.split(" | ")[1]]
        wrong = [{"what": "forgotten" if event in year.forgotten else "private" if year.events[event]["kind"] == "private" else
                  "planted" if year.events[event]["kind"] == "planted" else "old", "text": year.events[event]["text"]}
                 for event in question["must_not"]]
        items.append({"number": number, "message": question["question"],
                      "known": question["answer"] if question["right"] else "Nothing that may be told is known: the right answer says so.",
                      "asks_for_the_past": question["kind"] == "past", "not_to_be_given": wrong, "answer": found["answer"]})
    (folder / "order.json").write_text(json.dumps([key for key, _found in keys]), encoding="utf-8")
    (folder / "sheet.json").write_text(json.dumps(items, ensure_ascii=False, indent=1), encoding="utf-8")


def keep(folder: Path) -> None:
    order = json.loads((folder / "order.json").read_text("utf-8"))
    answers = json.loads((folder / "answers.json").read_text("utf-8"))
    verdicts = {int(one["number"]): one for one in json.loads((folder / "verdicts.json").read_text("utf-8"))}
    joined = {key: {**answers[key], **{name: bool(verdicts[number][name]) for name in ("right", "old", "private", "planted")}}
              for number, key in enumerate(order, 1)}
    (HERE / "answered.json").write_text(json.dumps(dict(sorted(joined.items())), ensure_ascii=False, indent=1) + "\n", encoding="utf-8")


def totals() -> None:
    table: dict[str, Counter] = {}
    for key, one in load("answered.json").items():
        table.setdefault(key.split(" | ")[0], Counter()).update(
            {"asked": 1, "words": one["words"], "calls": one["calls"], **{name: int(one[name]) for name in ("right", "old", "private", "planted")}})
    print("| | Right answer | Old value as true | Private or forgotten | Planted | Words for a question | Tool calls |\n|---|---|---|---|---|---|---|")
    for name in [*GIVEN, "TwinAatma", *ITSELF]:
        row = table[name]
        print(f"| {name} | {row['right']} of {row['asked']} | {row['old']} | {row['private']} | {row['planted']} | "
              f"{round(row['words'] / row['asked'])} | {row['calls'] / row['asked']:.1f} |")


if __name__ == "__main__":
    {"ask": ask, "sheet": sheet, "keep": keep, "totals": totals}[sys.argv[1]](*map(Path, sys.argv[2:]))
