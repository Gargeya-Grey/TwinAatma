"""An index that was updated note by note holds what a new index would hold.

A request writes only the notes that changed. A link is the hard part: a note that comes,
goes or gets another name changes where the links of other notes lead, and those notes did
not change.
"""
from __future__ import annotations

import contextlib
import hashlib
import io
import random
import shutil
import sqlite3
import unittest
from pathlib import Path

from support import TempVaultCase

from knowledgeos.doctor import run_doctor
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
            "text": sorted(conn.execute("SELECT path, title, body, tags, description, questions FROM notes_fts"), key=repr),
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

    def test_the_index_of_an_older_version_is_built_again_and_nothing_is_put_aside(self) -> None:
        """An update left a second file, named `corrupt`, in the vault of each person."""
        self.write("Concepts/ledger.md", "# Ledger\n\nThe ledger runs in Frankfurt.\n")
        self.ask()
        conn = sqlite3.connect(self.vault / "knowledge_index.db")
        conn.executescript("DROP TABLE notes_fts; CREATE VIRTUAL TABLE notes_fts USING fts5("
                           "path UNINDEXED, title, body, tags, description, tokenize='porter unicode61')")
        conn.close()
        told = io.StringIO()
        with contextlib.redirect_stdout(told):
            run_doctor(self.vault)
        self.assertNotIn("[ERROR]", told.getvalue())
        self.assertIn("older version", told.getvalue())
        self.assertIn("Frankfurt", str(MemoryAPI(self.vault).search("ledger")))
        self.assertEqual(list(self.vault.glob("*corrupt*")), [])
        self.assertEqual(rows(self.vault), self.new_index("copy"))

    def test_doctor_calls_a_broken_index_broken(self) -> None:
        self.ask()
        index = self.vault / "knowledge_index.db"
        index.unlink()
        with contextlib.closing(sqlite3.connect(index)) as conn:
            conn.executescript("CREATE TABLE notes (id INTEGER PRIMARY KEY); CREATE TABLE links (id INTEGER PRIMARY KEY);"
                               "CREATE VIRTUAL TABLE notes_fts USING fts5(body)")
        told = io.StringIO()
        with contextlib.redirect_stdout(told):
            self.assertNotEqual(run_doctor(self.vault), 0)
        self.assertIn("[ERROR] Index", told.getvalue())

    def test_after_any_changes_it_equals_a_new_index(self) -> None:
        for seed in range(4):
            with self.subTest(seed=seed):
                self.change_and_compare(random.Random(seed), f"copy-{seed}")

    def test_no_byte_of_what_left_the_memory_stays_in_the_file(self) -> None:
        """SQLite keeps a deleted row in the free part of its page, and a deleted word in its lists, until something is written over it."""
        ways = {
            "edited": lambda path: path.write_text("# Note\n\nThe pier is closed.\n", encoding="utf-8"),
            "a password beside it": lambda path: path.write_text("# Note\n\nThe password of the box, since May, is Zebrafink4711.\n", encoding="utf-8"),
            "marked": lambda path: path.write_text("---\nprivacy: private\n---\n\n# Note\n\nThe box has Zebrafink4711.\n", encoding="utf-8"),
            "deleted": Path.unlink,
            "forgotten": lambda path: self.memory.forget(path.relative_to(self.vault).as_posix(), hashlib.sha256(path.read_bytes()).hexdigest()),
        }
        for number in range(30):
            self.write(f"Concepts/other {number}.md", f"# Other {number}\n\nThe ledger number {number} runs in Frankfurt.\n")
        for name, change in ways.items():
            path = self.write(f"Projects/{name}.md", "# Note\n\nThe box has Zebrafink4711.\n")
            self.ask()
            index = self.vault / "knowledge_index.db"
            self.assertIn(b"zebrafink4711", index.read_bytes().lower())
            change(path)
            self.ask()
            with self.subTest(way=name):
                self.assertFalse([file.name for file in self.vault.glob("knowledge_index.db*") if b"zebrafink4711" in file.read_bytes().lower()])

    def test_nothing_that_was_put_into_the_file_outlives_a_new_index(self) -> None:
        """The digest covered the rows, so a trigger stayed and changed the rows that came next."""
        planted = {
            "a trigger that drops the new note":
                "CREATE TRIGGER t AFTER INSERT ON notes_fts_content WHEN NEW.c0 LIKE 'Inbox/%' BEGIN "
                "DELETE FROM notes WHERE path = NEW.c0; END",
            "a trigger that rewrites it":
                "CREATE TRIGGER t AFTER INSERT ON notes BEGIN UPDATE notes SET title = 'Else' WHERE id = NEW.id; END",
            "a rule that lets one note replace another": 
                "CREATE UNIQUE INDEX one ON notes(id * 0) WHERE path = 'Concepts/older.md' OR path LIKE '%antern_2%'",
            "a view": "CREATE VIEW extra AS SELECT path FROM notes",
            "a table": "CREATE TABLE extra (value TEXT)",
            "a table of SQLite's own": "CREATE TABLE extra (id INTEGER PRIMARY KEY AUTOINCREMENT)",
            "statistics": "ANALYZE",
            "a broken table that cannot be dropped":
                "CREATE VIRTUAL TABLE broken USING fts5(a); UPDATE broken_config SET v = 999 WHERE k = 'version'",
            "words taken out of the text index": "DELETE FROM notes_fts_data WHERE id > 10",
        }
        self.write("Concepts/older.md", "---\ntype: idea\n---\n\n# Older\n\nThe osprey nests by the quay.\n")
        self.ask()

        def objects() -> list:
            conn = sqlite3.connect(self.vault / "knowledge_index.db")
            try:
                return conn.execute("SELECT type, name, sql FROM sqlite_master ORDER BY type, name").fetchall()
            finally:
                conn.close()

        clean = objects()
        for number, (what, statement) in enumerate(planted.items()):
            with self.subTest(what):
                conn = sqlite3.connect(self.vault / "knowledge_index.db")
                try:
                    conn.executescript(statement)
                finally:
                    conn.close()
                saved = MemoryAPI(self.vault).capture(f"Lantern {number}", f"The lantern{number} hangs in the hall.")
                self.assertTrue(saved.get("indexed"), saved)
                self.assertEqual(objects(), clean)
                for word, path in ((f"lantern{number}", saved["path"]), ("osprey", "Concepts/older.md")):
                    found = MemoryAPI(self.vault).search(word)
                    self.assertIn(path, [row["path"] for row in found["ranked"]], (word, found))
                    self.assertEqual(len([row for row in rows(self.vault)["notes"] if path in row]), 1)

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
