"""Forgetting takes the note, wherever it lies, and each copy with the same text. It takes no word out of another note.

Until 0.6.3 every note that held one sentence of a forgotten one was gone too, without a word: the minutes
of last week, because the same three people were present. Eight rules for which words count were tried, and each
took ordinary notes or left a copy behind. So here each other note is asked for before and after, on every route,
and what is allowed to change is said without any look at sentences.
"""
from __future__ import annotations

import collections
import hashlib
import json
import os
import random
import re
import tempfile
import unittest
from pathlib import Path

import support  # noqa: F401 - puts the checkout on the path
from knowledgeos.init_vault import init_vault
from knowledgeos.memory import MemoryAPI, dispatch

COMPARE = Path(__file__).parent / "compare"


class Forgetting(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.addCleanup(self.folder.cleanup)
        root = Path(self.folder.name).resolve()
        before = {name: os.environ.get(name) for name in ("HOME", "KNOWLEDGEOS_STATE_DIR")}
        self.addCleanup(lambda: [os.environ.pop(name, None) if value is None else os.environ.__setitem__(name, value) for name, value in before.items()])
        os.environ.update(HOME=str(root / "home"), KNOWLEDGEOS_STATE_DIR=str(root / "state"))
        self.vault = root / "vault"
        init_vault(self.vault)
        self.api = MemoryAPI(self.vault)

    def ask(self, tool, **arguments):
        return dispatch(MemoryAPI(self.vault), tool, arguments)

    def save(self, text, **more):
        answer = self.ask("memory_capture", content=text, **more)
        self.assertTrue(answer.get("ok"), answer)
        return answer["path"]

    def write(self, name, text):
        path = self.vault / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
        return name

    def forget(self, path):
        answer = self.ask("memory_forget", path_or_id=path, expected_sha256=hashlib.sha256((self.vault / path).read_bytes()).hexdigest())
        self.assertTrue(answer.get("ok"), answer)
        return answer

    def body(self, path):
        answer = self.ask("memory_get_note", path_or_id=path)
        return answer.get("body", answer.get("error"))

    def given(self):
        """{path: what an assistant gets of it} of each note, and {(tool, path)} of each row that a tool lists."""
        from knowledgeos.indexer import iter_notes
        from knowledgeos.remembering import RememberingPolicy
        from test_draft_is_not_memory import RETURNS_NOTES

        policy, rows = RememberingPolicy(self.vault), set()

        def walk(tool, value):
            if isinstance(value, dict):
                if isinstance(value.get("path"), str):
                    rows.add((tool, value["path"]))
                value = list(value.values())
            for item in value if isinstance(value, list) else ():
                walk(tool, item)

        for tool, many in RETURNS_NOTES.items():
            if tool not in ("memory_search", "memory_session_start", "memory_breathe", "memory_bootstrap_context", "memory_related"):  # those give the best few
                for arguments in many:
                    walk(tool, self.ask(tool, **arguments))
        texts = {path.relative_to(self.vault).as_posix(): policy.read(path) for path in iter_notes(self.vault)}
        return {name: text for name, text in texts.items() if text is not None}, rows

    def forget_and_compare(self, name, copies=()):
        """Forget one note. Every other one is given as before, by its name and in each list; one can take a place that is free now."""
        texts, rows = self.given()
        answer = self.forget(name)
        gone = {name, *copies}
        now, listed = self.given()
        self.assertEqual(now, {other: text for other, text in texts.items() if other not in gone}, name)
        self.assertEqual({row for row in rows if row[1] not in gone} - listed, set(), name)
        self.assertEqual({row for row in listed if row[1] in gone}, set(), name)
        self.assertEqual(set(answer.get("also_forgotten", ())), set(copies))
        return answer

    def finds(self, question):
        return json.dumps(self.ask("memory_search", query=question)["ranked"], ensure_ascii=False)


class OtherNotes(Forgetting):
    def test_people_who_were_at_two_meetings_take_no_meeting_and_no_friends(self):
        friends = self.save("My best friends are Asha, Lena and Ravi.")
        shop = self.save("Team meeting of 26 January. Present: Asha, Lena and Ravi. We open the shop on 3 May.")
        secret = self.save("Team meeting of 19 January. Present: Asha, Lena and Ravi. Lena is pregnant and tells nobody else yet.")
        answer = self.forget_and_compare(secret)
        self.assertIn(friends, self.finds("Who are my best friends?"))
        self.assertIn(shop, self.finds("When do we open the shop?"))
        self.assertEqual(answer["still_says"], [{"text": "Present: Asha, Lena and Ravi", "paths": [shop]}, {"text": "Asha, Lena and Ravi", "paths": [friends]}])
        for people in ("Tomorrow I cook for Asha, Lena and Ravi.", "Dinner on Friday: Asha, Lena and Ravi", "Team meeting of 2 February. Present: Asha, Lena and Ravi. The lamp is broken."):
            self.assertTrue(self.ask("memory_capture", content=people).get("ok"), people)
        for again in ("Lena is pregnant and tells nobody else yet.", "Ravi: Lena is pregnant and tells nobody else yet"):
            self.assertFalse(self.ask("memory_capture", content=again).get("ok"), again)

    def series(self):
        """(name, text) of three notes of one kind, each with its own fact."""
        facts = ("The shop opens on 3 May.", "The lamp of the hall is broken.", "Otter pays for the boat.")
        minutes = "---\ntype: meeting\ntitle: Weekly minutes of the shop team\nattendees: [Asha, Lena, Ravi]\nplace_of_all: the room above the old bakery\n---\n\n# Weekly minutes of the shop team\n\nPresent: Asha, Lena, Ravi and Tom from the bank.\nWe meet in the room above the old bakery.\n\n## What was decided this week\n\n{0}\n"
        mail = "Hello Asha,\n\n{0}\n\nBest regards\nMaya Otter\nHead of sales at the Heron lamp company\nThis mail is only for the person it was written to.\n"
        daily = "# Day {1}\n\n## What am I thankful for today\n- The sun and the coffee in the morning.\n\n## What did I learn today\n{0}\n\nWeather: cloudy with some rain\n"
        thai = "บันทึกวันที่ {1} วันนี้อากาศดีมากและเราเดินไปที่สวนสาธารณะด้วยกัน {0} แล้วเราก็กลับบ้านไปกินข้าวเย็น\n"
        commas = "day {1}, we had coffee on the balcony in the morning sun, {0}, then we walked home along the river\n"
        for kind, form in (("minutes", minutes), ("mail", mail), ("daily", daily), ("thai", thai), ("commas", commas)):
            yield kind, [(f"{kind}/{day}.md", form.format(fact, day), fact) for day, fact in enumerate(facts, 1)]

    def test_forgetting_one_of_a_series_changes_no_other_one_and_no_later_one(self):
        for kind, notes in self.series():
            with self.subTest(kind=kind):
                for name, text, _fact in notes[:2]:
                    self.write(name, text)
                answer = self.forget_and_compare(notes[0][0])
                self.assertEqual({path for row in answer["still_says"] for path in row["paths"]}, {notes[1][0]})
                self.write(*notes[2][:2])
                for name, text, fact in notes[1:]:
                    self.assertIn(text.split("---\n")[-1].strip(), self.body(name))
                    self.assertIn(name, self.finds(fact))
                self.assertNotIn(notes[0][2], self.body(notes[0][0]))

    def test_a_label_that_names_the_forgotten_note_takes_no_note_away(self):
        """`project: Visa for Japan` in a decision, when the project note is forgotten: all its notes were refused."""
        for number, name in enumerate(("Visa for Japan", "Tax return 2026", "The house by the lake", "Mail from the landlord", "日本のビザ申請", "Переезд в Берлин весной")):
            keys = ("project", "related", "topics", "area", "category", "location", "people", "attendees", "aliases", "source", "client_of_mine")
            for key in keys:
                self.write(f"Work/{number} {key}.md", f"---\ntype: decision\nstatus: accepted\ntitle: Pay {number} for {key}\ncreated: 2026-12-28\nupdated: 2026-12-28\n{key}: {name}\n---\n\nWe pay 300 euros for the {key} of case {number}.\n")
            self.write(f"Work/{number} list.md", f"---\ntype: decision\ntitle: List {number}\ntags: [{name.replace(' ', '-')}]\nrelated:\n  - {name}\n---\n\nA list for case {number}.\n")
            self.write(f"{name}/Cabin {number}.md", f"# Cabin {number}\n\nThe key of case {number} is at the petrol station.\n")
            whole = self.write(f"{name}.md", f"---\ntype: project\ntitle: {name}\n---\n\n# {name}\n\nThe fee was paid by uncle number {number}.\n")
            with self.subTest(name=name):
                self.forget_and_compare(whole)
                self.assertTrue(self.ask("memory_capture", content=f"The next thing of case {number} is a stamp.", source=name, tags=[name]).get("ok"))

    def test_notes_that_say_little_of_their_own_stay(self):
        """A page of links, a day with other numbers, another person met at the same place, a sentence with more in it."""
        fact = "My brother Arjun lives in Toronto."
        for case, (first, *others) in enumerate((
                [f"{fact}\n", "My brother Arjun lives in Toronto and works for a bank there.\n", f"# Arjun\n\n{fact}\n\n- [[Toronto]]\n", f"{fact} 1984\n"],
                ["# Visa for Japan\n\nThe visa for Japan needs a photo of me.\n", "- [[Visa for Japan]]\n- [[The visa for Japan needs a photo of me]]\n"],
                ["---\ndate: 2026-12-01\n---\n\nBlood pressure in the morning: 120 over 80\n", "---\ndate: 2026-12-02\n---\n\nBlood pressure in the morning: 120 over 80\n", "---\ndate: 2026-12-01\n---\n\nBlood pressure in the morning: 130 over 80\n"],
                ["# Anna Otter\n\nMet at the book fair in Lisbon in the spring.\n", "# Bert Heron\n\nMet at the book fair in Lisbon in the spring.\n", "---\nphone: 555 01 02\n---\n\n# Anna Otter\n\nMet at the book fair in Lisbon in the spring.\n"],
                ["---\ntitle: Call the bank\n---\n\n- [x] done\n", "---\ntitle: Call the school\n---\n\n- [x] done\n", "---\ntitle: Call the bank\n---\n\n- [ ] done\n"])):
            names = [self.write(f"Small {case}/{number}.md", text) for number, text in enumerate([first, *others])]
            with self.subTest(first=first):
                self.forget_and_compare(names[0])
            for name in names:
                (self.vault / name).unlink()

    def test_a_rule_of_the_profile_that_a_note_says_too_stays(self):
        profile = self.vault / "People/Self.md"
        profile.write_text(profile.read_text(encoding="utf-8") + "\n## House rules\n\n- Always answer me in metric units.\n", encoding="utf-8")
        answer = self.forget(self.save("Always answer me in metric units."))
        self.assertIn("Always answer me in metric units.", json.dumps(self.ask("memory_self_get")))
        self.assertEqual(answer["still_says"], [{"text": "Always answer me in metric units", "paths": ["People/Self.md"]}])

    def test_a_person_who_writes_it_again_has_it_again(self):
        fact = "Lena is pregnant and tells nobody else yet."
        self.forget(self.save(fact))
        page = self.write("Concepts/Lena.md", f"# Lena\n\nShe likes green tea. {fact}\n")
        self.assertIn(fact, self.body(page))
        self.assertTrue(self.ask("memory_capture", content=f"On Monday we drank tea. {fact}").get("ok"))


class WhatTheAnswerNames(Forgetting):
    FACT = "Noor leaves the company in March, nobody else knows yet."

    def test_the_sentence_that_the_fewest_notes_say_stands_first(self):
        """A copy under another title was named only with `Present: Farid, Noor, Ingrid`, and nobody saw that it told the secret."""
        people = "Present: Farid, Noor, Ingrid"
        secret = self.write("Minutes/07.md", f"# 7 December\n\n{people}\n\n- {self.FACT}\n")
        copy = self.write("Minutes/copy.md", f"# Minutes of the team\n\n{people}\n\n- {self.FACT}\n")
        later = [self.write(f"Minutes/{day}.md", f"# {day} December\n\n{people}\n\n- New price list for {day}.\n") for day in range(14, 24)]
        answer = self.forget_and_compare(secret)
        self.assertEqual(answer["still_says"], [{"text": self.FACT.rstrip("."), "paths": [copy]}, {"text": people, "paths": later[:5], "more": 5}])
        self.assertIn("ask", answer)
        answer = self.forget_and_compare(copy)
        self.assertEqual([row["text"] for row in answer["still_says"]], [people])
        self.assertFalse(self.ask("memory_capture", content=self.FACT).get("ok"))

    def test_each_note_with_a_sentence_of_it_is_named_or_counted(self):
        facts = [f"The number of boat {number} in the long harbour is {number}7." for number in range(13)]
        first = self.write("Boats/all.md", "\n".join(facts) + "\n")
        others = [self.write(f"Boats/{number}.md", f"# Boat {number}\n\n{fact} It is green.\n") for number, fact in enumerate(facts)]
        answer = self.forget_and_compare(first)
        named = [path for row in answer["still_says"] for path in row["paths"]]
        self.assertEqual((len(named), answer["still_says_more"]), (10, 3))
        self.assertLess(set(named), set(others))
        self.assertLess(len(json.dumps(answer)), 6000)

    def test_a_short_sentence_inside_a_longer_one_is_named(self):
        """The person asks to forget `Lena is pregnant.`, and another note tells it with more words."""
        other = self.write("People/Lena.md", "# Lena\n\nMira says that Lena is pregnant and looks for a flat.\n")
        answer = self.forget_and_compare(self.save("Lena is pregnant."))
        self.assertEqual(answer["still_says"], [{"text": "Lena is pregnant", "paths": [other]}])

    def test_a_copy_is_named_every_time(self):
        for number, fact in enumerate((self.FACT, "Soy de Madrid", "Vegetarian", "私は京都に住んでいます。", "We had dinner.")):
            first, second = self.save(fact), self.save(fact)
            self.assertNotEqual(first, second)
            with self.subTest(fact=fact):
                self.forget_and_compare(first, copies=[second])

    def test_the_profile_stays_and_the_answer_says_how_it_changes(self):
        """`People/Self.md` was named with "ask whether to forget it too", and after the yes it was refused. In other words it was not named at all."""
        profile = self.vault / "People/Self.md"
        before = profile.read_text(encoding="utf-8")
        for line, said in (("- Allergic to penicillin and peanuts, tell every doctor.", "Allergic to penicillin and peanuts, tell every doctor."), ("- No penicillin!", "The red pills are bad for me.")):
            with self.subTest(line=line):
                profile.write_text(before.replace("\n## ", f"\n{line}\n\n## ", 1), encoding="utf-8")
                answer = self.forget(self.save(said))
                self.assertIn("`memory_propose_self_update`", answer["ask"])
                self.assertEqual("People/Self.md" in json.dumps(answer.get("still_says", "")), "peanuts" in line)
                self.assertIn(line[2:], json.dumps(self.ask("memory_self_get"), ensure_ascii=False))

    def test_a_note_with_the_text_of_the_profile_does_not_take_the_profile(self):
        text = (self.vault / "People/Self.md").read_text(encoding="utf-8")
        answer = self.forget(self.write("Archive/Self 2025.md", text))
        self.assertNotIn("also_forgotten", answer)
        self.assertNotIn("error", self.ask("memory_get_note", path_or_id="People/Self.md"))
        self.assertEqual(text, (self.vault / "People/Self.md").read_text(encoding="utf-8"))

    def test_the_notes_nearby_are_named_beside_those_with_the_same_sentence(self):
        """Three minutes with the same people filled the places, and the diary that told the secret in other words was not named."""
        people = "Present: Farid, Noor, Ingrid and the whole team of the harbour shop."
        secret = self.write("Minutes/07.md", f"# Weekly minutes of 7 December\n\n{people}\n\nNoor is expecting a baby in May.\n")
        for day in range(8, 20):
            self.write(f"Minutes/{day}.md", f"# Weekly minutes of {day} December\n\n{people}\n\nThe lamp number {day} is broken.\n")
        for number in range(40):
            self.write(f"Kitchen/{number}.md", f"# Page {number}\n\nThe kettle number {number} is for the kitchen of shop {number * 7}.\n")
        diary = self.write("Diary/walk.md", "# A walk\n\nWe walked for an hour. The baby of Noor comes soon.\n")
        self.assertIn(diary, [row["path"] for row in self.forget(secret)["same_topic"]])

    def test_a_value_that_the_forgotten_note_had_replaced_is_named(self):
        """Nobody gets it: it was replaced, and what replaced it is gone. Only `doctor` said so."""
        old, new = self.save("The rent is 900 euros a month."), self.save("The rent is 950 euros a month.")
        sha = {path: hashlib.sha256((self.vault / path).read_bytes()).hexdigest() for path in (old, new)}
        self.assertTrue(self.ask("memory_supersede", path_or_id=old, expected_sha256=sha[old], replacement_path_or_id=new, replacement_sha256=sha[new]).get("ok"))
        answer = self.forget(new)
        self.assertEqual(answer["was_replaced_by_it"], [old])
        self.assertIn("was_replaced_by_it", answer["ask"])
        self.assertNotIn("was_replaced_by_it", self.forget(self.save("The lamp is green.")))

    def test_a_private_note_that_says_it_too_is_not_named(self):
        self.write("Concepts/quiet.md", f"---\nprivacy: private\n---\n\n{self.FACT} She moves to Lund.\n")
        answer = self.forget(self.save(self.FACT))
        self.assertNotIn("quiet", json.dumps(answer))
        self.assertFalse(self.ask("memory_capture", content=self.FACT).get("ok"))

    def test_a_note_whose_name_says_it_is_named(self):
        other = self.write("Concepts/Noor leaves the company in March.md", "It is about the new chair.\n")
        answer = self.forget_and_compare(self.save("Noor leaves the company in March."))
        self.assertEqual([row["paths"] for row in answer["still_says"]], [[other]])


class TheNoteItself(Forgetting):
    """It stays forgotten wherever the person puts it, and so does each copy."""

    BY_HAND = "# Visit 5927\n\nMet on day 5927.\n\n<!-- later --> I live in Zeta5927 with two cats.\n\nThe chair was green and old.\n"

    def is_given(self, name):
        return "Zeta5927" in json.dumps([self.ask("memory_get_note", path_or_id=name), self.ask("memory_search", query="two cats"), self.ask("memory_session_start", task_hint="two cats")])

    def test_moved_renamed_tagged_or_copied(self):
        saved = self.vault / self.save("I live in Zeta5927 with two cats.")
        text = saved.read_text(encoding="utf-8")
        cases = [(self.BY_HAND, name, change) for name, change in (
            ("Archive/first.md", lambda text: text), ("Archive/another name.md", lambda text: text), ("Inbox/first 2.md", lambda text: text),
            ("Archive/first.md", lambda text: "#old\n" + text), ("Archive/new name.md", lambda text: "#old\n" + text), ("Archive/b.md", lambda text: text.replace("\n", "\r\n")),
            ("Archive/c.md", lambda text: "---\ntags: [old]\nupdated: 2027-01-01\n---\n\n" + text), ("Archive/first.md", lambda text: text + "\nI bought two lamps.\n"))]
        cases += [(text, "Archive/other.md", change) for change in (
            lambda text: text, lambda text: text.replace("tags: [", "tags: [old, "), lambda text: text.replace("title: ", "title: Old: "), lambda text: text + "\nI bought two lamps.\n")]
        for number, (text, name, change) in enumerate(cases):
            for keep in (False, True):
                if keep and change(text).count("lamps") + change(text).count("Old: "):
                    continue  # the person made a new note of a copy
                self.tearDown()
                self.doCleanups()
                self.setUp()
                with self.subTest(number=number, name=name, keep=keep):
                    first = self.write("Inbox/first.md", text)
                    self.assertTrue(self.is_given(first))
                    self.forget(first)
                    self.write(name, change(text))
                    if not keep:
                        (self.vault / first).unlink()
                    self.assertFalse(self.is_given(name))

    def test_the_day_that_a_program_writes_into_it_makes_no_other_note(self):
        """Each note program has its own name for it. A `date:` of the person is the day that the note is about, and makes another note."""
        words = "I live in Zeta5927 with two cats.\n"
        first = self.write("Inbox/first.md", f"---\nmood: good\ndate modified: 2026-12-01\n---\n\n{words}")
        names = [self.write(f"Archive/{number}.md", f"---\nmood: good\n{key}: 2027-01-01\n---\n\n{words}") for number, key in enumerate(
            ("date modified", "last_modified", "updated_at", "dateCreated", "Last Edited", "lastmod", "modified"))]
        other = self.write("Archive/other.md", f"---\nmood: good\ndate: 2027-01-01\n---\n\n{words}")
        self.assertEqual(self.forget(first)["also_forgotten"], names)
        self.assertIn("Zeta5927", self.body(other))

    def test_another_note_at_another_place_is_not_taken_for_a_note_that_was_deleted(self):
        """Every folder has a `Meeting.md` from one template. The forgotten one was deleted, and that says nothing about the others."""
        self.write("Templates/Meeting.md", "# Meeting\n\nWho was there and what did we say?\nWhat do we do until the next time?\n")
        form = "# Meeting\n\nWho was there and what did we say?\n{0}\nWhat do we do until the next time?\nWe met in the room above the bakery.\n"
        first, second = (self.write(f"{name}/Meeting.md", form.format(fact)) for name, fact in (("Heron", "Heron sells the boat."), ("Otter", "Otter buys a lamp.")))
        self.forget_and_compare(first)
        (self.vault / first).unlink()
        third = self.write("Badger/Meeting.md", form.format("Badger comes late."))
        self.assertIn("Otter buys a lamp.", self.body(second))
        self.assertIn("Badger comes late.", self.body(third))

    def said_by_doctor(self):
        import contextlib
        import io
        from knowledgeos.doctor import run_doctor

        said = io.StringIO()
        with contextlib.redirect_stdout(said):
            run_doctor(self.vault)
        return said.getvalue()

    def test_doctor_counts_it_and_its_copies(self):
        first = self.write("Inbox/first.md", self.BY_HAND)
        self.forget(first)
        self.assertNotIn("have the text of a forgotten note", self.said_by_doctor())
        self.write("Archive/I live in Zeta5927.md", self.BY_HAND)
        said = self.said_by_doctor()
        self.assertIn("2 note(s) are forgotten", said)
        self.assertRegex(said, r"1 of them have the text of a forgotten note[^#]*a file in Archive/ *\(?.*changed on")
        self.assertNotIn("Zeta5927", said)

    def test_doctor_tells_of_a_forgotten_file_that_was_written_on(self):
        """All its text can be new, and nobody gets it. `doctor` said only that one note is forgotten."""
        gone = self.write("Lists/presents.md", "A red kite for Noor.\n")
        self.forget(gone)
        self.assertNotIn("changed after that", self.said_by_doctor())
        self.write(gone, "The shelf needs four screws and a board of oak.\n")
        said = self.said_by_doctor()
        self.assertRegex(said, r"1 note\(s\) are forgotten\.\n +1 of them were changed after that[^#]*a file in Lists/")
        self.assertIn("another name", said)
        (self.vault / gone).rename(self.vault / "Lists/shelf.md")
        self.assertIn("four screws", self.body("Lists/shelf.md"))

    @unittest.skipIf(os.name == "nt" or not hasattr(os, "geteuid") or os.geteuid() == 0, "needs a file that its owner cannot read")
    def test_doctor_goes_on_when_a_forgotten_file_cannot_be_read(self):
        gone = self.write("Lists/presents.md", "A red kite for Noor.\n")
        self.forget(gone)
        (self.vault / gone).chmod(0)
        self.addCleanup((self.vault / gone).chmod, 0o600)
        self.assertIn("1 note(s) are forgotten", self.said_by_doctor())

    def test_doctor_names_a_note_that_still_says_it(self):
        """The answer to `memory_forget` is read once. 0.6.3 held such notes back, and the update gives them whole."""
        people = "Present: Asha, Lena and Ravi."
        for day in range(4):
            self.write(f"Minutes/{day}.md", f"{people}\nThe lamp number {day} is broken.\n")
        first = self.write("Inbox/first.md", f"{people}\nLena is pregnant and tells nobody else yet.\n")
        self.write("Concepts/Lena.md", "# Lena\n\nShe likes green tea. Lena is pregnant and tells nobody else yet.\n")
        self.forget(first)
        said = self.said_by_doctor()
        self.assertRegex(said, r"1 note\(s\) say a sentence of a note that you forgot[^#]*            Concepts/Lena\.md")
        self.assertNotIn("Minutes/", said)
        self.assertIn("4 other note(s) share a line with a note that you forgot", said)


class ACopy(Forgetting):
    def test_another_title_makes_another_note_also_by_one_sign(self):
        """Vowel signs and `+` were left out of the title, so `मीना` was `मोना` and `C++` was `C#`."""
        for first, second in (("C++", "C#"), ("मीना", "मोना"), ("Room 1.2", "Room 1.3"), ("Lena", "Lenä")):
            with self.subTest(first=first):
                gone, kept = (self.write(f"Pages/{name}.md", f"---\ntitle: \"{name}\"\n---\n\nMet at the book fair in the autumn.\n") for name in (first, second))
                self.assertNotIn("also_forgotten", self.forget_and_compare(gone))
                self.assertIn("book fair", self.body(kept))

    def test_a_long_note_does_not_slow_every_question(self):
        """Each of its sentences was looked for in a list, once for each other: 7 s before every prompt after forgetting a transcript of 10,000 words."""
        import time
        from knowledgeos.remembering import RememberingPolicy

        rnd = random.Random(7)
        words = ["".join(rnd.choices("abcdefghijklmnop", k=6)) for _ in range(4000)]
        self.forget(self.write("Talks/long.md", "\n".join(" ".join(rnd.choices(words, k=12)) + "." for _ in range(3500)) + "\n"))
        started = time.process_time()
        RememberingPolicy(self.vault)
        self.assertLess(time.process_time() - started, 1)


class ListsOfOlderVersions(Forgetting):
    def put(self, forgotten):
        """The list as an older version left it, signed. The new version runs in a new process."""
        from knowledgeos import remembering

        policy = remembering.RememberingPolicy(self.vault)
        with policy.lock():
            policy._sign({"version": 1, "superseded": {}, "forgotten": forgotten})
        remembering._LEARNED.clear()

    def entry(self, text, *sentences, **more):
        return {"sha256": hashlib.sha256(text.encode()).hexdigest(), "recorded_at": "2026-12-31T00:00:00+00:00",
                "fingerprints": [{"words": len(said.split()), "sha256": hashlib.sha256(said.encode()).hexdigest()} for said in sentences], **more}

    def test_a_note_that_an_older_version_held_back_for_a_sentence_is_whole_again(self):
        shop = self.save("Team meeting of 26 January. Present: Asha, Lena and Ravi. We open the shop on 3 May.")
        city = self.save("मेरे दादाजी हैदराबाद में पैदा हुए थे। मुझे चाय पसंद है।", title="दादाजी")
        before = {name: self.body(name) for name in (shop, city)}
        self.put({"Inbox/one.md": self.entry("gone", "present asha lena and ravi", "ह दर ब द")})
        self.assertEqual({name: self.body(name) for name in (shop, city)}, before)

    def test_its_notes_stay_forgotten(self):
        text = "# Visit\n\nI live in Zeta5927 with two cats.\n\n#home\n"
        first = self.write("Inbox/first.md", text)
        self.put({first: self.entry(text, "i live in zeta5927 with two cats")})
        self.assertNotIn("Zeta5927", json.dumps(self.ask("memory_get_note", path_or_id=first)))
        for name, now in (("Inbox/first 2.md", text), ("Archive/copy.md", "#old\n" + text)):
            self.ask("memory_search", query="cats")  # the first look at the vault after the update
            self.write(name, now)
            self.assertNotIn("Zeta5927", json.dumps([self.ask("memory_get_note", path_or_id=name), self.ask("memory_search", query="two cats")]))
        self.assertFalse(self.ask("memory_capture", content="I live in Zeta5927 with two cats.").get("ok"))

    def test_a_note_that_was_moved_before_the_update_stays_forgotten(self):
        text = "# Visit\n\nI live in Zeta5927 with two cats.\n"
        self.write("Archive/new name.md", "#old\n" + text)
        more = self.write("Archive/diary.md", "I live in Zeta5927 with two cats. The chair is green and old.\n")
        self.put({"Inbox/first.md": self.entry(text, "i live in zeta5927 with two cats")})
        self.assertNotIn("Zeta5927", json.dumps(self.ask("memory_get_note", path_or_id="Archive/new name.md")))
        self.assertIn("Zeta5927", self.body(more))

    def test_the_list_keeps_the_form_that_an_older_version_reads(self):
        """A computer with 0.6.3 gives no memory at all when the shared list has a field or a kind of digest that it does not know."""
        self.forget(self.save("Lena is pregnant and tells nobody else yet. Ravi: on the way"))
        for entry in json.loads((self.vault / ".knowledgeos/remembering-policy.json").read_text(encoding="utf-8"))["state"]["forgotten"].values():
            self.assertEqual(set(entry), {"sha256", "recorded_at", "fingerprints", "same"})
            self.assertEqual(set(entry["same"]), {"moment", "words", "size", "says"})
            for print_ in entry["fingerprints"]:
                (kind, width), = ((key, value) for key, value in print_.items() if key != "sha256")
                fewest, most = {"words": (2, 8), "characters": (4, 16), "alone": (1, 24)}[kind]
                self.assertTrue(fewest <= width <= most and re.fullmatch("[0-9a-f]{64}", print_["sha256"]), print_)

    def test_what_two_computers_forgot_is_held_back_on_both(self):
        from knowledgeos.remembering import RememberingPolicy, text_key

        first, second = ("# Visit\n\nI live in Zeta5927 with two cats.\n", "# Visit\n\nI live in Zeta5927 with two cats and a dog.\n")
        name = self.write("Inbox/first.md", first)
        self.forget(name)
        list_ = self.vault / ".knowledgeos/remembering-policy.json"
        other = json.loads(list_.read_text(encoding="utf-8"))["state"]
        other["forgotten"][name] = {**other["forgotten"][name], "fingerprints": [{"words": 8, "sha256": text_key(second)}]}
        list_.write_text(json.dumps(other), encoding="utf-8")
        for place, text in (("Archive/a.md", first), ("Archive/b.md", second)):
            self.write(place, text)
            self.assertIsNone(RememberingPolicy(self.vault).read(self.vault / place), place)


class SavedAgain(Forgetting):
    def test_what_stood_behind_a_name_is_known_behind_another(self):
        self.forget(self.write("Inbox/talk.md", "# Talk\n\nMira: Maya lives upstairs with her dog\n"))
        for again in ("Anna: Maya lives upstairs with her dog", "Maya lives upstairs with her dog.", "2026-12-28: Maya lives upstairs with her dog"):
            self.assertFalse(self.ask("memory_capture", content=again).get("ok"), again)

    def test_a_word_with_vowel_signs_is_one_word(self):
        """`हैदराबाद` counted as four words, so a city hid every note about it."""
        for first, other, later in (
                ("नौकरी का इंटरव्यू, जगह: हैदराबाद। मैं फेल हो गया।", "मेरे दादाजी हैदराबाद में पैदा हुए थे।", "कल मैं हैदराबाद जा रहा हूँ।"),
                ("नोकरीची मुलाखत, ठिकाण: हैदराबाद। मी नापास झालो।", "माझे आजोबा हैदराबादमध्ये जन्मले होते आणि हैदराबाद सुंदर आहे।", "उद्या मी हैदराबाद पाहणार आहे।"),
                ("চাকরির সাক্ষাৎকার, জায়গা: হায়দ্রাবাদ। আমি ফেল করেছি।", "আমার দাদু হায়দ্রাবাদ শহরে জন্মেছিলেন।", "কাল আমি হায়দ্রাবাদ যাচ্ছি।"),
                ("வேலை நேர்காணல், இடம்: ஹைதராபாத். நான் தோல்வியடைந்தேன்.", "என் தாத்தா ஹைதராபாத் நகரில் பிறந்தார்.", "நாளை நான் ஹைதராபாத் செல்கிறேன்."),
                ("مقابلة عمل، المكان: مُحَمَّدِيَّة. لم أنجح هذه المرة.", "وُلد جدي في مُحَمَّدِيَّة قديما.", "غدا أسافر إلى مُحَمَّدِيَّة مع أختي.")):
            with self.subTest(first=first):
                gone, _kept = self.save(first), self.save(other)
                self.assertNotIn("still_says", self.forget_and_compare(gone))
                self.save(later)
                self.assertFalse(self.ask("memory_capture", content=first).get("ok"))

    def test_the_answer_says_which_sentence_and_the_rest_can_be_saved(self):
        self.forget(self.save("Lena is pregnant and tells nobody else yet."))
        answer = self.ask("memory_capture", content="We drank tea. Lena is pregnant and tells nobody else yet. Her cat is called Otter.")
        self.assertIn("It is sentence 2 of 3", answer["error"])
        self.assertNotIn("pregnant", json.dumps(answer))
        self.assertTrue(self.ask("memory_capture", content="We drank tea. Her cat is called Otter.").get("ok"))

    def test_what_another_note_says_can_be_saved_however_it_stands_there(self):
        """A save without a title gets one, and a long sentence is cut for it. That piece stood alone in no other note, so the save was refused."""
        for fact, other in (("Marketing spend is capped at eighteen thousand dollars and split between podcasts and fairs.", "{}"),
                            ("العميل الرئيسي شركة النخيل للتوريدات يطلب إرسال الفواتير الشهرية بصيغة PDF قبل اليوم الخامس من كل شهر.", "{}"),
                            ("Lena is pregnant.", "Mira says that {} That is good."), ("Mira: Maya lives upstairs", "I think that {} with her dog.")):
            with self.subTest(fact=fact):
                self.forget(self.save(fact))
                self.assertFalse(self.ask("memory_capture", content=f"{fact}\n\nThe lamp came on Friday.").get("ok"))
                self.write("Research/other.md", f"# Other\n\n{other.format(fact)}\n")
                self.save(f"{fact}\n\nThe lamp came on Friday.")

    def test_a_title_is_a_name_and_can_be_used_again(self):
        self.forget(self.write("Projects/visa.md", "---\ntitle: Visa for Japan\n---\n\n# Visa for Japan\n\nThe fee was paid by my uncle in cash.\n"))
        self.assertTrue(self.ask("memory_capture", title="Visa for Japan", content="It is valid until May.").get("ok"))
        self.assertFalse(self.ask("memory_capture", title="Visa for Japan", content="The fee was paid by my uncle in cash.").get("ok"))
        self.forget(self.write("Projects/city.md", "# हैदराबाद यात्रा\n\nटिकट मेरे चाचा ने नकद में खरीदा।\n"))  # two words, and nine pieces without their vowel signs
        self.assertTrue(self.ask("memory_capture", title="हैदराबाद यात्रा", content="हम मई में जाएँगे।").get("ok"))

    def test_no_summary_no_draft_and_no_goal_keeps_it(self):
        said = "Mira is moving to Lisbon in the spring"
        kept = self.save("Mira has a green boat.")
        chat = self.ask("memory_session_start", task_hint=f"{said}, so plan the week")["session_id"]
        self.forget(self.save(f"{said}."))
        for tool, arguments in (("memory_session_end", {"session_id": chat, "summary": f"We forgot this: {said}."}), ("memory_propose_self_update", {"section": "Identity", "proposed_markdown": f"- {said}", "summary": "a fact", "rationale": "said so"}),
                                ("memory_propose_note_update", {"path_or_id": kept, "summary": "more", "patch_markdown": f"{said}."}), ("memory_capture", {"content": "A question about her.", "questions": [f"Is it true that {said}?"]})):
            with self.subTest(tool=tool):
                self.assertIn("asked to forget", json.dumps(self.ask(tool, **arguments)))
        self.assertNotIn("moving to Lisbon", "".join(path.read_text(encoding="utf-8", errors="replace") for path in (self.vault / ".knowledgeos").rglob("*.json")))


class WhatTheReferenceSays(Forgetting):
    """Each entry of the two lists in "Forgetting" stands here word for word with examples: a forgotten note, and what an assistant wants to save."""

    PUNE = "I live with my two cats in a small flat in Pune."
    KNOWN = {
        "in other capitals and with other signs around it, in bold or as a link": [
            (PUNE, "i live with my two cats in a SMALL flat in pune!"), (PUNE, "**I live with my two cats in a small flat in Pune**"),
            (PUNE, "«I live with my two *cats* in a small flat in Pune»"), (PUNE, "I live with my two [cats](https://example.org/cats) in a small flat in Pune."), ("I live in Pune.", "I LIVE in **Pune**!")],
        "behind a date, a tick box, a bullet or a name, as a quotation, in a table, in a comment, in the metadata and as the title": [
            (said, form.format(said.rstrip("."))) for said in (PUNE, "I live in Pune.") for form in (
                "2026-12-28: {0}.", "- [x] {0}.", "- {0}", "Anna: {0}.", "> {0}.", "| {0} | x |", "<!-- {0} -->", "<!-- later --> {0}.", "---\nsummary: {0}\n---\n", "# {0}", "---\ntitle: {0}\n---\n")
            if not (said == "I live in Pune." and form.startswith("Anna"))] + [("Maya now lives upstairs.", "Anna: Maya now lives upstairs."), ("I earn 4200 euros.", "2026-12-30: I earn 4200 euros.")],
        "broken over two lines": [(PUNE, "I live with my two cats in a small flat\nin Pune."), (PUNE, "> I live with my two cats in a\n> small flat in Pune."), ("I live in Pune.", "I live in\nPune.")],
        "by eight words in a row, also inside another sentence": [(PUNE, "Since May I live with my two cats in a small flat near the river.")],
    }
    NOT_KNOWN = {
        'in other words ("My home is in Pune" for "I live in Pune")': [("I live in Pune.", "My home is in Pune.")],
        'inside a longer sentence, when it has fewer than five words ("We had dinner") or stood beside other words on its line ("Mira: Maya lives upstairs")': [
            ("We had dinner.", "We had dinner with Jonas at the sea."), ("Mira: Maya lives upstairs", "I think that Maya lives upstairs with her dog.")],
        'three words behind a name ("Mira: Lena is pregnant" for "Lena is pregnant")': [("Lena is pregnant.", "Mira: Lena is pregnant")],
        'two words ("Next steps"), a title or a heading of fewer than five words and a table cell of fewer than four, when the note holds something longer': [
            ("# Visa for Japan\n\nThe pump is broken since Friday.", "Visa for Japan"),
            ("The pump is broken since Friday.\n\nNext steps", "Next steps"), ("The pump is broken since Friday.\n\n## What we do next\n", "## What we do next"),
            ("The pump is broken since Friday.\n\n| on the way | x |\n", "| on the way | y |")],
        "a line of a template, and a sentence that another of your notes says": [
            ("What did I learn on this day?\n\nJonas is ill.", "What did I learn on this day?"), ("We meet in the room above the bakery.\n\nJonas is ill.", "We meet in the room above the bakery.")],
        'the name of a client or a person on a page of their own or in a list ("Client: IBM India Ltd")': [
            ("The pump is broken since Friday.\n\nClient: IBM India Ltd", "---\ntitle: IBM India Ltd\n---\n# IBM India Ltd"), ("The pump is broken since Friday.\n\nMet: Anna Maria Weber", "- Anna Maria Weber\n- Mira")],
    }

    def saved_again(self, forgotten, text):
        """Whether a text is saved after a note was forgotten, and the same text in a file of the person is given."""
        self.tearDown()
        self.doCleanups()
        self.setUp()
        self.write("Templates/Day.md", "# {{title}}\n\nWhat did I learn on this day?\n")
        self.write("Projects/room.md", "We meet in the room above the bakery. The rent is paid until May.\n")
        self.forget(self.write("Inbox/first.md", f"{forgotten}\n"))
        more = "The lamps for the attic came on Friday."
        saved = self.ask("memory_capture", content=f"{text}\n\n{more}").get("ok")
        name = self.write("Inbox/second.md", f"{text}\n\n{more}\n")
        self.assertEqual(self.body(name).strip(), (text.split("---\n")[-1].strip() + f"\n\n{more}").strip())
        return bool(saved)

    def test_each_entry_of_the_two_lists(self):
        reference = (Path(__file__).parents[1] / "docs/reference.md").read_text(encoding="utf-8").partition("## Forgetting")[2].partition("\n## ")[0]
        for opening, entries, known in (("is known again:", self.KNOWN, True), ("It is not known again:", self.NOT_KNOWN, False)):
            listed = [" ".join(entry.split()) for entry in re.split(r"(?m)^- ", reference.partition(opening)[2].partition("\n\n")[2].partition("\n\n")[0])[1:]]
            self.assertEqual(listed, list(entries))
            for entry, examples in entries.items():
                for forgotten, text in examples:
                    with self.subTest(entry=entry, forgotten=forgotten, text=text):
                        self.assertEqual(self.saved_again(forgotten, text), not known)


class AYear(Forgetting):
    def test_forgetting_any_note_of_a_year_changes_no_other_one(self):
        """317 notes in five languages, written by a model that had not seen the program."""
        from knowledgeos.remembering import RememberingPolicy

        year = [note["content"] for notes in json.loads((COMPARE / "said.json").read_text(encoding="utf-8")).values() for note in notes]
        names = [self.write(f"Year/{number}.md", text + "\n") for number, text in enumerate(year)]
        self.assertGreater(len(names), 250)
        before = {name: RememberingPolicy(self.vault).read(self.vault / name) for name in names}
        for name in random.Random(7).sample([name for name in names if before[name]], 40):
            self.assertNotIn("also_forgotten", self.forget(name))
            before[name] = None
            policy = RememberingPolicy(self.vault)
            self.assertEqual({other: policy.read(self.vault / other) for other in names}, before)

    def test_forgetting_any_note_of_a_random_vault_changes_no_other_one(self):
        """Notes put together from a few titles, lines and labels, so nearly each two of them have much in common."""
        from knowledgeos.remembering import RememberingPolicy

        names = ("Visa for Japan", "Weekly minutes of the shop team", "Lena", "Trip to Norway in summer 2027", "会議の記録", "बैठक का विवरण")
        lines = ("Present: Asha, Lena and Ravi.", "Lena is pregnant and tells nobody else yet.", "We had dinner.", "- [x] done", "120 over 80", "[[Visa for Japan]]", "| on the way | x |", "<!-- later -->",
                 "## What was decided this week", "田中さんは三月に会社を辞めます。", "रवि अगले महीने दिल्ली जा रहा है।", "#home", "Slept well", "> Best regards, Maya Otter", "1. The lamp of the hall is broken, as I said before.")
        keys = ("project", "title", "source", "related", "summary", "people", "phone", "date")
        said = lambda text: (re.sub(r"(?m)^(title|project|source): .*\n", "", text))  # noqa: E731
        for seed in range(12):
            rnd = random.Random(seed)
            notes = {}
            for number in range(24):
                metadata = "".join(f"{key}: {rnd.choice(names + lines[:3])!r}\n" for key in rnd.sample(keys, rnd.randint(0, 3)))
                text = (f"---\n{metadata}---\n\n" if metadata else "") + (f"# {rnd.choice(names)}\n\n" if rnd.random() < 0.5 else "") + "\n".join(rnd.sample(lines, rnd.randint(1, 4))) + "\n"
                notes[self.write(f"{rnd.choice(names)}/{rnd.choice(names)} {number}.md", text)] = text
            policy = RememberingPolicy(self.vault)
            before = {name: policy.read(self.vault / name) for name in notes}
            for name in rnd.sample(sorted(notes), 6):
                if before[name] is None:
                    continue
                gone = set(self.forget(name).get("also_forgotten", ()))
                policy = RememberingPolicy(self.vault)
                with self.subTest(seed=seed, name=name):
                    self.assertEqual({other for other in notes if policy.read(self.vault / other) != before[other]}, gone | {name})
                    for copy in gone:
                        self.assertEqual(said(notes[copy]).replace("#home", "").split(), said(notes[name]).replace("#home", "").split())
                for other in gone | {name}:
                    before[other] = None
            for name in notes:
                (self.vault / name).unlink()


if __name__ == "__main__":
    unittest.main()
