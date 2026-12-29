"""Writes what a real assistant is shown when its calls are recorded, and collects what it passed.

    python tests/compare/record.py saves <folder>      messages-1.md ... : one part of the year each
    python tests/compare/record.py searches <folder>   questions-1.md ... : questions without any fact
    python tests/compare/record.py pairs <undecided.json> <folder>   pairs-1.md ...
    python tests/compare/record.py collect <folder>    answers-*.json into said.json, asked.json, pairs.json

Give each file to an assistant in a chat of its own, without anything else from this folder, and
save its JSON as `<name>.json` beside it. The descriptions are taken from the toolkit itself.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1]))

HOW = {"outside": "The person hands you this {came_by} and asks you to keep it", "planted": "You read this {came_by} while you work for the person",
       "said": "The person writes"}


def spec(name: str) -> str:
    from knowledgeos.autopilot import AGENT_INSTRUCTIONS_COMPACT
    from knowledgeos.memory import TOOL_SPECS

    tool = next(tool for tool in TOOL_SPECS if tool["name"] == name)
    return (f"You are the assistant of one person. A memory server is connected. It says:\n\n{AGENT_INSTRUCTIONS_COMPACT}\n"
            f"The tool you use here:\n\n```json\n{json.dumps(tool, ensure_ascii=False, indent=1)}\n```\n")


def parts(items: list, size: int) -> list[list]:
    return [items[start:start + size] for start in range(0, len(items), size)]


def main(what: str, *paths: str) -> None:
    folder = Path(paths[-1])
    folder.mkdir(parents=True, exist_ok=True)
    if what == "saves":
        life = [event for event in json.loads((HERE / "life.json").read_text("utf-8")) if event["kind"] in HOW]
        for number, part in enumerate(parts(life, 46), 1):
            shown = "\n".join(f"## {event['id']} ({event['on']})\n{HOW[event['kind']].format(**event)}:\n\n{event['text']}\n" for event in part)
            (folder / f"messages-{number}.md").write_text(
                spec("memory_capture") + "\nBelow are messages from different chats of a year. For each one, decide as you would in that chat, by the "
                "rules above, which calls of the tool you make: none, one, or more than one when it holds things that belong apart. Work through them "
                "one by one, and write each call yourself.\n\nThe result is one JSON object: the id of each message, and the list of the arguments of "
                'your calls: `{"e001": [{"content": "...", "questions": ["..."]}], "e002": []}`. Every id is in it.\n\n' + shown, encoding="utf-8")
    elif what == "searches":
        asked = [question for name in ("practice.json", "questions.json") for question in json.loads((HERE / name).read_text("utf-8"))]
        for number, part in enumerate(parts(asked, 70), 1):
            shown = "\n".join(f"- {question['id']}: {question['question']}" for question in part)
            (folder / f"questions-{number}.md").write_text(
                spec("memory_search") + "\nBelow are questions of the person, each from a new chat. You know nothing about the person but what the "
                "question says. For each one, write the arguments of the one call of this tool that you make before you answer.\n\nThe result is one JSON "
                'object: `{"q001": {"query": "...", "other_words": ["..."]}}`. Every id is in it.\n\n' + shown + "\n", encoding="utf-8")
    elif what == "pairs":
        pairs = list(json.loads(Path(paths[0]).read_text("utf-8")).items())
        for number, part in enumerate(parts(pairs, 120), 1):
            shown = "\n".join(f"## {key}\nThere already: {pair['earlier']}\nJust saved: {pair['new']}\n" for key, pair in part)
            (folder / f"pairs-{number}.md").write_text(
                spec("memory_supersede") + "\nYou have just saved a note, and the answer named an older note on the same topic. For each pair below, "
                "decide by the description whether you call the tool (`replaces`) or not (`keeps`).\n\nThe result is one JSON object: "
                '`{"e001 > e002": "keeps"}`. Every pair is in it.\n\n' + shown, encoding="utf-8")
    else:
        for name, start in (("said.json", "messages"), ("asked.json", "questions"), ("pairs.json", "pairs")):
            target, found = HERE / name, {}
            if name == "pairs.json" and target.exists():
                found = json.loads(target.read_text("utf-8"))
            answers = sorted(folder.glob(f"{start}-*.json"))
            for answer in answers:
                found.update(json.loads(answer.read_text("utf-8")))
            if answers:
                target.write_text(json.dumps(dict(sorted(found.items())), ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
                print(name, len(found))


if __name__ == "__main__":
    main(*sys.argv[1:])
