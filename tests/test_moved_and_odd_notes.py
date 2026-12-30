"""What was decided about a note holds when the note gets another place, and for a note with any name.

A person tidies: files are moved, copied, renamed and named as they like. The memory keeps its
lists by the path of a note, so each of these is a way to lose what the list says.
"""
from __future__ import annotations

import os
import re
import shutil
import unittest

from test_todays_value import Answers, ChangedValues

ODD_NAMES = ("Projects/Summer.MD", "Projects/Party.Md", "Projects/Book: club.md", "Projects/back\\slash.md", "A: plans/one.md",
             "Projects/what? *now* \"yes\" <b>.md", "Projects/ leading.md", "Projects/two  spaces .md", "Projects/Büro 東京.md",
             "Projects/dots...md", "Projects/#tag [x](y).md", "Projects/-dash.md", "Projects/50%.md", "Projects/quote's.md", "Projects/tab\there.md")


REWRITTEN = {  # by another system, or by a program that edits metadata
    "with the line ends of Windows": lambda text: text.replace("\n", "\r\n"),
    "with a tag behind its last heading": lambda text: text.replace("## Links", "## Links #archive"),
    "with double quotes around the time": lambda text: re.sub(r"(?m)^timestamp: (.+)$", r'timestamp: "\1"', text),
    "with single quotes around the time": lambda text: re.sub(r"(?m)^timestamp: (.+)$", r"timestamp: '\1'", text),
    "with another form of the time": lambda text: re.sub(r"(?m)^timestamp: (.+)T(.+)Z$", r"timestamp:  \1 \2+00:00", text),
    "with milliseconds": lambda text: re.sub(r"(?m)^timestamp: (.+\.\d{3})\d+Z$", r"timestamp: \1Z", text),
    "with bold words": lambda text: re.sub(r"(Heron|Vegetarian)", r"**\1**", text),
    "without an end of the last line": lambda text: text.rstrip(),
    "with other signs of a list": lambda text: text.replace("\n- [", "\n* ["),
}


class MovedNotes(ChangedValues):
    """The tests of `ChangedValues` run again here with nothing moved; `load_tests` leaves them out."""

    def move(self, old: str, new: str, *, change=lambda text: text, keep: bool = False) -> str:
        target = self.vault / new
        target.parent.mkdir(parents=True, exist_ok=True)
        text = (self.vault / old).read_bytes().decode("utf-8")
        target.write_bytes(change(text).encode("utf-8"))
        shutil.copystat(self.vault / old, target)
        if not keep:
            os.unlink(self.vault / old)
        return new

    def assert_old(self, path: str, new: str, question: str = "train departs Chelsea") -> None:
        rows = self.rows(question)
        self.assertNotIn(path, [row["path"] for row in rows], "an old value is given as true")
        self.assertEqual([row["path"] for row in rows], [new], rows)
        self.assertIn("Chelsea", rows[0]["earlier"][0]["text"])
        self.assertEqual(sum("Chelsea" in row["text"] for row in rows[0]["earlier"]), 1, "the past is told twice")
        note = self.tool("memory_get_note", path_or_id=path)
        self.assertEqual((note.get("memory_status"), note.get("superseded_by")), ("historical", new), note)
        for name in ("memory_timeline", "memory_drift", "memory_session_start"):
            self.assertNotIn(f'"{path}"', str(self.tool(name)).replace("'", '"'), name)

    def test_an_old_value_stays_old_wherever_its_note_is_put(self):
        ways = {
            "moved": {},
            "moved by a program that corrects the links": {"change": lambda text: text.replace("(_Index.md)", "(../Inbox/_Index.md)")},
            "moved and given a tag": {"change": lambda text: text.replace("tags: [", "tags: [archive, ")},
            "moved and written on": {"change": lambda text: text.replace("\n## Links", "\nThat was long ago.\n\n## Links")},
            "moved and given a tag in the text": {"change": lambda text: text.replace("\n## Links", "\n#archive\n\n## Links")},
            "copied": {"keep": True},
            "copied and given a tag": {"keep": True, "change": lambda text: text.replace("tags: [", "tags: [archive, ")},
            "copied and given a tag in the text": {"keep": True, "change": lambda text: text.replace("\n## Links", "\n#archive #old/2026\n\n## Links")},
            "copied and given a tag at the end": {"keep": True, "change": lambda text: text + "\n#archive\n"},
            "copied and given a tag at the start": {"keep": True, "change": lambda text: text.replace("---\n\n# ", "---\n\n#archive\n# ", 1)},
            "copied by a program that corrects the links": {"keep": True, "change": lambda text: text.replace("(_Index.md)", "(../Inbox/_Index.md)")},
        }
        for number, (way, how) in enumerate(ways.items()):
            with self.subTest(way=way):
                if number:
                    self.tearDown()
                    self.setUp()
                old, new = self.values("The train departs from Chelsea station.", "The train departs from Leeds station.")
                self.assert_old(self.move(old["path"], "Archive/trip.md", **how), new["path"])

    def test_a_note_that_a_person_wrote_stays_old_when_it_is_moved(self):
        (self.vault / "Projects").mkdir(exist_ok=True)
        (self.vault / "Projects/trip.md").write_text("# Trip\n\nThe train departs from Chelsea station. See [[Map]].\n", encoding="utf-8")
        old, new = self.sha({"path": "Projects/trip.md"}), self.sha(self.save("The train departs from Leeds station."))
        self.replace(old, new)
        copy = self.move("Projects/trip.md", "Archive/copy.md", keep=True, change=lambda text: "#archive\n" + text)
        self.assert_old(copy, new["path"])
        os.unlink(self.vault / copy)
        moved = self.move("Projects/trip.md", "Archive/journey.md", change=lambda text: text.replace("[[Map]]", "[[Projects/Map|Map]] #archive"))
        self.assert_old(moved, new["path"])

    def test_a_note_that_a_person_wrote_stays_old_when_it_is_moved_and_written_on(self):
        (self.vault / "Projects").mkdir(exist_ok=True)
        (self.vault / "Projects/trip.md").write_text("# Trip\n\nThe train departs from Chelsea station.\n", encoding="utf-8")
        old, new = self.sha({"path": "Projects/trip.md"}), self.sha(self.save("The train departs from Leeds station."))
        self.replace(old, new)
        self.assert_old(self.move("Projects/trip.md", "Archive/trip.md", change=lambda text: text + "\nWe took it for three years.\n"), new["path"])

    def test_another_note_that_quotes_an_old_one_is_no_old_note(self):
        """The old note is gone. A diary holds its sentence, and a new note has its name."""
        (self.vault / "Projects").mkdir(exist_ok=True)
        (self.vault / "Projects/trip.md").write_text("# Trip\n\nThe train departs from Chelsea station.\n", encoding="utf-8")
        old, new = self.sha({"path": "Projects/trip.md"}), self.sha(self.save("The train departs from Leeds station."))
        self.replace(old, new)
        os.unlink(self.vault / "Projects/trip.md")
        for name, text in (("Diary/may.md", "I read: The train departs from Chelsea station.\n\nMira lost a tooth.\n"),
                           ("Other/trip.md", "# Trip\n\nThe ferry to Mira's island leaves at nine.\n")):
            (self.vault / name).parent.mkdir(exist_ok=True)
            (self.vault / name).write_text(text, encoding="utf-8")
            self.assertIn(name, [row["path"] for row in self.rows("Mira")])
            self.assertEqual(self.tool("memory_get_note", path_or_id=name)["memory_status"], "current")

    def test_a_note_that_was_made_from_an_old_one_is_no_old_note(self):
        """A person duplicates a note and writes the next value into the copy."""
        old, new = self.values("The train departs from Chelsea station.", "The train departs from Leeds station.")
        made = self.move(old["path"], "Projects/bus.md", keep=True, change=lambda text: text.replace("train", "bus").replace("Chelsea", "York"))
        self.assertIn(made, [row["path"] for row in self.rows("bus York")])
        self.assertEqual(self.tool("memory_get_note", path_or_id=made)["memory_status"], "current")

    def test_a_new_process_knows_where_the_new_value_lies(self):
        old, new = self.values("The train departs from Chelsea station.", "The train departs from Leeds station.")
        moved = self.move(new["path"], "Projects/trip.md")
        from knowledgeos import remembering

        for before in ("a new process", "a process that saw the old place"):
            with self.subTest(before):
                if before == "a new process":
                    remembering._SEEN.clear()
                self.assertEqual(self.tool("memory_get_note", path_or_id=old["path"]).get("superseded_by"), moved)
            self.rows("train")
            moved = self.move(moved, "Projects/journey.md")

    def test_the_new_value_answers_an_old_question_after_it_was_moved(self):
        old, new = self.values("The train departs from Chelsea station.", "The train departs from Leeds station.")
        moved = self.move(new["path"], "Projects/trip.md", change=lambda text: text.replace("(_Index.md)", "(../Inbox/_Index.md)"))
        self.assert_old(old["path"], moved)
        older = self.move(old["path"], "Archive/trip.md")
        self.assert_old(older, moved)
        self.move(moved, new["path"])  # and back again
        self.assert_old(older, new["path"])

    def test_a_note_that_was_rewritten_is_the_same_note(self):
        for way, change in REWRITTEN.items():
            for place, keep in ((None, False), ("Archive/x.md", False), ("Archive/x.md", True)):
                with self.subTest(way=way, place=place, keep=keep):
                    self.tearDown()
                    self.setUp()
                    old, _new = self.values("My dentist is Heron.", "My dentist is Otter.")
                    gone = self.sha(self.save("Vegetarian"))
                    self.assertTrue(self.tool("memory_forget", path_or_id=gone["path"], expected_sha256=gone["sha256"]).get("ok"))
                    for number, path in enumerate((old["path"], gone["path"])):
                        self.move(path, place.replace("x", str(number)) if place else path, keep=keep or not place, change=change)
                    self.assertEqual([row["path"] for row in self.rows("Heron")], [_new["path"]])
                    self.assertEqual(self.rows("Vegetarian"), [])

    def test_notes_of_one_day_are_not_one_note(self):
        """Older versions wrote the day alone. A program can make a whole time of it, and it is the same in each note."""
        for name, text in (("one", "Vegetarian"), ("two", "The boat is green."), ("old", "My dentist is Heron."), ("other", "The lamp is broken.")):
            (self.vault / f"Inbox/{name}.md").write_text(f"---\ntitle: {name}\ntimestamp: 2026-12-01T00:00:00.000Z\n---\n\n{text}\n", encoding="utf-8")
        gone = self.sha({"path": "Inbox/one.md"})
        self.assertTrue(self.tool("memory_forget", path_or_id=gone["path"], expected_sha256=gone["sha256"]).get("ok"))
        self.replace(self.sha({"path": "Inbox/old.md"}), self.sha(self.save("My dentist is Otter.")))
        for name in ("one", "old"):
            os.unlink(self.vault / f"Inbox/{name}.md")
        self.assertEqual([row["path"] for row in self.rows("boat")], ["Inbox/two.md"])
        self.assertEqual([row["path"] for row in self.rows("lamp")], ["Inbox/other.md"])

    def test_a_decision_of_an_older_version_goes_with_the_note_too(self):
        """Up to 0.6.1 an entry of the list held the path alone. It is completed before the person moves the note."""
        from knowledgeos import remembering

        old, new = self.values("My dentist is Heron.", "My dentist is Otter.")
        gone = self.sha(self.save("Vegetarian"))
        self.assertTrue(self.tool("memory_forget", path_or_id=gone["path"], expected_sha256=gone["sha256"]).get("ok"))
        policy = remembering.RememberingPolicy(self.vault)
        with policy.lock():
            policy._sign({**policy.signed, **{part: {path: {key: value for key, value in record.items() if "same" not in key}
                                                     for path, record in policy.signed[part].items()} for part in ("forgotten", "superseded")}})
        remembering._LEARNED.clear()
        self.rows("dentist")
        for number, path in enumerate((old["path"], gone["path"])):
            self.move(path, f"Archive/{number}.md", change=lambda text: text.replace("tags: [", "tags: [archive, "))
        self.assertEqual([row["path"] for row in self.rows("Heron")], [new["path"]])
        self.assertEqual(self.rows("Vegetarian"), [])
        self.assertEqual(remembering.RememberingPolicy(self.vault).trouble, [])

    def test_the_place_of_a_new_value_that_a_person_wrote_is_used_again(self):
        old, new = (self.vault / "Inbox" / f"{name}.md" for name in ("before", "now"))
        for path, name in ((old, "Tern"), (new, "Egret")):
            path.write_text(f"My optician is {name}.\n", encoding="utf-8")
        self.replace(self.sha({"path": "Inbox/before.md"}), self.sha({"path": "Inbox/now.md"}))
        new.write_text("My optician is Egret, near the harbour.\n", encoding="utf-8")  # written on where it lies
        self.assertEqual([row["path"] for row in self.rows("Tern")], ["Inbox/now.md"])
        new.write_text("My optician is Egret.\n", encoding="utf-8")
        self.move("Inbox/now.md", "Archive/now.md", change=lambda text: "#eyes\n" + text)
        new.write_text("The groceries are ready for pickup.\n", encoding="utf-8")
        self.assertEqual([row["path"] for row in self.rows("Tern")], ["Archive/now.md"])
        self.assertEqual(self.tool("memory_get_note", path_or_id="Inbox/before.md")["superseded_by"], "Archive/now.md")

    def test_a_copy_of_the_new_value_is_corrected(self):
        old, new = self.values("My tutor is Swan.", "My tutor is Crane.")
        copy = self.sha({"path": self.move(new["path"], "Archive/tutor.md", keep=True, change=lambda text: text.replace("tags: [", "tags: [old, "))})
        last = self.sha(self.save("I switched to Finch."))
        self.replace(copy, last)
        for name in ("Swan", "Crane"):
            row, = self.rows(name)
            self.assertEqual(row["path"], last["path"])
            self.assertIn(name, row["earlier"][0]["text"])

    def test_a_copy_with_another_sign_is_another_note(self):
        for text, other in (("The balance is +500 euros.", "The balance is -500 euros."), ("I learn C with Mira.", "I learn C++ with Mira."), ("Pay order #4532.", "Pay order #4533.")):
            with self.subTest(text=text):
                self.tearDown()
                self.setUp()
                old, _new = self.values(text, "That was settled in the harbour hall.")
                made = self.move(old["path"], "Projects/made.md", keep=True, change=lambda note: note.replace(text[:-1], other[:-1]))
                self.assertEqual(self.tool("memory_get_note", path_or_id=made)["memory_status"], "current")

    def test_a_value_changes_twice_and_each_note_is_moved_in_between(self):
        for tag in ("", "archive, "):
            with self.subTest(tag=tag):
                self.tearDown()
                self.setUp()
                old, new = self.values("The train departs from Chelsea station.", "The train departs from Leeds station.")
                moved = self.sha({"path": self.move(new["path"], "Projects/trip.md", change=lambda text: text.replace("tags: [", "tags: [" + tag))})
                last = self.sha(self.save("The tram leaves at the harbour."))
                self.replace(moved, last)
                for town, note in (("Chelsea", old["path"]), ("Leeds", moved["path"])):
                    row, = self.rows(f"train departs {town}")
                    self.assertEqual(row["path"], last["path"])
                    self.assertIn(town, row["earlier"][0]["text"])
                again = self.move(moved["path"], "Archive/trip.md")
                row, = self.rows("train departs Chelsea")
                self.assertEqual((row["path"], len(row["earlier"])), (last["path"], 2))
                self.assertEqual(self.tool("memory_get_note", path_or_id=again)["memory_status"], "historical")

    def test_another_note_at_the_old_place_of_a_note_is_another_note(self):
        """The person moves a note and gives its name to another one."""
        for which in (0, 1):
            for tag in ("", "archive, "):
                with self.subTest(which=which, tag=tag):
                    self.tearDown()
                    self.setUp()
                    notes = [self.sha(self.tool("memory_capture", title=f"Trip {town[0]}", content=f"The train departs from {town} station.")) for town in ("Chelsea", "Leeds")]
                    self.replace(*notes)
                    paths = [note["path"] for note in notes]
                    place, paths[which] = paths[which], "Projects/trip.md"
                    self.move(place, paths[which], change=lambda text: text.replace("tags: [", "tags: [" + tag))
                    (self.vault / place).write_text("The groceries are ready for pickup.\n", encoding="utf-8")
                    self.assert_old(*paths)
                    self.assertEqual([row["path"] for row in self.rows("groceries pickup")], [place])
                    self.assertEqual(self.tool("memory_get_note", path_or_id=place)["memory_status"], "current")
                    os.unlink(self.vault / paths[1])  # nothing true is left to say
                    self.assertNotIn("groceries", str(self.rows("train departs Chelsea")))

    def test_of_many_old_values_none_comes_back_when_all_are_moved(self):
        towns = ["Chelsea", "York", "Bath", "Hull", "Leeds"]
        saved = self.values(*(f"The train departs from {town} station." for town in towns))
        for note in saved[:-1]:
            self.move(note["path"], "Archive/" + os.path.basename(note["path"]))
        for town in towns[:-1]:
            row, = self.rows(f"train departs {town}")
            self.assertEqual(row["path"], saved[-1]["path"])
            self.assertIn(town, row["earlier"][0]["text"])

    def test_a_value_that_is_true_again_is_today_s(self):
        """The same words saved again are a new note, also on the same day and when the first one is gone."""
        for gone in (False, True):
            with self.subTest(gone=gone):
                self.tearDown()
                self.setUp()
                old, new = self.values("The train departs from Chelsea station.", "The train departs from Leeds station.")
                if gone:
                    os.unlink(self.vault / old["path"])
                again = self.sha(self.save("The train departs from Chelsea station."))
                self.assertEqual(self.tool("memory_get_note", path_or_id=again["path"])["memory_status"], "current")
                self.replace(new, again)
                row, = self.rows("where does the train depart")
                self.assertEqual(row["path"], again["path"])

    def test_a_note_that_was_moved_takes_no_other_correction(self):
        old, new = self.values("The train departs from Chelsea station.", "The train departs from Leeds station.")
        other = self.sha(self.save("The bus departs from York."))
        moved = self.sha({"path": self.move(old["path"], "Archive/trip.md")})
        answer = self.tool("memory_supersede", path_or_id=moved["path"], expected_sha256=moved["sha256"],
                           replacement_path_or_id=other["path"], replacement_sha256=other["sha256"])
        self.assertFalse(answer.get("ok"), answer)
        self.assert_old(moved["path"], new["path"])

    def test_a_forgotten_note_stays_forgotten_when_it_is_moved(self):
        saved = self.sha(self.save("Maya lives upstairs."))
        self.assertTrue(self.tool("memory_forget", path_or_id=saved["path"], expected_sha256=saved["sha256"]).get("ok"))
        self.move(saved["path"], "Archive/maya.md", change=lambda text: text.replace("tags: [", "tags: [archive, "))
        self.assertNotIn("upstairs", str(self.rows("Maya upstairs")))

    def test_a_forgotten_note_of_one_word_stays_forgotten_when_it_is_moved(self):
        for line in ("Vegetarian", "- Vegetarian", "Salary 900"):
            for keep in (False, True):
                with self.subTest(line=line, keep=keep):
                    self.tearDown()
                    self.setUp()
                    saved = self.sha(self.save(line))
                    self.assertTrue(self.tool("memory_forget", path_or_id=saved["path"], expected_sha256=saved["sha256"]).get("ok"))
                    self.move(saved["path"], "Archive/menu.md", keep=keep, change=lambda text: text.replace("tags: [", "tags: [archive, ") + "\n#old\n")
                    self.assertEqual(self.rows(line), [])


class NotesWithAnyName(Answers):
    def written(self):
        for name in ODD_NAMES:
            path = self.vault / name
            word = f"zebra{ODD_NAMES.index(name)}"
            try:
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text(f"The {word} concert is in the old harbour hall.\n", encoding="utf-8")
            except OSError:
                continue  # a name that this system does not have
            if [row["path"] for row in self.rows(word)] == [name]:  # what can be found can be decided about
                yield name, word

    def test_every_note_that_is_found_can_be_forgotten(self):
        names = [name for name, word in self.written()]
        self.assertGreater(len(names), 5 if os.name == "nt" else len(ODD_NAMES) - 2, names)
        for name in names:
            with self.subTest(name=name):
                note = self.sha({"path": name})
                answer = self.tool("memory_forget", path_or_id=name, expected_sha256=note["sha256"])
                self.assertTrue(answer.get("ok"), answer)
                self.assertEqual(self.rows(f"zebra{ODD_NAMES.index(name)}"), [])
        self.assertTrue(self.tool("memory_capture", content="The lists can still be read.").get("ok"))

    def test_every_note_that_is_found_can_be_corrected(self):
        for name, word in list(self.written()):
            with self.subTest(name=name):
                new = self.sha(self.save(f"The {word} concert moved to the station."))
                self.replace(self.sha({"path": name}), new)
                self.assertEqual([row["path"] for row in self.rows(word)], [new["path"]])


def load_tests(loader, standard, pattern):
    suite = unittest.TestSuite()
    for case in (MovedNotes, NotesWithAnyName):
        suite.addTests(case(name) for name in vars(case) if name.startswith("test"))
    return suite


if __name__ == "__main__":
    unittest.main()
