"""Behavioral checks for the approved local remembering policy."""
from __future__ import annotations

import hashlib
import json
import os
import re
from pathlib import Path
import random
import secrets
import shutil
import subprocess
import sys
import sqlite3
import unicodedata
import unittest
from unittest import mock

from knowledgeos.parser import split_frontmatter
from knowledgeos.memory import MemoryAPI


class RememberingPolicyTests(unittest.TestCase):
    def setUp(self):
        self.root = (Path(__file__).resolve().parents[1] / "work/gc-artifacts/.knowledgeos"
                     / "privacy-policy-controls" / secrets.token_hex(8))
        self.vault = self.root / "vault"
        (self.vault / "People").mkdir(parents=True)
        (self.vault / "People/Self.md").write_text("# Self\n\n## Heuristics\n\n_Unknown._\n", encoding="utf-8")
        self.before_self = (self.vault / "People/Self.md").read_bytes()
        self.saved_env = os.environ.get("KNOWLEDGEOS_STATE_DIR")
        os.environ["KNOWLEDGEOS_STATE_DIR"] = str(self.root / "gate-state")
        self.api = MemoryAPI(self.vault)

    def tearDown(self):
        if self.saved_env is None:
            os.environ.pop("KNOWLEDGEOS_STATE_DIR", None)
        else:
            os.environ["KNOWLEDGEOS_STATE_DIR"] = self.saved_env
        self.assertTrue(self.before_self == (self.vault / "People/Self.md").read_bytes(), "identity bytes changed")

    def test_allowed_capture_and_credential_refusal(self):
        allowed = self.api.capture("Project Rill", "For Rill, prefer short weekly review notes.")
        self.assertTrue(allowed.get("ok"))
        self.assertTrue("short weekly" in MemoryAPI(self.vault).get_note(allowed["path"])["body"])
        token = "sk-" + secrets.token_hex(24)
        refused = self.api.capture("Private service", "API key: " + token)
        self.assertFalse(refused.get("ok"), "credential capture must refuse before persistence")
        self.assertTrue(token not in json.dumps(refused), "refusal exposed excluded material")
        self.assertTrue(all(token.encode() not in path.read_bytes() for path in self.vault.rglob("*") if path.is_file()), "capture persisted excluded material")

    def test_a_sentence_of_a_forgotten_note_is_not_saved_again_wherever_it_stood(self):
        for said in ("My rare illness is called the zeta fever", "I live in zeta", "I am Zeta", "Soy de Zeta", "Stage Three Zeta Cancer", "zeta fever came back", "zeta lives upstairs", "The zeta changed"):
            self.forget_and_say_again(said)

    def test_a_line_that_only_says_where_or_how_hides_no_other_note(self):
        """`Status: on the way` of a forgotten note is no sentence about anybody."""
        for line in ("Status: on the way", "Place: in the office", "- [ ] Anna: at the station"):
            with self.subTest(line=line):
                words = line.rpartition(": ")[2]
                self.forget_one_of_two(f"# Rill\n\nThe rill pump is broken.\n\n{line}\n", f"# Sand\n\nThe parcel is {words} since Monday.\n", later=True)
                self.forget_one_of_two(f"# Rill\n\nThe rill pump is broken.\n\n{line}\n", f"# Sand\n\nThe parcel is **{words}** since Monday (\"{words}\").\n", later=True)

    def test_a_name_of_three_words_hides_no_other_note_that_holds_it(self):
        for line in ("Our client \u00abCaf\u00e9 Sierra Alta\u00bb orders roasted beans every second Monday.", "Client: Caf\u00e9 Sierra Alta", "Client: Bank of America",
                     "Client: IBM India Ltd", "Client: ACME Consulting Group", "Client: Tata Consultancy Services Limited",
                     "Paid **the blue door** for the lamps of last week.", "We met (Caf\u00e9 Sierra Alta) on Monday.", "Bank: Haus am See"):
            with self.subTest(line=line):
                name = next(name for name in ("Caf\u00e9 Sierra Alta", "Bank of America", "the blue door", "Haus am See",
                                         "IBM India Ltd", "ACME Consulting Group", "Tata Consultancy Services Limited") if name in line)
                self.forget_one_of_two(f"# Rill\n\nThe rill pump is broken.\n\n{line}\n", f"# Sand\n\nThe parcel for {name} is here.\n", later=True)

    def test_a_forgotten_sentence_of_three_words_comes_back_in_no_form(self):
        note = self.vault / "Inbox/diary.md"
        note.parent.mkdir(exist_ok=True)
        note.write_text("# Diary\n\nThe sparrows flew away.\n\nMira: Maya lost it\nMira: Soy de Madrid\n", encoding="utf-8")
        self.assertTrue(self.api.forget("Inbox/diary.md", hashlib.sha256(note.read_bytes()).hexdigest()).get("ok"))
        for said in ("Maya lost it", "Soy de Madrid"):
            for form in ("{0}", "{0}!", "- {0}", "**{0}**", "- [x] {0} #sad", "- [ ] {0}", "> {0}", "> [!note] {0}", "\"{0}\"", "<b>{0}</b>", "2026-12-30: {0}", "- 10:30 - {0}",
                         "Dec 30, 2026: {0}", "The boat is green. {0}. It rains.", "One line.\n{0}\nAnother line.", "# {0}\n\n{0}."):
                with self.subTest(said=said, form=form):
                    answer = self.api.capture("Copy", form.format(said))
                    self.assertFalse(answer.get("ok"), answer)
        for other in ("I think Maya lost it on Monday.", "We ate paella, a dish that is not soy de Madrid."):
            with self.subTest(other=other):
                self.assertTrue(self.api.capture("Another", other).get("ok"))

    def test_a_client_in_a_forgotten_diary_does_not_take_the_page_of_that_client(self):
        for name in ("IBM India Ltd", "ACME Consulting Group", "Tata Consultancy Services Limited", "Bank of America", "Haus am See", "Royal Bank of Scotland Group"):
            for line in (f"Client: {name}", f"Paid **{name}** for the lamps.", f"2026-12-28 {name} - paid"):
                with self.subTest(line=line):
                    page = f"---\ntitle: {name}\ntype: project\n---\n\n# {name}\n\nInvoices are paid on the first Friday.\n"
                    self.forget_one_of_two(f"# Rill\n\nThe rill pump is broken.\n\n{line}\n", page, later=True)
                    rows = MemoryAPI(self.vault).search("invoices first Friday")
                    self.assertIn("another one.md", json.dumps(rows))

    def test_a_person_in_a_forgotten_diary_does_not_take_a_list_of_persons(self):
        for name in ("Anna Maria Weber", "IBM India Ltd", "Tata Consultancy Services Limited"):
            for line in ("- {0}", "- **{0}**", "1. {0}", "{0}", "- [[{0}]]", "- [ ] {0}"):
                with self.subTest(name=name, line=line):
                    self.forget_one_of_two(f"# Rill\n\nThe rill pump is broken.\n\nMet: {name}\n", f"# Party\n\n{line.format(name)}\n- Otter GmbH\n- Mira\n", later=True)

    def test_a_sum_hides_no_other_note_that_holds_it(self):
        for line, other in (("Budget ceiling: CAD 34,000 | Planned start: January 12", "The kitchen costs CAD 34,000 in all."),
                            ("Budget: EUR 1.250.000,50", "The house costs EUR 1.250.000,50 in all."), ("Budget: CAD 34 000", "The kitchen costs CAD 34 000 in all."),
                            ("Budget: USD 34.50", "The cost is USD 34.50 for the show."), ("Budget: INR 1,50,000", "The hall costs INR 1,50,000 a day."),
                            ("Budget: INR 1,50,000", "## Hall\n\nINR 1,50,000\n\nThat is what the hall costs."), ("Rent: 1,250 euro per month", "The tram costs 49 euro per month.")):
            with self.subTest(line=line):
                self.forget_one_of_two(f"# Rill\n\nThe rill pump is broken.\n\n{line}\n", f"# Sand\n\n{other}\n", later=True)

    def forget_and_say_again(self, said):
        places = {
            "below the links": f"# Visit\n\nMet on Tuesday.\n\n## Links\n- [[Clinic]]\n\n## Private\n{said}.\n",
            "among the links": f"# Visit\n\nMet on Tuesday.\n\n## Links\n- [[Clinic]] {said}.\n",
            "in a comment": f"# Visit\n\nMet on Tuesday.\n\n<!-- {said} -->\n",
            "behind a comment": f"# Visit\n\nMet on Tuesday.\n\n<!-- later --> {said}.\n",
            "in the metadata": f"---\ntitle: Visit\nsummary: {said}\n---\n\nMet on Tuesday.\n",
            "under a key of their own": f"---\ntitle: Visit\nmy_state: {said}\n---\n\nMet on Tuesday.\n",
            **{f"in the metadata, as {form!r}": f"---\ntitle: Visit\n{form.format(said, *said.split(' ', 1))}\n---\n\nMet on Tuesday.\n" for form in (
                "remarks:\n  - all fine\n  - {0}", "remarks: [fine, '{0}', x]", "remarks: [fine,\n  {0},\n  x]", "remarks:\n  - [fine, {0}]", "app.items: [fine, {0}]", "x/y: [{0}, fine]", "a key of more than sixty signs, which some program wrote into a note: [fine, {0}]",
                "remarks: {{a: fine,\n  b: x, c: {0},\n  d: x}}", "remarks: [it's fine, {0}]", "remarks: [[fine, x], {0}]", "remarks:\n  - fine\n  - [x,\n    y, {0}, z]",
                "remarks: [fine, {0}] # not yet", "remarks: [fine, x] # {0}", "remarks:\n  - on: monday\n    also: [fine, {0}]", "remarks: {{a: {0}, b: c}}", "summary: |\n  {0}", "summary: >-\n  {1}\n  {2}",
                "summary: {1}\n  {2}", "log:\n  - on: monday\n    text: \"{0}\"", "# {0}", "project: x  # {0}", "summary: All fine. {0}.")},
            "in a comment of two lines": f"# Visit\n\nMet on Tuesday.\n\n<!-- later\n{said}\n-->\n",
            "in a link to a page": f"# Visit\n\nMet on Tuesday.\n\n- [{said}](https://example.org/z)\n",
            "behind words of an import": f"# Visit\n\nMet on Tuesday.\n\nImported from Italy. {said}.\n",
            "in a list": f"# Visit\n\n- Met on Tuesday.\n- [ ] {said}\n",
            "in a table": f"# Visit\n\n| a | b |\n|---|---|\n| {said} | x |\n",
            **{f"on a line, as {form!r}": f"# Visit\n\nMet on Tuesday.\n\n{form.format(said)}\n" for form in (
                "[^1]: {0}.", "- [x] {0}.", "1) {0}.", "a. {0}", "> [!note] {0}.", "\u2022 {0}.", "[1] {0}.", "**{0}.**", "*{0}*", "~~{0}~~", "==_{0}_==",
                "2026-12-28: {0}.", "- 2026-12-28 10:30 - {0}.", "10:30 {0}.", "28.12.2026 {0}", "12/28/2026: {0}", "Dec 28, 2026: {0}.", "(later) {0}.",
                "Anna: {0}.", "- **Note:** {0}.", "2026-12-28 Anna: {0}.", "**Anna** (10:30): {0}.", "Note\uff1a{0}.",
                "{0} ^block1", "{0} #health", "#health {0}.", "{0} [^1]", "{0} \u2705 2026-12-28", "{0} (10:30)", "<b>{0}</b>", "{0}<br>More words", "<p class='x'>{0}.</p>")},
            **{f"in a table, as {form!r}": f"# Visit\n\n| a | b |\n|---|---|\n| {form.format(said)} | x |\n" for form in ("2026-12-28: {0}.", "- [x] {0}", "{0}<br>More words")},
        }
        first, rest = said.split(" ", 1)
        places.update({f"with a sign inside, as {form!r}": f"# Visit\n\nMet on Tuesday.\n\n{form.format(first, rest)}.\n" for form in (
            "Mira: **{0}** {1}", "- [ ] *{0}* {1}", "Mira: \"{0}\" {1}", "Mira: [[{0}]] {1}", "2026-12-28 - ~~{0}~~ {1}")})
        for number, (place, text) in enumerate(places.items()):
            with self.subTest(place=place, said=said):
                word = f"zeta{sum(map(ord, said))}x{number}"
                name = f"Inbox/visit-{word}.md"
                note = self.vault / name
                note.parent.mkdir(exist_ok=True)
                note.write_text(re.sub("(?i)zeta", lambda found: found[0][0] + word[1:], text), encoding="utf-8")
                self.assertTrue(self.api.forget(name, hashlib.sha256(note.read_bytes()).hexdigest()).get("ok"))
                again = self.api.capture("Copy", re.sub("(?i)zeta", lambda found: found[0][0] + word[1:], said) + ".")
                self.assertFalse(again.get("ok"), again)

    def forget_one_of_two(self, first, second, *, later):
        """Two notes of one kind. The first is forgotten, before or after the second is written."""
        self.tearDown()
        self.setUp()
        paths = [self.vault / "Inbox" / name for name in ("one of a kind.md", "another one.md")]
        paths[0].parent.mkdir(exist_ok=True)
        for path, text in zip(paths, (first, second) if not later else (first,)):
            path.write_text(text, encoding="utf-8")
        self.assertTrue(self.api.forget("Inbox/one of a kind.md", hashlib.sha256(paths[0].read_bytes()).hexdigest()).get("ok"))
        if later:
            answer = self.api.capture("Another one", split_frontmatter(second)[1])
            self.assertTrue(answer.get("ok"), answer)
        paths[1].write_text(second, encoding="utf-8")
        answer = MemoryAPI(self.vault).get_note("Inbox/another one.md")
        self.assertEqual(answer.get("body", answer.get("error")).strip(), split_frontmatter(second)[1].strip())

    def named_and_not_saved_again(self, captured, other, said):
        """A note is forgotten. Another one that says a sentence of it stays and is named, and nobody saves that sentence again when it is gone too."""
        before = self.api.get_note(other)["body"]
        answer = self.api.forget(captured["path"], hashlib.sha256((self.vault / captured["path"]).read_bytes()).hexdigest())
        self.assertTrue(answer.get("ok"), answer)
        api = MemoryAPI(self.vault)
        self.assertEqual(api.get_note(other).get("body"), before)
        self.assertIn(other, [path for row in answer.get("still_says", ()) for path in row["paths"]])
        (self.vault / other).unlink()
        self.assertFalse(api.capture("Again", said).get("ok"), "forgotten text was saved again")

    def test_forgetting_a_note_from_a_template_hides_no_other_note_from_it(self):
        from knowledgeos.resources import toolkit_root

        templates = sorted((toolkit_root() / "Templates").glob("[!.]*.md"))
        self.assertGreater(len(templates), 20)
        for template in templates:
            text = template.read_text(encoding="utf-8")
            first, second = (text.replace("{{title}}", title).replace("{{date}}", date) + f"\n{fact}\n" for title, date, fact in (
                ("Alpha One", "2026-12-27", "The first fact stands here."), ("Beta Two", "2026-12-28", "Another thing was said.")))
            for later in (True, False):
                with self.subTest(template=template.name, later=later):
                    self.forget_one_of_two(first, second, later=later)

    def test_forgetting_a_note_hides_no_other_note_of_the_same_form(self):
        forms = {
            "a table": "| Date | Topic | Status of it |\n|---|:--:|---|\n| 1 | {0} | open |\n",
            "rows of a table": "| Task | State |\n|---|---|\n| {0} | waiting for review |\n",
            "a date": "**Date:** 2026-12-28\n{0}.\n",
            "a date and a time": "Last updated: 2026-12-28 10:30\n\n{0}.\n",
            "a date in the metadata": "---\ncreated: 2026-12-28 10:30\nproject: The long way home\nauthor: Asha R K\n---\n{0}.\n",
        }
        for name, form in forms.items():
            for later in (True, False):
                with self.subTest(form=name, later=later):
                    self.forget_one_of_two(form.format("The clinic called about results"), form.format("Bring lamps to the party"), later=later)

    def test_a_comma_makes_no_sentence_of_its_own(self):
        """The title of a saved fact was cut at each comma. Then `as I said before` was forgotten everywhere."""
        forms = {"a saved fact": "---\ntitle: {0}\ndescription: Inbox capture — {0}\n---\n\n# {0}\n\n{0}.\n", "in quotes": '---\ntitle: "{0}"\n---\n\n{0}.\n',
                 "a value": "---\nsummary: {0}\n---\n\n{0}.\n", "a list": "---\nnotes:\n  - first\n  - {0}\n---\n\n{0}.\n",
                 "a list in quotes": "---\nnotes:\n  - '{0}'\n---\n\n{0}.\n", "several lines": "---\nsummary: >\n  {0}\n---\n\n{0}.\n",
                 "quoted in a list": '---\nitems: ["{0}", "other thing"]\n---\n\n{0}.\n', "a value of JSON": '---\nmeta: {{"msg": "{0}"}}\n---\n\n{0}.\n',
                 "behind a mark": "---\ntitle: [Draft] {0}\n---\n\n{0}.\n", "below a mark": "---\nsummary: |\n  [Draft]\n  {0}\n---\n\n{0}.\n",
                 "in one of two quotes": "---\nitems: ['{0}', fine]\n---\n\n{0}.\n"}
        for name, form in forms.items():
            for clause in ("as I said before", "wie immer am Montag", "and nobody knew what to say"):
                for later in (True, False):
                    with self.subTest(form=name, clause=clause, later=later):
                        self.forget_one_of_two(form.format(f"Heron is off today, {clause}"), form.format(f"Otter costs too much, {clause}"), later=later)

    def test_random_metadata_gives_back_no_statement_and_takes_no_clause(self):
        """Statements in any mix of forms, each held whole, and the words behind a comma held by none."""
        from knowledgeos.remembering import _fingerprints, _Sentences

        rnd = random.Random(7)
        keys = ("notes", "app.items", "x/y", "my state", "'quoted key'", "a key of more than sixty signs, which some program wrote into the note")

        def quoted(words):
            return rnd.choice((f'"{words}"', f"'{words}'"))

        def value(deep):
            if deep and rnd.random() < 0.3:
                return "[" + rnd.choice((", ", ",\n    ")).join(value(False) for _ in range(rnd.randint(1, 3))) + "]"
            words = f"The {rnd.choice(('heron', 'otter'))} number{len(said)} lives in house{len(said)}"
            clause = rnd.random() < 0.4
            words += ", as I said before" if clause else ""
            said.append(words)
            return quoted(words) if clause or rnd.random() < 0.4 else words

        def held(prints, words):
            return bool(_Sentences(prints).said_in(words))

        for number in range(400):
            said, lines = [], []
            for key in rnd.sample(keys, 3):
                form = rnd.randrange(6)
                if form == 0:
                    lines.append(f"{key}: {value(False)}")
                elif form == 1:
                    lines.append(f"{key}: [{value(True)}, {value(True)}, {value(False)}]" + rnd.choice(("", " # see below")))
                elif form == 2:
                    lines += [f"{key}:", *(f"  - {value(True)}" for _ in range(3))]
                elif form == 3:
                    lines.append(f"{key}: {{a: {value(False)}, b: {value(True)}}}")
                elif form == 4:
                    lines += [f"{key}: |", f"  {value(False)}", "  [Draft] " + value(False)]
                else:
                    lines += [f"{key}:", f"  - on: {value(False)}", f"    x.y: {value(True)}"]
            text = "---\n" + "\n".join(lines) + "\n---\n\nNothing much to say today.\n"
            prints = _fingerprints(text)
            with self.subTest(number=number, text=text):
                self.assertEqual([words for words in said if not held(prints, f"So: {words}!")], [])
                self.assertFalse(held(prints, "The train leaves at nine, as I said before."))

    def test_the_end_of_a_wrapped_line_is_no_sentence(self):
        """An editor that breaks lines at 72 signs left `to the house` alone on a line."""
        first = "On the third of May we carried the heron and the badger back\nto the house. Then came {0}.\n"
        second = "A path of gravel leads from the garden gate past the pond\nto the house. Then sang {0}.\n"
        for form in ("{0}", "---\nsummary: |\n  {1}---\n\nText of {2}.\n"):
            with self.subTest(form):
                one, two = (form.format(text.format(who), text.format(who).replace("\n", "\n  ", 1), who) for text, who in ((first, "Asha"), (second, "Ben")))
                self.forget_one_of_two(one, two, later=True)

    def test_a_forgotten_sentence_over_two_lines_is_known_whole(self):
        note = self.vault / "Inbox/wrapped.md"
        note.parent.mkdir(exist_ok=True)
        note.write_text("We talked for a long time on Tuesday. My rare illness is\ncalled zeta fever.\n", encoding="utf-8")
        self.assertTrue(self.api.forget("Inbox/wrapped.md", hashlib.sha256(note.read_bytes()).hexdigest()).get("ok"))
        self.assertFalse(self.api.capture("Copy", "My rare illness is called zeta fever.").get("ok"))

    def test_forgetting_a_note_of_the_toolkit_hides_no_other_one(self):
        kinds = {
            "a proposal for a note": lambda word: self.api.propose_note_update(f"Concepts/{word}.md", f"Correct {word}", f"New {word} words.")["proposal_path"],
            "a saved fact": lambda word: self.api.capture(f"About {word}", f"The {word} heron stands in the pond.")["path"],
            "the summary of a chat": lambda word: self.summary_of_a_chat(f"We spoke about {word} today."),
        }
        for name, write in kinds.items():
            for later in (True, False):
                with self.subTest(kind=name, later=later):
                    self.tearDown()
                    self.setUp()
                    for word in ("alpha", "beta"):
                        (self.vault / "Concepts").mkdir(exist_ok=True)
                        (self.vault / f"Concepts/{word}.md").write_text(f"# {word}\n\nWords about {word}.\n", encoding="utf-8")
                    first = write("alpha")
                    second = None if later else write("beta")
                    self.assertTrue(self.api.forget(first, hashlib.sha256((self.vault / first).read_bytes()).hexdigest()).get("ok"))
                    self.assertNotIn("error", MemoryAPI(self.vault).get_note(second or write("beta")))
                    self.assertNotIn("error", MemoryAPI(self.vault).get_note("Concepts/alpha.md"))

    def summary_of_a_chat(self, summary):
        session = self.api.session_start(task_hint="")["session_id"]
        return self.api.session_end(summary, session_id=session)["captured"]["path"]

    def test_forgetting_a_note_hides_no_note_that_it_names(self):
        title = "We moved the long garden party to the big hall in Pune"
        (self.vault / "Inbox").mkdir(exist_ok=True)
        (self.vault / "Inbox/party.md").write_text(f"---\ntitle: {title}\nproject: The big party of the whole street\n---\n\n"
                                                   "<!-- keep this short and plain please -->\nBring lamps.\n\n#daily #work #meeting\n", encoding="utf-8")
        note = self.vault / "Inbox/index.md"
        note.write_text("---\ntitle: Index\nproject: The big party of the whole street\n---\n\n<!-- keep this short and plain please -->\nOld words of mine.\n\n#daily #work #meeting\n\n"
                        f"## Links\n- Builds on [[{title}]]\n- [{title}](party.md) from May\n", encoding="utf-8")
        self.assertTrue(self.api.forget("Inbox/index.md", hashlib.sha256(note.read_bytes()).hexdigest()).get("ok"))
        self.assertIn("Bring lamps", MemoryAPI(self.vault).get_note("Inbox/party.md").get("body", ""))

    def test_forgetting_preserves_source_and_blocks_literal_copies_and_retries(self):
        fact = "Rill review meetings happen every second Thursday morning."
        captured = self.api.capture("Rill review cadence", fact, request_id="rill-cadence")
        source = self.vault / captured["path"]
        original = source.read_bytes()
        duplicate = self.vault / "Projects/copied-cadence.md"
        duplicate.parent.mkdir(parents=True, exist_ok=True)
        duplicate.write_bytes(original)
        self.api.session_start(task_hint=fact, session_id="forget-session")
        result = self.api.forget(captured["path"], hashlib.sha256(original).hexdigest())
        self.assertTrue(result.get("ok"), "forgetting must durably complete")
        self.assertTrue(source.read_bytes() == original, "forgetting changed source bytes")
        self.assertTrue(duplicate.read_bytes() == original, "forgetting changed a duplicate source")
        self.assertTrue(self.api.get_note(captured["path"]).get("error"), "forgotten direct read was released")
        self.assertTrue(self.api.get_note("Projects/copied-cadence.md").get("error"), "literal copy was released")
        self.assertFalse(self.api.capture("Different title", fact).get("ok"), "forgotten material was recaptured")
        state = (self.vault / ".knowledgeos/autopilot.json").read_text(encoding="utf-8")
        self.assertTrue(fact not in state, "forgotten material remained in session state")

    def test_a_forgotten_text_is_known_again_in_a_script_without_spaces(self):
        """Without spaces between words, a sentence is one long word."""
        cases = {
            "japanese": ("私は毎週火曜日に東京の事務所で離婚弁護士と会議をします。",
                         "先月から、私は毎週火曜日に、東京の事務所で離婚弁護士と会議をしますので、その日は休みです。",
                         "毎週火曜日に東京の事務所で開発チームの定例があります。"),
            "chinese": ("我每周二在上海办公室和离婚律师开会讨论财产分割。",
                        "从上个月开始，我每周二在上海办公室和离婚律师开会讨论财产分割，所以那天请假。",
                        "我每周二在上海办公室和开发团队开例会。"),
            "short": ("離婚の話し合い中。", "今は離婚の話し合い中なので休みです。", "今は契約の話し合いがあります。"),
            "thai": ("ฉันพบทนายความหย่าร้าง", "เดือนนี้ฉันพบทนายความหย่าร้างที่สำนักงานบ่อย", "เดือนนี้ฉันพบทีมพัฒนาที่สำนักงานบ่อย"),
        }
        for name, (fact, longer, unrelated) in cases.items():
            with self.subTest(name):
                captured = self.api.capture(f"One {name}", fact)
                folder = self.vault / "Projects"
                folder.mkdir(exist_ok=True)
                for stem, text in (("copy", longer), ("other", unrelated)):
                    (folder / f"{name}-{stem}.md").write_text(
                        f"---\ntype: project\ntitle: {name} {stem}\n---\n\n{text}\n", encoding="utf-8")
                self.named_and_not_saved_again(captured, f"Projects/{name}-copy.md", longer)
                self.assertTrue(MemoryAPI(self.vault).capture("Other", unrelated).get("ok"), "an unrelated text was refused")
                self.assertIn("body", MemoryAPI(self.vault).get_note(f"Projects/{name}-other.md"), "an unrelated note was withheld")

    def test_one_sentence_of_a_forgotten_text_is_known_again_in_every_script(self):
        """Each sentence is recognised alone, so the end of a sentence must be seen in each script."""
        cases = {
            "english": ("I left Mark.", "We sold it."),
            "a quotation": ('She said "I met Lisa."', "We left early."),
            "emphasis": ("**I called Ravi.**", "Then dinner."),
            "emphasis with a letter": ("_I called Olga._", "Then lunch."),
            "german": ("„Ich verließ Jonas.“", "Wir zogen um."),
            "an old mark in a bracket": ("「ケンと別れました!」", "犬を飼いました。"),
            "canadian syllabics": ("ᐊᓇᓇ ᐊᐅᓪᓚᖅᑐᖅ᙮", "ᐃᓪᓗ ᓂᐅᕕᖅᑕᐅᔪᖅ᙮"),
            "hindi": ("मैंने राहुल को छोड़ा।", "घर बिक गया।"),
            "arabic": ("هل تركت مارك؟", "بعنا البيت."),
            "urdu": ("میں نے راہول چھوڑا۔", "گھر بک گیا۔"),
            "armenian": ("Ես լքեցի Մարկին։", "Տունը վաճառվեց։"),
            "amharic": ("ማርክን ትቼ ሄድኩ።", "ቤቱ ተሸጠ።"),
            "burmese": ("မာ့ခ်ကို ထားခဲ့တယ်။", "အိမ် ရောင်းပြီးပြီ။"),
            "khmer": ("ខ្ញុំបានចាកចេញពីម៉ាក។", "ផ្ទះបានលក់ហើយ។"),
            "tibetan": ("ང་རྡོ་རྗེ་དང་ཁ་བྲལ་བ་ཡིན།", "ཁང་པ་བཙོངས་ཟིན།"),
            "japanese": ("マークと別れました。", "家を売りました。"),
            "narrow japanese": ("リサと別れました｡", "車を売りました｡"),
            "korean": ("마크와 헤어졌어요.", "집을 팔았어요."),
        }
        (self.vault / "Projects").mkdir()
        for name, (secret, second) in cases.items():
            with self.subTest(name):
                joint = "" if name in ("burmese", "khmer", "tibetan", "japanese", "narrow japanese",
                                    "an old mark in a bracket") else " "
                captured = self.api.capture(f"Two {name}", secret + joint + second)
                (self.vault / f"Projects/{name}.md").write_text(
                    f"---\ntype: project\ntitle: {name}\n---\n\n{secret}\n", encoding="utf-8")
                self.named_and_not_saved_again(captured, f"Projects/{name}.md", secret)

    def test_no_sign_around_a_sentence_hides_it(self):
        """A list of closing signs missed 8,000. Each sign of Unicode is tried here."""
        from knowledgeos.words import SENTENCE_END

        signs = [chr(code) for code in range(0x21, 0x30000) if unicodedata.category(chr(code))[0] in "PS"]
        self.assertGreater(len(signs), 8000)
        for ending in "Mark.{} We", "Mark!{}{} We", "Mark?{}我们":
            hidden = [sign for sign in signs if len(SENTENCE_END.split(f"I left {ending.format(sign, sign)} sold it")) < 2]
            self.assertEqual(hidden, [], ending)
        for whole in "Version 3.14 of node.js", "Run ./script now", "See docs/a.md", "obj?.name is set", "Use obj._name":
            self.assertEqual(SENTENCE_END.split(whole), [whole])

    def test_a_forgotten_sentence_with_a_link_or_emphasis_is_known_again(self):
        fact = "I left Tobias in the old harbour."
        written = {"plain": fact, "a link": "I left [Tobias](People/Tobias.md) in the old harbour.",
                   "a note link": "I left [[People/Tobias|Tobias]] in the old harbour.",
                   "emphasis": "_I left Tobias_ in the **old** harbour."}
        (self.vault / "Projects").mkdir()
        for name, text in written.items():
            (self.vault / f"Projects/{name}.md").write_text(f"---\ntitle: {name}\n---\n\n{text}\n", encoding="utf-8")
        captured = self.api.capture("Harbour", fact)
        answer = self.api.forget(captured["path"], hashlib.sha256((self.vault / captured["path"]).read_bytes()).hexdigest())
        self.assertEqual(answer["still_says"], [{"text": fact.rstrip("."), "paths": sorted(f"Projects/{name}.md" for name in written)}])
        for name, text in written.items():
            self.assertTrue(self.api.capture("Again", text).get("ok"), "another note says it")
        shutil.rmtree(self.vault / "Projects")
        for path in (self.vault / "Inbox").glob("*Again*"):
            path.unlink()
        for name, text in written.items():
            with self.subTest(name):
                self.assertFalse(MemoryAPI(self.vault).capture("Again", text).get("ok"), "saved again")

    def test_a_text_of_one_long_word_is_known_again(self):
        """Korean writes several words as one."""
        (self.vault / "Projects").mkdir()
        for name, fact in {"korean": "이혼변호사상담예약", "japanese": "離婚弁護士相談予約"}.items():
            with self.subTest(name):
                captured = self.api.capture(f"Note {name}", fact)
                (self.vault / f"Projects/{name}.md").write_text(
                    f"---\ntype: project\ntitle: {name}\n---\n\n{fact} 14:00\n", encoding="utf-8")
                self.named_and_not_saved_again(captured, f"Projects/{name}.md", f"{fact} 14:00")

    def test_a_record_written_by_an_earlier_version_still_withholds(self):
        fact = "_Rill review meetings happen every second Thursday morning._"
        (self.vault / "Projects").mkdir()
        (self.vault / "Projects/copy.md").write_text(f"---\ntitle: Copy\n---\n\n{fact}\n", encoding="utf-8")
        self.assertIn("body", self.api.get_note("Projects/copy.md"))
        digest = hashlib.sha256(b"_rill review meetings happen every second thursday morning").hexdigest()
        ledger = {"version": 1, "superseded": {}, "forgotten": {"Inbox/one.md": {
            "sha256": "0" * 64, "recorded_at": "2026-10-19T00:00:00+00:00",
            "fingerprints": [{"words": 8, "sha256": digest}]}}}
        (self.vault / ".knowledgeos").mkdir(exist_ok=True)
        (self.vault / ".knowledgeos/remembering-policy.json").write_text(json.dumps(ledger), encoding="utf-8")
        self.assertTrue(MemoryAPI(self.vault).get_note("Projects/copy.md").get("error"))

    def test_source_export_omits_excluded_legacy_notes_and_preserves_sources(self):
        toolkit = self.root / "toolkit"
        candidate = Path(__file__).resolve().parents[1]
        for name in ("knowledgeos", "scripts"):
            shutil.copytree(candidate / name, toolkit / name, ignore=shutil.ignore_patterns("__pycache__"))
        shutil.copy2(candidate / "pyproject.toml", toolkit / "pyproject.toml")
        project = toolkit / "Projects"
        project.mkdir()
        token = "sk-" + secrets.token_hex(24)
        (project / "legacy.md").write_text("# Legacy service\n\nAPI key: " + token + "\n", encoding="utf-8")
        (project / "allowed.md").write_text("# Rill\n\nPrefer a weekly review for Rill.\n", encoding="utf-8")
        before = {p.name: p.read_bytes() for p in project.iterdir()}
        proc = subprocess.run([sys.executable, "-B", "scripts/export_bundle.py", "--paths", "Projects", "--out", "Bundles/review"], cwd=toolkit, capture_output=True, timeout=20)
        self.assertEqual(proc.returncode, 0, "export did not complete")
        bundle = toolkit / "Bundles/review"
        self.assertTrue((bundle / "Projects/allowed.md").exists(), "export lost an ordinary project note")
        self.assertTrue(not (bundle / "Projects/legacy.md").exists(), "export copied an excluded source")
        self.assertTrue(all(token.encode() not in p.read_bytes() for p in bundle.rglob("*") if p.is_file()), "export exposed excluded material")
        self.assertTrue(before == {p.name: p.read_bytes() for p in project.iterdir()}, "export changed sources")

    def test_derived_intelligence_does_not_release_forged_cache_fields(self):
        from knowledgeos.intelligence import emerging_themes, orphan_notes

        captured = self.api.capture("Rill collaboration", "Mira and I review the project each Monday.", tags=["rill"])
        self.assertTrue(captured.get("ok"))
        token = "sk-" + secrets.token_hex(24)
        conn = sqlite3.connect(self.vault / "knowledge_index.db")
        conn.execute("UPDATE notes SET title=?, tags=? WHERE path=?", (token, token, captured["path"]))
        conn.commit()
        conn.execute("BEGIN IMMEDIATE")
        try:
            observed = {"themes": emerging_themes(self.api), "orphans": orphan_notes(self.api)}
        finally:
            conn.rollback()
            conn.close()
        self.assertTrue(token not in json.dumps(observed), "derived intelligence trusted excluded cache fields")

    def test_sensitive_sources_remain_in_raw_inventory_and_validation(self):
        from knowledgeos.indexer import iter_markdown, observe_sources
        from knowledgeos.validator import validate_vault

        path = self.vault / "Projects/private-invalid.md"
        path.parent.mkdir()
        path.write_text("---\ntype: project\nprivacy: exclude\nstatus: invalid-state\n---\n\n# Private source\n", encoding="utf-8")
        original = path.read_bytes()
        self.assertTrue(path in iter_markdown(self.vault), "raw source inventory hid a private source")
        self.assertTrue(path not in observe_sources(self.vault), "memory admission accepted an excluded source")
        report = validate_vault(self.vault)
        self.assertTrue(report["summary"]["errors"] > 0, "validation silently treated an invalid private source as valid")
        self.assertTrue(path.read_bytes() == original, "validation changed a private source")

    def test_ordinary_direct_read_preserves_original_text_bytes(self):
        path = self.vault / "Projects/ordinary.md"
        path.parent.mkdir()
        original = "# Rill café review\r\n\r\nPrefer concise project notes.\n".encode("utf-8")
        path.write_bytes(original)
        read = self.api.get_note("Projects/ordinary.md")
        self.assertTrue(read["body"].encode("utf-8") == original, "ordinary direct read changed text bytes")
        self.assertEqual(read["sha256"], hashlib.sha256(original).hexdigest())

    def test_linked_policy_directory_is_refused_without_touching_target(self):
        target = self.root / "outside-state"
        target.mkdir()
        sentinel = target / "unchanged"
        sentinel.write_bytes(b"protected state sentinel")
        folder = self.vault / ".knowledgeos"
        if os.name == "nt":
            import _winapi
            _winapi.CreateJunction(str(target), str(folder))
        else:
            folder.symlink_to(target, target_is_directory=True)
        result = self.api.capture("Rill", "Rill uses a weekly project review.")
        self.assertFalse(result.get("ok"), "linked policy directory was followed")
        self.assertTrue({path.name for path in target.iterdir()} == {"unchanged"}, "linked state target was written")
        self.assertTrue(sentinel.read_bytes() == b"protected state sentinel", "linked state target changed")

    def test_a_text_named_as_private_to_another_person_is_refused_and_collaboration_is_saved(self):
        self.assertTrue(self.api.capture("Rill collaboration", "Mira reviews Rill release plans with me.").get("ok"))
        self.assertFalse(self.api.capture("Private note", "An opaque private detail.", privacy="sensitive-third-party").get("ok"))

    def test_guarded_correction_retains_reviewed_historical_attribution(self):
        old = self.api.capture("Rill old cadence", "Rill release reviews happen on Tuesday.")
        new = self.api.capture("Rill current cadence", "Rill release reviews happen on Friday.")
        old_source, new_source = self.vault / old["path"], self.vault / new["path"]
        old_bytes, new_bytes = old_source.read_bytes(), new_source.read_bytes()
        result = self.api.supersede(old["path"], hashlib.sha256(old_bytes).hexdigest(),
                                    new["path"], hashlib.sha256(new_bytes).hexdigest())
        self.assertTrue(result.get("ok"))
        historical = MemoryAPI(self.vault).get_note(old["path"])
        self.assertEqual(historical.get("memory_status"), "historical")
        self.assertEqual(historical.get("superseded_by"), new["path"])
        current = MemoryAPI(self.vault).search("Rill")
        self.assertTrue(all(row["path"] != old["path"] for row in current.get("ranked", [])), "historical fact was current recall")
        self.assertTrue(any(row["path"] == new["path"] for row in current.get("ranked", [])), "correction lost its current replacement")
        self.assertTrue((old_source.read_bytes(), new_source.read_bytes()) == (old_bytes, new_bytes), "correction rewrote source notes")
        self.assertFalse(self.api.forget("People/Self.md", hashlib.sha256(self.before_self).hexdigest()).get("ok"))

    def test_malformed_and_hardlinked_policy_state_fail_closed(self):
        allowed = self.api.capture("Rill", "Rill uses one weekly release review.")
        state = self.vault / ".knowledgeos/remembering-policy.json"
        sentinel = self.root / "ledger-sentinel"
        sentinel.write_bytes(b"unchanged sentinel")
        os.link(sentinel, state)
        result = self.api.get_note(allowed["path"])
        self.assertTrue(result.get("error"), "hardlinked policy state did not fail closed")
        self.assertTrue(sentinel.read_bytes() == b"unchanged sentinel", "linked state changed its protected source")
        state.unlink()
        malformed = b'{"version":1,"forgotten":{},"forgotten":{},"superseded":{}}'
        state.write_bytes(malformed)
        result = self.api.get_note(allowed["path"])
        self.assertTrue(result.get("error"), "duplicate-key policy state was accepted")
        self.assertTrue(state.read_bytes() == malformed, "malformed policy state was replaced")

    def test_failed_ledger_publication_preserves_exclusions_and_retry_converges(self):
        first = self.api.capture("Rill first", "Rill weekly planning uses Wednesday mornings.")
        second = self.api.capture("Rill second", "Rill release decisions use Friday afternoons.")
        first_raw = (self.vault / first["path"]).read_bytes()
        second_raw = (self.vault / second["path"]).read_bytes()
        self.assertTrue(self.api.forget(first["path"], hashlib.sha256(first_raw).hexdigest()).get("ok"))
        state = self.vault / ".knowledgeos/remembering-policy.json"
        original = state.read_bytes()
        with mock.patch("knowledgeos.remembering.atomic_write_bytes", side_effect=OSError("synthetic publication failure")):
            failed = self.api.forget(second["path"], hashlib.sha256(second_raw).hexdigest())
        self.assertFalse(failed.get("ok"), "failed policy publication claimed success")
        self.assertTrue(state.read_bytes() == original, "failed policy publication lost prior exclusions")
        self.assertTrue(self.api.get_note(first["path"]).get("error"), "prior exclusion was lost")
        self.assertTrue(self.api.forget(second["path"], hashlib.sha256(second_raw).hexdigest()).get("ok"), "honest retry did not converge")


if __name__ == "__main__":
    unittest.main()
