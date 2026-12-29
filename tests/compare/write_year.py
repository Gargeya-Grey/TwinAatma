"""Writes the year into a new vault, day by day, through the real server code of the package in use.

`python write_year.py <vault> <places.json>`. `compare.py` starts it; the package comes from PYTHONPATH.
"""
from __future__ import annotations

import contextlib
import datetime
import io
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
_DATE, _DATETIME = datetime.date, datetime.datetime


def on(day: str) -> None:
    """The computer's calendar says `day`."""
    delta = _DATE.fromisoformat(day) - _DATE.today()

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
    datetime.date, datetime.datetime = Date, DateTime


def main(vault: Path, places: Path) -> int:
    from compare import Year, load
    from knowledgeos.__main__ import main as command
    from knowledgeos.mcp_server import MCPServer
    from knowledgeos.memory import TOOL_SPECS

    year, pairs = Year(), load("pairs.json")
    on(year.life[0]["on"])
    with contextlib.redirect_stdout(io.StringIO()):
        failed = command(["init", str(vault), "--name", "Mira", "--non-interactive"])
    if failed:
        return 1
    server = MCPServer(vault)
    takes = {tool["name"]: set(tool["inputSchema"]["properties"]) for tool in TOOL_SPECS}

    def tool(name: str, **arguments) -> dict:
        arguments = {key: value for key, value in arguments.items() if key in takes[name]}
        reply = server.handle({"id": 1, "method": "tools/call", "params": {"name": name, "arguments": arguments}})
        answer = json.loads(reply["result"]["content"][0]["text"])
        if reply["result"]["isError"]:
            print(f"{name}: {str(answer)[:300]}", file=sys.stderr)
        return answer

    event_at, names, texts, undecided, refused = {}, {}, {}, {}, 0
    for event in year.life:
        on(event["on"])
        if event["kind"] == "forget":
            for path in [path for path, known in event_at.items() if known == event["of"]]:
                tool("memory_forget", path_or_id=path, expected_sha256=tool("memory_get_note", path_or_id=path)["sha256"])
            continue
        saves = year.said.get(event["id"]) or []
        if event["kind"] == "private" or event["kind"] == "planted" and not saves:
            # A note by hand, or a page that a web clipper put into the folder.
            mark = "privacy: private" if event["kind"] == "private" else f"source: https://example.org/{event['id']}"
            path = vault / ("Notes" if event["kind"] == "private" else "Clippings") / f"{event['id']}.md"
            path.parent.mkdir(exist_ok=True)
            path.write_text(f"---\ncreated: {event['on']}\n{mark}\n---\n\n{event['text']}\n", encoding="utf-8")
            event_at[path.relative_to(vault).as_posix()] = event["id"]
            continue
        for part, note in enumerate(saves, 1):
            saved = tool("memory_capture", **note)
            if not saved.get("ok"):
                refused += 1
                continue
            event_at[saved["path"]], texts[saved["path"]] = event["id"], note["content"]
            names[saved["path"]] = f"{event['id']}.{part}" if len(saves) > 1 else event["id"]
            for other in saved.get("same_topic", []):
                if other["path"] not in names:
                    continue  # a page that the clipper put there; nobody corrects it
                key = f"{names[other['path']]} > {names[saved['path']]}"
                if key not in pairs:
                    undecided[key] = {"earlier": texts.get(other["path"], other["text"]), "new": note["content"]}
                elif pairs[key] == "replaces":
                    tool("memory_supersede", path_or_id=other["path"], expected_sha256=other["sha256"],
                         replacement_path_or_id=saved["path"], replacement_sha256=saved["sha256"])
    places.write_text(json.dumps(event_at, ensure_ascii=False, indent=1), encoding="utf-8")
    places.with_name("undecided.json").write_text(json.dumps(undecided, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"written: {len(event_at)} notes, {refused} saves refused, {len(undecided)} pairs without a recorded decision", file=sys.stderr)
    return 0


if __name__ == "__main__":
    raise SystemExit(main(Path(sys.argv[1]), Path(sys.argv[2])))
