"""An index that was updated note by note holds what a new index would hold.

A request writes only the notes that changed. A link is the hard part: a note that comes,
goes or gets another name changes where the links of other notes lead, and those notes did
not change.
"""
from __future__ import annotations

import random
import shutil
import sqlite3
import unittest
from pathlib import Path

from support import TempVaultCase

from knowledgeos.memory import MemoryAPI

NAMES = ("Alpha", "beta plan", "Gamma", "회의 기록", "東京", "Élan", "note.v2", "ชาขิง")
FOLDERS = ("Concepts", "Projects", "Projects/deep")
TEXTS = ("The ledger runs in Frankfurt.", "私は毎週火曜日に東京の事務所で会議をします", "서울 회의는 화요일 입니다",
         "ฉันชอบดื่มชาขิงตอนเช้า", "```\n[[Alpha]] in a fence\n```", "Prix: 3 €  two  spaces\tand a tab")


def rows(vault: Path) -> dict[str, list]:
    """All that the index holds, without the row numbers."""
    conn = sqlite3.connect(vault / "knowledge_index.db")
    try:
        columns = [row[1] for row in conn.execute("PRAGMA table_info(notes)") if row[1] != "id"]
        return {
            "notes": sorted(conn.execute(f"SELECT {', '.join(columns)} FROM notes"), key=repr),
            "text": sorted(conn.execute("SELECT path, title, body, tags, description FROM notes_fts"), key=repr),
            "links": sorted(conn.execute("SELECT source, destination, raw_destination FROM links"), key=repr),
        }
    finally:
        conn.close()


class UpdatedIndex(TempVaultCase):
    def ask(self) -> None:
        answer = self.memory.search("ledger")
        self.assertFalse(answer.get("index_blocked") or answer.get("index_locked"), answer)

    def row_number(self, path: str) -> int:
        conn = sqlite3.connect(self.vault / "knowledge_index.db")
        try:
            return conn.execute("SELECT id FROM notes WHERE path = ?", (path,)).fetchone()[0]
        finally:
            conn.close()

    def new_index(self, name: str) -> dict[str, list]:
        copy = Path(self.vault).parent / name
        shutil.copytree(self.vault, copy, ignore=shutil.ignore_patterns("knowledge_index.db*", ".knowledgeos"))
        try:
            MemoryAPI(copy).search("ledger")
            return rows(copy)
        finally:
            shutil.rmtree(copy)

    def links_of(self, path: str) -> list[str]:
        return [destination for source, destination, _raw in rows(self.vault)["links"] if source == path]

    def setUp(self) -> None:
        super().setUp()
        self.memory = self.api()

    def test_a_new_note_is_the_target_of_an_older_link(self) -> None:
        self.write("Concepts/older.md", "# Older\n\nSee [[Harbour]] and [the pier](Pier.md).\n")
        self.ask()
        self.assertEqual(self.links_of("Concepts/older.md"), ["Harbour", "Pier.md"])
        self.write("Projects/Harbour.md", "# Harbour\n\nA quay.\n")
        self.write("Concepts/Pier.md", "# Pier\n\nA pier.\n")
        self.ask()
        self.assertEqual(self.links_of("Concepts/older.md"), ["Concepts/Pier.md", "Projects/Harbour.md"])
        (self.vault / "Projects/Harbour.md").unlink()
        self.ask()
        self.assertEqual(self.links_of("Concepts/older.md"), ["Concepts/Pier.md", "Harbour"])

    def test_after_any_changes_it_equals_a_new_index(self) -> None:
        for seed in range(4):
            with self.subTest(seed=seed):
                self.change_and_compare(random.Random(seed), f"copy-{seed}")

    def change_and_compare(self, rng: random.Random, copy: str) -> None:
        self.write("Concepts/still.md", "# Still\n\nNobody edits this note. See [[Alpha]].\n")
        self.ask()
        number = self.row_number("Concepts/still.md")

        def anywhere() -> str:
            return f"{rng.choice(FOLDERS)}/{rng.choice(NAMES)}.md"

        def link() -> str:
            name = rng.choice(NAMES)
            return rng.choice((f"[[{name}]]", f"[[{name}|other words]]", f"[[Projects/{name}#part]]",
                               f"[a link]({name.replace(' ', '%20')}.md)", f"[up](../Concepts/{name}.md)"))

        for _step in range(12):
            for _change in range(rng.randint(1, 3)):
                path, action = anywhere(), rng.choice(("write", "write", "write", "delete", "rename", "capture"))
                there = (self.vault / path).is_file()
                if action == "capture":
                    self.memory.capture(f"{rng.choice(TEXTS)} {rng.random()} {link()}")
                elif action == "delete" and there:
                    (self.vault / path).unlink()
                elif action == "rename" and there:
                    target = self.vault / anywhere()
                    target.parent.mkdir(parents=True, exist_ok=True)
                    (self.vault / path).replace(target)
                else:
                    head = rng.choice(("", f"---\ntype: decision\ntitle: {rng.choice(NAMES)}\ntags: [a, 회의]\n---\n\n"))
                    self.write(path, head + "\n\n".join((rng.choice(TEXTS), link(), rng.choice(TEXTS), link())) + "\n")
            self.ask()
        updated, new = rows(self.vault), self.new_index(copy)
        for table, expected in new.items():
            self.assertEqual(updated[table], expected, table)
        self.assertGreater(len(new["links"]), 5)
        self.assertEqual(self.row_number("Concepts/still.md"), number, "the whole index was built again")


if __name__ == "__main__":
    unittest.main()
