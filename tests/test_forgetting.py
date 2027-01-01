"""Forgetting takes the note and its plain copies, and nothing that another note says of its own.

Until 0.6.3 every note that held one sentence of a forgotten one was gone too, without a word: the minutes
of last week, because the same three people were present. The simulator had the same idea of forgetting, so
it never reported it. Here each other note is asked for before and after.
"""
from __future__ import annotations

import hashlib
import io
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
MARK = "(forgotten)"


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

    def finds(self, question):
        return json.dumps(self.ask("memory_search", query=question)["ranked"], ensure_ascii=False)


class OtherNotes(Forgetting):
    def test_people_who_were_at_two_meetings_take_no_meeting_and_no_friends(self):
        friends = self.save("My best friends are Asha, Lena and Ravi.")
        shop = self.save("Team meeting of 26 January. Present: Asha, Lena and Ravi. We open the shop on 3 May.")
        secret = self.save("Team meeting of 19 January. Present: Asha, Lena and Ravi. Lena is pregnant and tells nobody else yet.")
        before = {path: self.body(path) for path in (friends, shop)}
        answer = self.forget(secret)
        for path, body in before.items():
            self.assertEqual(self.body(path), body)
        self.assertIn(friends, self.finds("Who are my best friends?"))
        self.assertIn(shop, self.finds("When do we open the shop?"))
        self.assertTrue(self.ask("memory_capture", content="Tomorrow I cook for Asha, Lena and Ravi.").get("ok"))
        self.assertEqual([row["path"] for row in answer["still_says"]], [shop])
        self.assertIn("Present: Asha, Lena and Ravi.", answer["still_says"][0]["text"])
        for again in ("Lena is pregnant and tells nobody else yet.", "Ravi: Lena is pregnant and tells nobody else yet"):
            self.assertFalse(self.ask("memory_capture", content=again).get("ok"), again)
        for people in ("Dinner on Friday: Asha, Lena and Ravi", "Photo of the day: Asha, Lena and Ravi at the sea."):
            self.assertTrue(self.ask("memory_capture", content=people).get("ok"), people)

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
                gone, kept = self.save(first), self.save(other)
                before = self.body(kept)
                self.forget(gone)
                self.assertEqual(self.body(kept), before)
                self.save(later)
                self.assertFalse(self.ask("memory_capture", content=first).get("ok"))

    def series(self):
        """(name, text) of three notes of one kind, each with its own fact."""
        facts = ("The shop opens on 3 May.", "The lamp of the hall is broken.", "Otter pays for the boat.")
        minutes = "---\ntype: meeting\ntitle: Weekly minutes of the shop team\nattendees: [Asha, Lena, Ravi]\nplace_of_all: the room above the old bakery\n---\n\n# Weekly minutes of the shop team\n\nPresent: Asha, Lena, Ravi and Tom from the bank.\nWe meet in the room above the old bakery.\n\n## What was decided this week\n\n{0}\n"
        mail = "Hello Asha,\n\n{0}\n\nBest regards\nMaya Otter\nHead of sales at the Heron lamp company\nThis mail is only for the person it was written to.\n"
        daily = "# Day {1}\n\n## What am I thankful for today\n- The sun and the coffee in the morning.\n\n## What did I learn today\n{0}\n\nWeather: cloudy with some rain\n"
        for kind, form in (("minutes", minutes), ("mail", mail), ("daily", daily)):
            yield kind, [(f"{kind}/{day}.md", form.format(fact, day), fact) for day, fact in enumerate(facts, 1)]

    def test_forgetting_one_of_a_series_changes_no_other_one(self):
        for kind, notes in self.series():
            with self.subTest(kind=kind):
                for name, text, _fact in notes:
                    self.write(name, text)
                before = {name: self.body(name) for name, _text, _fact in notes}
                answer = self.forget(notes[0][0])
                for name, _text, fact in notes[1:]:
                    self.assertEqual(self.body(name), before[name])
                    self.assertIn(name, self.finds(fact))
                self.assertEqual({row["path"] for row in answer["still_says"]}, {name for name, _text, _fact in notes[1:]})
                self.assertNotIn(notes[0][2], self.body(notes[0][0]))

    def test_a_later_one_of_a_series_loses_a_line_at_most(self):
        for kind, notes in self.series():
            with self.subTest(kind=kind):
                self.write(*notes[0][:2])
                self.forget(notes[0][0])
                for name, text, fact in notes[1:]:
                    self.write(name, text)
                    self.assertIn(fact, self.body(name))
                    self.assertIn(name, self.finds(fact))
                    self.assertIn(MARK, self.body(name))
                    self.assertEqual((self.vault / name).read_text(encoding="utf-8"), text)

    def test_a_copy_goes_with_it_and_is_named(self):
        fact = "Lena is pregnant and tells nobody else yet."
        first, second = self.save(fact), self.save(fact)
        page = self.write("Concepts/Lena.md", f"# Lena\n\nShe likes green tea.\n{fact}\n")
        alone = self.write("Concepts/copy.md", f"# Copy\n\n{fact}\n")
        answer = self.forget(first)
        # The page says it too, and says more. So nothing of it goes by itself, and the assistant hears of it.
        self.assertEqual({row["path"] for row in answer["still_says"]}, {page, second, alone})
        answer = self.forget(page)
        self.assertEqual(set(answer["also_forgotten"]), {second, alone})
        self.assertNotIn("still_says", answer)
        self.assertNotIn("pregnant", self.finds("Is Lena pregnant?"))

    def test_eight_words_in_the_middle_of_two_sentences_make_no_copy(self):
        first = self.save("First day in Bilbao, we walked between the spirals of steel by Richard Serra in the big hall.")
        guide = self.save("A short guide to Bilbao: see the spirals of steel by Richard Serra in the morning, before the buses come.")
        before = self.body(guide)
        answer = self.forget(first)
        self.assertEqual(self.body(guide), before)
        self.assertEqual([row["path"] for row in answer["still_says"]], [guide])

    def test_a_sentence_that_is_written_later_goes_and_the_rest_stays(self):
        self.forget(self.save("Lena is pregnant and tells nobody else yet."))
        page = self.write("Concepts/Lena.md", "---\ntitle: Lena from the shop\nsummary: Lena is pregnant and tells nobody else yet\n---\n\n"
                          "She likes green tea. Lena is pregnant and tells nobody else yet. Her cat is called Otter.\n\n- Lena is pregnant and tells\n  nobody else yet.\n")
        body = self.body(page)
        self.assertNotIn("pregnant", json.dumps(self.ask("memory_get_note", path_or_id=page)))
        for kept in ("She likes green tea.", "Her cat is called Otter.", MARK):
            self.assertIn(kept, body)
        self.assertIn("green tea", self.finds("What does Lena like?"))
        self.assertNotIn("pregnant", self.finds("Is Lena pregnant?"))

    def test_a_name_that_is_the_forgotten_sentence_is_not_given_with_the_rest(self):
        self.write("Inbox/diary.md", "# Diary\n\nThe sparrows flew away.\n\nMira: Soy de Madrid\n")
        self.forget("Inbox/diary.md")
        page = self.write("Concepts/me.md", "---\ntitle: Soy de Madrid\n---\n\n# Soy de Madrid\n\nSoy de Madrid. I have a green boat.\n")
        answer = json.dumps(self.ask("memory_get_note", path_or_id=page))
        self.assertIn("green boat", answer)
        self.assertNotIn("Soy de Madrid", answer)

    def test_a_list_of_an_older_version_takes_a_line_and_no_note(self):
        """0.6.3 wrote down the line that several notes had."""
        digest = hashlib.sha256(b"present asha lena and ravi").hexdigest()
        digest_of_city = hashlib.sha256("ह दर ब द".encode()).hexdigest()
        ledger = {"version": 1, "superseded": {}, "forgotten": {"Inbox/one.md": {"sha256": "0" * 64, "recorded_at": "2026-12-31T00:00:00+00:00",
                  "fingerprints": [{"words": 5, "sha256": digest}, {"words": 4, "sha256": digest_of_city}]}}}
        shop = self.save("Team meeting of 26 January. Present: Asha, Lena and Ravi. We open the shop on 3 May.")
        city = self.save("मेरे दादाजी हैदराबाद में पैदा हुए थे। मुझे चाय पसंद है।", title="दादाजी")
        (self.vault / ".knowledgeos/remembering-policy.json").write_text(json.dumps(ledger), encoding="utf-8")
        self.assertIn("We open the shop on 3 May.", self.body(shop))
        self.assertNotIn("Present: Asha", self.body(shop))
        self.assertIn("मुझे चाय पसंद है", self.body(city))
        self.assertNotIn("हैदराबाद", self.body(city))

    def test_a_rule_of_the_profile_that_a_note_says_too_stays(self):
        profile = self.vault / "People/Self.md"
        profile.write_text(profile.read_text(encoding="utf-8") + "\n## House rules\n\n- Always answer me in metric units.\n", encoding="utf-8")
        answer = self.forget(self.save("Always answer me in metric units."))
        self.assertIn("Always answer me in metric units.", json.dumps(self.ask("memory_self_get")))
        self.assertIn("People/Self.md", [row["path"] for row in answer["still_says"]])

    def test_a_private_note_that_says_it_too_is_not_named(self):
        self.write("Concepts/quiet.md", "---\nprivacy: private\n---\n\nLena is pregnant and tells nobody else yet. She moves to Lund.\n")
        answer = self.forget(self.save("Lena is pregnant and tells nobody else yet."))
        self.assertNotIn("quiet", json.dumps(answer))
        self.assertFalse(self.ask("memory_capture", content="Lena is pregnant and tells nobody else yet.").get("ok"))

    def test_doctor_names_a_note_that_is_given_without_a_sentence(self):
        import contextlib
        import io
        from knowledgeos.doctor import run_doctor

        self.forget(self.save("Lena is pregnant and tells nobody else yet."))
        self.write("Concepts/Lena.md", "# Lena\n\nShe likes green tea.\nLena is pregnant and tells nobody else yet.\n")
        said = io.StringIO()
        with contextlib.redirect_stdout(said):
            run_doctor(self.vault)
        self.assertRegex(said.getvalue(), r"1 note\(s\) hold a sentence that you forgot[^#]*Concepts/Lena\.md  \(line 4\)")


class EveryRoute(Forgetting):
    def test_no_tool_no_hook_and_no_id_says_the_sentence(self):
        from knowledgeos import claude_hook
        from knowledgeos.ids import assign_ids_for_vault
        from test_draft_is_not_memory import RETURNS_NOTES

        said = "Mira is moving to Lisbon in the spring"
        self.forget(self.save(f"{said}."))
        for name, title, more in (("Projects/later.md", f"title: {said}\ntype: decision\nstatus: accepted\nreview_date: 2026-01-01\n", "other"),
                                  ("Projects/other.md", f"title: Lamps\ndescription: {said}\ntype: project\n", "later"), ("Archive/older.md", f"title: {said}\n", "other")):
            self.write(name, f"---\n{title}created: 2026-12-28\nupdated: 2026-12-28\n---\n\n# {said}\n\n{said}. The lamps for the attic came on Friday. See [[{more}]].\n")
        given = ""
        for tool, many in {**RETURNS_NOTES, "memory_get_note": [{"path_or_id": "Projects/later.md"}, {"path_or_id": "Archive/older.md", "task_hint": "lamps"}],
                           "memory_related": [{"path_or_id": name, "hops": 2} for name in ("Projects/later.md", "Projects/other.md")],
                           "memory_search": [{"query": "lamps for the attic"}, {"query": "Lisbon"}]}.items():
            for arguments in many:
                answer = self.ask(tool, **arguments)
                with self.subTest(tool=tool, arguments=arguments):
                    self.assertNotIn("error", answer)
                    answer.pop("query", None)
                    if tool == "memory_related":
                        self.assertIn("later.md", json.dumps(answer) if "later" not in arguments["path_or_id"] else "later.md")
                    self.assertNotIn("is moving", json.dumps(answer, ensure_ascii=False))
                given += json.dumps(answer)
        self.assertGreater(given.count("lamps for the attic"), 2)
        for event in ({"hook_event_name": "SessionStart", "source": "startup"}, {"hook_event_name": "UserPromptSubmit", "prompt": "where are the lamps for the attic"}):
            out = io.StringIO()
            self.assertEqual(claude_hook.main(["--vault", str(self.vault)], io.StringIO(json.dumps(event)), out), 0)
            self.assertNotIn("is moving", out.getvalue())
        assign_ids_for_vault(self.vault, write=True)
        ids = [line for name in ("Projects/later.md", "Projects/other.md", "Archive/older.md") for line in (self.vault / name).read_text(encoding="utf-8").splitlines() if line.startswith("id:")]
        self.assertTrue(ids)
        self.assertNotIn("lisbon", " ".join(ids).casefold())


class WhatTheReferenceSays(Forgetting):
    """Each entry of the two lists in "Forgetting" stands here word for word with examples: a forgotten note, and what is written later."""

    PUNE = "I live with my two cats in a small flat in Pune."
    KNOWN = {
        "in other capitals and with other signs around it, in bold or as a link": [
            (PUNE, "i live with my two cats in a SMALL flat in pune!"), (PUNE, "**I live with my two cats in a small flat in Pune**"),
            (PUNE, "«I live with my two *cats* in a small flat in Pune»"), (PUNE, "I live with my two [cats](https://example.org/cats) in a small flat in Pune."), ("I live in Pune.", "I LIVE in **Pune**!")],
        "behind a date, a tick box, a bullet or a name, as a quotation, in a table, in a comment, in the metadata and as the title": [
            (said, form.format(said.rstrip("."))) for said in (PUNE, "I live in Pune.") for form in (
                "2026-12-28: {0}.", "- [x] {0}.", "- {0}", "Anna: {0}.", "> {0}.", "| {0} | x |", "<!-- {0} -->", "<!-- later --> {0}.", "---\nsummary: {0}\n---\n", "# {0}", "---\ntitle: {0}\n---\n")
            if not (said == "I live in Pune." and form.startswith("Anna"))] + [("Maya now lives upstairs.", "Anna: Maya now lives upstairs.")],
        "broken over two lines": [(PUNE, "I live with my two cats in a small flat\nin Pune."), (PUNE, "> I live with my two cats in a\n> small flat in Pune.")],
        "by eight words in a row, also inside another sentence": [(PUNE, "Since May I live with my two cats in a small flat near the river.")],
    }
    NOT_KNOWN = {
        'in other words ("My home is in Pune" for "I live in Pune")': [("I live in Pune.", "My home is in Pune.")],
        'inside a longer sentence, when it has fewer than five words ("We had dinner") or stood beside other words on its line ("Mira: Maya lives upstairs")': [
            ("We had dinner.", "We had dinner with Jonas at the sea."), ("Mira: Maya lives upstairs", "I think that Maya lives upstairs with her dog.")],
        'two words ("Next steps"), a heading below the title of fewer than five words and a table cell of fewer than four, when the note holds something longer': [
            ("The pump is broken since Friday.\n\nNext steps", "Next steps"), ("The pump is broken since Friday.\n\n## What we do next\n", "## What we do next"),
            ("The pump is broken since Friday.\n\n| on the way | x |\n", "| on the way | y |")],
        "a line of a template, and a line that another of your notes had already when you forgot this one": [
            ("What did I learn on this day?\n\nJonas is ill.", "What did I learn on this day?"), ("We meet in the room above the bakery.\n\nJonas is ill.", "We meet in the room above the bakery.")],
        'the name of a client or a person on a page of their own or in a list ("Client: IBM India Ltd")': [
            ("The pump is broken since Friday.\n\nClient: IBM India Ltd", "---\ntitle: IBM India Ltd\n---\n# IBM India Ltd"), ("The pump is broken since Friday.\n\nMet: Anna Maria Weber", "- Anna Maria Weber\n- Mira")],
    }

    def later(self, forgotten, text):
        """What an assistant gets of a note that is written after the other one was forgotten, and whether the same text is saved."""
        self.tearDown()
        self.doCleanups()
        self.setUp()
        self.write("Templates/Day.md", "# {{title}}\n\nWhat did I learn on this day?\n")
        self.write("Projects/room.md", "We meet in the room above the bakery. The rent is paid until May.\n")
        self.forget(self.write("Inbox/first.md", f"{forgotten}\n"))
        more = "The lamps for the attic came on Friday."
        name = self.write("Inbox/second.md", f"{text}\n\n{more}\n")
        given = self.ask("memory_get_note", path_or_id=name)
        self.assertIn(more, given["body"])
        return json.dumps([given["frontmatter"], given["body"]], ensure_ascii=False), self.ask("memory_capture", content=f"{text}\n\n{more}").get("ok")

    def test_each_entry_of_the_two_lists(self):
        reference = (Path(__file__).parents[1] / "docs/reference.md").read_text(encoding="utf-8").partition("## Forgetting")[2].partition("\n## ")[0]
        for opening, entries, known in (("is known again:", self.KNOWN, True), ("It is not known again:", self.NOT_KNOWN, False)):
            listed = [" ".join(entry.split()) for entry in re.split(r"(?m)^- ", reference.partition(opening)[2].partition("\n\n")[2].partition("\n\n")[0])[1:]]
            self.assertEqual(listed, list(entries))
            for entry, examples in entries.items():
                for forgotten, text in examples:
                    with self.subTest(entry=entry, forgotten=forgotten, text=text):
                        given, saved = self.later(forgotten, text)
                        self.assertEqual(MARK in given or "---" in text and known, known, given)
                        self.assertEqual(bool(saved), not known)
                        if known:
                            self.assertNotIn("pune", given.casefold())


class ACopyWithMoreInIt(Forgetting):
    """A person tags a forgotten note, or writes something new into it. Nothing that it said before comes back with that."""

    SAID = ("I live in Zeta{0}", "Zeta{0} lives upstairs", "I am Zeta{0}", "Illness {0} is called quiet zeta fever", "मैं जीटा{0} में रहता हूं", "我和家人住在泽塔{0}", "ฉันอยู่ที่ซีตา{0}")
    PLACES = ("{0}.", "<!-- later --> {0}.", "<!-- {0} -->", "<!-- later\n{0}\n-->", "- [[Clinic]] {0}.", "See [[Clinic]] today. {0}.", "- [x] {0}.", "> {0}.", "| {0} | x |", "[^1]: {0}.",
              "- 2026-12-28 10:30 - {0}", "**Anna** (10:30): {0}.", "{0} #health", "{0} ^block1", "> [!note] {0}.", "{0}<br>More words", "# {0}", "- [{0}](https://example.org/z)")
    ADDED = ("#old\n{0}", "{0}\nI bought two lamps for the attic on Friday.\n", "---\ntags: [old]\n---\n{0}\n\nThe lamps are in the attic.\n")

    def test_no_sentence_comes_back_with_the_new_words(self):
        from knowledgeos.remembering import RememberingPolicy, _fingerprints, _Forgotten

        policy, given = RememberingPolicy(self.vault), []
        for number, said in enumerate(self.SAID):
            said = said.format(7000 + number)
            for place in (*self.PLACES, "In the long month of December we sat with all of my friends at the sea. {1}."):
                note = f"# Visit {number}\n\nMet on day {number}.\n\n{place.format(said, said.replace(' ', chr(10), 1))}\n"
                forgotten = _Forgotten(_fingerprints(note, policy._common()), policy._common)
                for added in ("{0}", *self.ADDED):
                    left = forgotten.left(added.format(note))
                    if said in " ".join((left or "").split()) or added == "{0}" and left is not None:
                        given.append((place.format(said, said), added, left))
        self.assertEqual(given, [])

    def test_a_forgotten_note_that_is_moved_and_tagged(self):
        path = self.write("Inbox/visit 592753.md", "# Visit 592753\n\nMet on day 592753.\n\n<!-- later --> I live in Zeta592753.\n")
        self.forget(path)
        (self.vault / "Archive").mkdir(exist_ok=True)
        self.write("Archive/visit 592753.md", "#old\n" + (self.vault / path).read_text(encoding="utf-8"))
        (self.vault / path).unlink()
        self.assertNotIn("Zeta592753", json.dumps(self.ask("memory_get_note", path_or_id="Archive/visit 592753.md")))


class AYear(Forgetting):
    def test_forgetting_any_note_of_a_year_changes_no_other_one(self):
        """317 notes in five languages, written by a model that had not seen the program.

        Each other note is given as before, or it goes along because it says nothing else, and then it is named.
        """
        from knowledgeos.remembering import RememberingPolicy

        year = [note["content"] for notes in json.loads((COMPARE / "said.json").read_text(encoding="utf-8")).values() for note in notes]
        names = [self.write(f"Year/{number}.md", text + "\n") for number, text in enumerate(year)]
        self.assertGreater(len(names), 250)
        before = {name: RememberingPolicy(self.vault).read(self.vault / name) for name in names}
        rnd, copies = random.Random(7), 0
        for name in rnd.sample([name for name in names if before[name]], 40):
            answer = self.forget(name)
            policy, gone = RememberingPolicy(self.vault), set(answer.get("also_forgotten", ()))
            changed = {other for other in names if other != name and before[other] and policy.read(self.vault / other) != before[other]}
            self.assertEqual(changed, gone, before[name])
            copies += len(gone)
            for other in (name, *gone):
                before[other] = None
        self.assertLess(copies, 3)


if __name__ == "__main__":
    unittest.main()
