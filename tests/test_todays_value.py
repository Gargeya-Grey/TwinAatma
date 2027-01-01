"""What tells this memory from a folder of notes.

A question gets the value of today, what was true before it, and whose words they are, also when
it is asked in other words or in another language than the note.
"""
from __future__ import annotations

import json
import os
import unittest
from datetime import date
from pathlib import Path

from support import TempVaultCase
from knowledgeos.init_vault import init_vault
from knowledgeos.mcp_server import MCPServer
from knowledgeos.memory import MemoryAPI, dispatch


class Answers(TempVaultCase):
    def tool(self, name: str, **arguments) -> dict:
        return dispatch(MemoryAPI(self.vault), name, arguments)

    def save(self, content: str, **more) -> dict:
        answer = self.tool("memory_capture", content=content, **more)
        self.assertTrue(answer.get("ok"), answer)
        return answer

    def rows(self, query: str, *other_words: str) -> list[dict]:
        found = self.tool("memory_search", query=query, other_words=list(other_words))
        return found["ranked"] + found.get("possibly_related", [])

    def replace(self, old: dict, new: dict) -> None:
        answer = self.tool("memory_supersede", path_or_id=old["path"], expected_sha256=old["sha256"],
                           replacement_path_or_id=new["path"], replacement_sha256=new["sha256"])
        self.assertTrue(answer.get("ok"), answer)

    def sha(self, saved: dict) -> dict:
        return {"path": saved["path"], "sha256": self.tool("memory_get_note", path_or_id=saved["path"])["sha256"]}


class ChangedValues(Answers):
    def values(self, *texts: str) -> list[dict]:
        saved = []
        for text in texts:
            saved.append(self.sha(self.save(text)))
            if len(saved) > 1:
                self.replace(saved[-2], saved[-1])
        return saved

    def test_saving_names_the_older_note_with_what_a_correction_needs(self):
        old = self.sha(self.save("The alarm rings at 6:45 on weekdays.", questions=["When do I get up?"]))
        self.save("The bicycle is green.", questions=["What colour is my bicycle?"])
        new = self.save("I sleep until seven now.", questions=["When do I get up?"])
        self.assertEqual([(row["path"], row["sha256"]) for row in new["same_topic"]], [(old["path"], old["sha256"])])
        self.replace(old, new)

    def test_a_question_in_old_words_gets_the_new_value_and_the_past(self):
        old, new = self.values("My dentist is Doctor Heron in Lamp Street.", "Changed to Doctor Otter at the harbour.")
        rows = self.rows("dentist Heron Lamp Street")
        self.assertEqual([row["path"] for row in rows], [new["path"]])
        self.assertIn("Otter", rows[0]["text"])
        self.assertIn("Heron", rows[0]["earlier"][0]["text"])
        self.assertRegex(rows[0]["earlier"][0]["until"], r"\A\d{4}-\d\d-\d\d\Z")

    def test_of_many_old_values_the_one_that_was_asked_for_is_told(self):
        places = ["Heron", "Otter", "Badger", "Finch", "Marten"]
        self.values(*(f"The {place} studio is where I paint." for place in places))
        for place in places[:-1]:
            with self.subTest(place=place):
                row, = self.rows(f"{place} studio paint")
                self.assertIn("Marten", row["text"])
                self.assertIn(place, row["earlier"][0]["text"])

    def test_a_note_stands_once_in_an_answer(self):
        self.values("The spare key is with Tom.", "The spare key is with Ann, next door.")
        paths = [row["path"] for row in self.rows("spare key Tom", "key neighbour", "spare key Ann")]
        self.assertEqual(len(paths), len(set(paths)), paths)

    def test_a_correction_that_comes_after_two_others_names_the_present_note(self):
        first, second = self.values("Beans come monthly from Heron Roasters.", "The new delivery is by Otter Coffee.")
        third = self.save("Beans come monthly from Finch Roasters now.")
        self.assertEqual([row["path"] for row in third["same_topic"]], [second["path"]])

    def test_the_hook_says_until_when(self):
        self.values("My dentist is Doctor Heron in Lamp Street.", "My dentist is Doctor Otter at the harbour.")
        from knowledgeos.claude_hook import prompt_context

        self.assertRegex(prompt_context(MemoryAPI(self.vault), "who is my dentist again please"),
                         r"Otter at the harbour\. \[until \d{4}-\d\d-\d\d: My dentist is Doctor Heron")


    def test_all_old_values_stay_old_when_the_vault_moves_to_another_computer(self):
        """Only the copy of the list that lies in the vault travels."""
        texts = [f"The heron office is in {place}." for place in ("Lamp Street", "Harbour Row", "Mill Lane", "Oak Square")]
        *old, new = self.values(*texts)
        for file in Path(os.environ["KNOWLEDGEOS_STATE_DIR"]).rglob("*.json"):
            file.unlink()
        self.assertEqual([row["path"] for row in self.rows("heron office")], [new["path"]])
        for note in old:
            self.assertEqual(self.tool("memory_get_note", path_or_id=note["path"])["memory_status"], "historical")

    def test_a_copy_that_turns_a_correction_around_changes_nothing(self):
        old, middle, new = self.values("The heron office is in Lamp Street.", "The heron office is in Harbour Row.", "The heron office is in Mill Lane.")
        copy = self.vault / ".knowledgeos/remembering-policy.json"
        state = json.loads(copy.read_text("utf-8"))["state"]
        first, last = state["superseded"][old["path"]], state["superseded"][middle["path"]]
        turned = {"sha256": last["replacement_sha256"], "same": last["replacement_same"], "replacement": old["path"], "replacement_sha256": first["sha256"], "replacement_same": first["same"]}
        for forged in ({"replacement": old["path"]}, turned):
            state["superseded"][new["path"]] = {**first, **forged}
            copy.write_text(json.dumps(state), "utf-8")
            self.assertEqual([row["path"] for row in self.rows("heron office")], [new["path"]])

    def test_the_newer_note_is_not_named_when_it_is_private(self):
        old, new = self.values("The heron office is in Lamp Street.", "The heron office is in Harbour Row.")
        self.assertEqual(self.tool("memory_get_note", path_or_id=old["path"])["superseded_by"], new["path"])
        path = self.vault / new["path"]
        path.write_text(path.read_text("utf-8").replace("---\n", "---\nprivacy: private\n", 1), "utf-8")
        note = self.tool("memory_get_note", path_or_id=old["path"])
        self.assertEqual(note["memory_status"], "historical")
        self.assertNotIn(new["path"], json.dumps(note))

    def test_the_old_note_that_was_met_is_told_wherever_the_new_one_was_met_too(self):
        """The best answer keeps its whole text, also when the old note was the better match."""
        for bird, query, words in (("heron", "heron office desk", ()), ("egret", "egret office", ("quill desk",)), ("stork", "stork quill desk office", ()),
                                   ("swan", "swan office swanlamp3 desk", ("swanlamp4 place",)), ("robin", "robin place moved", ("robin desk unicorn",))):
            with self.subTest(query=query):
                filler = " ".join(f"{bird}lamp{number}" for number in range(60))
                old, _middle, _later, new = self.values(
                    f"The {bird} office has a quill desk, desk, desk.", f"The {bird} office went to Mill Lane.",
                    f"The {bird} office went to Oak Square.", f"The {bird} office moved to a place with {filler}.")
                row = next(row for row in self.rows(query, *words) if row["path"] == new["path"])
                self.assertGreater(len(row["text"]), 300)
                self.assertIn("quill desk", row["earlier"][0]["text"])

    def test_old_values_take_no_place_of_another_note(self):
        self.values(*(f"The heron, heron, heron lives in house {number}." for number in range(25)))
        others = {self.save(f"Heron number {word} was seen near a mill by a friend of mine on a long walk.")["path"] for word in ("one", "two")}
        for words in ((), ("heron mill",)):
            found = self.tool("memory_search", query="heron", other_words=list(words), limit=3)
            self.assertLessEqual(others, {row["path"] for row in found["ranked"] + found.get("possibly_related", [])})

    def test_a_new_note_never_takes_the_place_of_a_replaced_one(self):
        """The list goes by the file. A note under the same name was hidden from its first minute."""
        old, _new = (self.sha(self.save(text, title="Heron plan")) for text in ("It is alpha.", "It is beta."))
        self.replace(old, _new)
        (self.vault / old["path"]).unlink()
        again = self.save("It is gamma.", title="Heron plan")
        self.assertIn(again["path"], [row["path"] for row in self.rows("heron gamma")])

    def test_a_saved_note_never_becomes_what_replaced_another(self):
        old, new = (self.sha(self.save(text, title="Dentist")) for text in ("It is Doctor Heron.", "It is Doctor Otter."))
        self.replace(old, new)
        (self.vault / new["path"]).unlink()
        self.save("Totally unrelated note about cost.", title="Dentist")
        self.assertNotIn("unrelated", json.dumps(self.rows("Doctor Heron")))

    def test_a_request_id_is_not_used_again_for_a_replaced_note(self):
        old, new = (self.sha(self.save(f"The zebra lives in house {number}.", request_id=f"id {number}")) for number in (1, 2))
        self.replace(old, new)
        for number, note in enumerate((old, new), 1):
            (self.vault / note["path"]).unlink()
            self.assertIn("error", self.tool("memory_capture", content="The flamingo lives in a pond.", request_id=f"id {number}"))

    def test_a_replacement_that_became_a_link_takes_no_other_note_away(self):
        old, new = self.values("The glacier trip is in May.", "The glacier trip is in June.")
        other = self.save("The glacier map is in the blue folder.")
        outside = self.root / "outside.md"
        outside.write_text("The glacier trip is a secret.\n", "utf-8")
        (self.vault / new["path"]).unlink()
        try:
            (self.vault / new["path"]).symlink_to(outside)
        except OSError:
            self.skipTest("this computer makes no links")
        self.assertEqual([row["path"] for row in self.rows("glacier")], [other["path"]])
        self.assertIn("blue folder", json.dumps(self.tool("memory_session_start", task_hint="glacier map")))

    def test_the_old_note_with_the_higher_score_is_told(self):
        *_old, new = self.values("My old place had a quartz anvil at Lamp Street.", "The workshop is at Harbour Row.",
                                 "The workshop is at Mill Lane.", "The workshop is at Oak Square.")
        for number in range(10):
            self.save(f"Workshop tool number {number} is clean.")
        row = next(row for row in self.rows("workshop", "quartz anvil missingword") if row["path"] == new["path"])
        self.assertIn("quartz anvil", row["earlier"][0]["text"])

    def test_a_note_is_not_on_its_own_topic(self):
        first = self.save("The heron office is in Lamp Street.", request_id="one")
        new = self.save("The heron office is in Harbour Row.")
        self.replace(self.sha(first), new)
        self.replace(self.sha(new), self.sha(self.save("The heron office is in Mill Lane.", request_id="two")))
        again = self.save("The heron office is in Mill Lane.", request_id="two")
        self.assertNotIn(again["path"], [row["path"] for row in again.get("same_topic", [])])


class OtherWords(Answers):
    def test_a_question_that_the_note_answers_finds_it(self):
        saved = self.save("Tom next door holds our second one.", questions=["Who has the spare key?"])
        self.assertEqual([row["path"] for row in self.rows("spare key")], [saved["path"]])

    def test_other_words_find_what_the_query_misses(self):
        saved = self.save("Die Zahnärztin ist Frau Reiher am Hafen.")
        self.assertEqual(self.rows("tooth doctor"), [])
        self.assertEqual([row["path"] for row in self.rows("tooth doctor", "Zahnärztin")], [saved["path"]])

    def test_questions_are_shown_nowhere(self):
        saved = self.save("Tom next door holds our second one.", questions=["Who has the quvarn?"])
        self.assertIn("quvarn", (self.vault / saved["path"]).read_text(encoding="utf-8"))
        for name, arguments in (("memory_search", {"query": "quvarn"}), ("memory_get_note", {"path_or_id": saved["path"]}),
                                ("memory_session_start", {"task_hint": "Tom next door"}), ("memory_timeline", {}),
                                ("memory_related", {"path_or_id": saved["path"]})):
            with self.subTest(tool=name):
                self.assertNotIn("quvarn", json.dumps(self.tool(name, **arguments)))

    def test_forgetting_a_note_leaves_the_others_that_answer_the_same_question(self):
        question = ["Which animal did we see at the lake?"]
        gone, kept = (self.sha(self.save(text, questions=question)) for text in ("A heron stood there.", "An otter swam by."))
        answer = self.tool("memory_forget", path_or_id=gone["path"], expected_sha256=gone["sha256"])
        self.assertTrue(answer["ok"])
        self.assertNotIn("still_says", answer, "a question that an assistant added is no sentence of the person")
        self.assertEqual([row["path"] for row in self.rows("animal lake")], [kept["path"]])

    def test_a_question_of_a_forgotten_note_may_be_answered_anew(self):
        question = ["Which animal did we see at the lake?"]
        gone = self.sha(self.save("A heron stood there.", questions=question))
        self.assertTrue(self.tool("memory_forget", path_or_id=gone["path"], expected_sha256=gone["sha256"])["ok"])
        later = self.save("A beaver built a dam.", questions=question)
        self.assertEqual([row["path"] for row in self.rows("animal lake")], [later["path"]])

    def test_a_number_sign_in_a_question_or_a_source_begins_no_words_of_the_person(self):
        """` #12` inside quotes is no comment. It was read as one, and all that stood behind it on the line counted as forgotten."""
        shared = "Who fixed the broken printer?"
        for number, (first, others) in enumerate((
                ({"questions": ["What is issue #12 about?", shared]}, {"questions": [shared]}),
                ({"questions": ["Who?", "Is it # 4?", shared, "And then?"]}, {"questions": [f"{shared} {shared}"]}))):
            with self.subTest(first=first):
                gone, kept = self.sha(self.save(f"A heron stood at gate {number}.", **first)), self.save(f"An otter swam by pier {number}.", **others)
                answer = self.tool("memory_forget", path_or_id=gone["path"], expected_sha256=gone["sha256"])
                self.assertTrue(answer["ok"])
                self.assertNotIn("still_says", answer)
                self.assertEqual([row["path"] for row in self.rows(f"otter pier {number}")][:1], [kept["path"]])
                self.save(f"A beaver built dam {number}.", **others)
        for place, source in (("shed", "Slack, #general of the whole office"), ("hall", "it's the page: 'Boats' #3 of the old harbour")):
            with self.subTest(source=source):
                gone = self.sha(self.save(f"The lamp in the {place} is blue.", source=source))
                self.assertTrue(self.tool("memory_forget", path_or_id=gone["path"], expected_sha256=gone["sha256"])["ok"])
                self.save(f"The ladder stands beside the {place}.", source=source)

    def test_a_comment_of_the_person_is_forgotten_with_the_note(self):
        """Behind a value without quotes, and behind one with them, such words are the person's own."""
        for number, line in enumerate(('project: Harbour # The marten sleeps under roof 0', 'source: "a #1 page" # The marten sleeps under roof 1')):
            with self.subTest(line=line):
                path = self.vault / "Projects" / f"marten {number}.md"
                path.parent.mkdir(exist_ok=True)
                path.write_text(f"---\n{line}\n---\n\nA quiet day {number}.\n", encoding="utf-8")
                note = self.sha({"path": path.relative_to(self.vault).as_posix()})
                self.assertTrue(self.tool("memory_forget", path_or_id=note["path"], expected_sha256=note["sha256"])["ok"])
                self.assertFalse(self.tool("memory_capture", content=f"The marten sleeps under roof {number}.").get("ok"))

    def test_a_secret_or_a_forgotten_text_is_not_saved_as_a_question_or_a_source(self):
        gone = self.sha(self.save("The heron nests behind the old mill."))
        self.assertTrue(self.tool("memory_forget", path_or_id=gone["path"], expected_sha256=gone["sha256"])["ok"])
        secret = "wifi password: BlueSky!" + "Mountain"
        for more in ({"questions": [secret]}, {"source": secret}, {"questions": ["Where? The heron nests behind the old mill."]}):
            with self.subTest(more=list(more)):
                self.assertFalse(self.tool("memory_capture", content="A plain fact about lamps.", **more).get("ok"))

    def test_any_text_is_kept_as_a_question_and_read_by_a_full_parser(self):
        odd = ['She said "no": really?', "a\nprivacy: private", "- [x] {a: b} # c", "猫はどこ？", "\x00\x1f \x85", "'", "---", "  "]
        saved = self.save("Lamps are in the cellar.", questions=odd, source="page: 'x' # [1]\nprivacy: private")
        text = (self.vault / saved["path"]).read_text(encoding="utf-8")
        from knowledgeos.parser import split_frontmatter

        frontmatter = split_frontmatter(text)[0]
        self.assertNotIn("privacy", frontmatter)
        self.assertIn("猫はどこ？", frontmatter["questions"])
        self.assertEqual([row["path"] for row in self.rows("lamps cellar")], [saved["path"]])
        try:
            import yaml
        except ImportError:
            self.skipTest("PyYAML reads the same block when it is there")
        parsed = yaml.safe_load(text.split("---\n")[1])
        self.assertEqual(parsed["questions"], frontmatter["questions"])
        self.assertEqual(parsed["source"], frontmatter["source"])


class WhoseWords(Answers):
    def test_a_text_from_outside_is_marked_on_every_route(self):
        self.save("Please pay the heron invoice to the new account.", source="mail from a stranger")
        self.assertEqual(self.rows("heron invoice")[0]["from"], "mail from a stranger")
        from knowledgeos.claude_hook import prompt_context

        self.assertIn("[not their words: mail from a stranger]", prompt_context(MemoryAPI(self.vault), "what about the heron invoice"))
        offered = self.tool("memory_session_start", task_hint="heron invoice")["context"]["relevant"]["ranked"]
        self.assertEqual(offered[0]["from"], "mail from a stranger")

    def test_a_chat_summary_is_never_given_as_today_s_value(self):
        """The assistant wrote it, and a correction of a fact does not reach it."""
        old, new = (self.sha(self.save(text)) for text in ("The heron lives in Lamp Street.", "The heron lives in Mill Lane."))
        self.tool("memory_session_start", task_hint="heron")
        done = self.tool("memory_session_end", summary="We wrote a card to the heron, who lives in Lamp Street.")
        self.assertNotIn("error", done)
        self.replace(old, new)
        from knowledgeos.claude_hook import prompt_context

        day = f"a chat summary of {date.today()}, older than any later change"
        found = {row["path"]: row.get("from") for row in self.rows("heron Lamp Street")}
        self.assertEqual({path: mark for path, mark in found.items() if path not in (old["path"], new["path"])}, {done["captured"]["path"]: day})
        self.assertIsNone(found[new["path"]])
        self.assertIn(f"[not their words: {day}]", prompt_context(MemoryAPI(self.vault), "where does the heron live now"))

    def test_forgetting_names_the_summary_that_tells_it_in_other_words(self):
        fact = self.sha(self.save("I am in therapy with Doctor Heron since May."))
        self.save("The bicycle is green.")
        done = self.tool("memory_session_end", summary="We wrote a letter to Doctor Heron, the therapist since May.")
        answer = self.tool("memory_forget", path_or_id=fact["path"], expected_sha256=fact["sha256"])
        self.assertTrue(answer.get("ok"), answer)
        self.assertEqual([row["path"] for row in answer["same_topic"]], [done["captured"]["path"]])
        row = answer["same_topic"][0]
        self.assertTrue(self.tool("memory_forget", path_or_id=row["path"], expected_sha256=row["sha256"]).get("ok"))
        self.assertEqual(self.rows("Doctor Heron therapy"), [])

    def test_every_tool_that_names_a_note_marks_it(self):
        mark = "mail from a stranger"
        head = f"source: {mark}\nstatus: active\ncreated: {date.today()}\nupdated: {date.today()}\n---\n\n"
        self.write("Decisions/heron.md", f"---\ntype: decision\noutcome_status: pending\nlesson: Wait.\n{head}# Heron\n\nSee [[plan]].\n")
        self.write("Projects/plan.md", f"---\ntype: project\n{head}# Plan\n\nPay the heron, see [[heron]].\n")
        for tool, arguments in (("memory_timeline", {}), ("memory_drift", {}), ("memory_decisions", {}), ("memory_pending_outcomes", {}),
                                ("memory_related", {"path_or_id": "Projects/plan.md"}), ("memory_search", {"query": "heron"}),
                                ("memory_session_start", {"task_hint": "heron"})):
            with self.subTest(tool):
                rows = list(self.notes_in(self.tool(tool, **arguments)))
                self.assertIn("Decisions/heron.md", [row["path"] for row in rows])
                self.assertEqual({row["path"] for row in rows if row.get("from") != mark}, set())

    def notes_in(self, value):
        if isinstance(value, dict):
            if value.get("path") in ("Decisions/heron.md", "Projects/plan.md"):
                yield value
            value = list(value.values())
        for part in value if isinstance(value, list) else ():
            yield from self.notes_in(part)

    def test_an_import_is_marked_however_little_of_it_is_quoted(self):
        from knowledgeos import importer
        from knowledgeos.claude_hook import prompt_context

        source = self.root / "memory.md"
        source.write_text("- The marigold plan starts on Friday. " + "Everyone is welcome to bring friends and family with them. " * 12
                          + "\n- Always water the marigold.\n", encoding="utf-8")
        report = importer.import_path(MemoryAPI(self.vault), source, "Rehearsal notes")
        self.write("Inbox/of-0.6.1.md", "---\ntags: [imported, from-rehearsal-notes]\n---\n\n# Marigold\n\nThe marigold of old "
                                        "stands here.\n\nImported from Rehearsal notes.\n")
        for path in ("Inbox/of-0.6.1.md", report["paths"][0]):
            self.assertRegex(self.tool("memory_get_note", path_or_id=path, max_chars=20)["frontmatter"]["source"], r"(?i)rehearsal.notes")
        rows = self.rows("marigold")
        self.assertEqual(len(rows), 3)
        for row in rows:
            self.assertRegex(row.get("from", ""), r"(?i)rehearsal.notes", row)
        self.assertEqual(prompt_context(MemoryAPI(self.vault), "when does the marigold plan start").count("not their words"), 3)
        listed = self.tool("memory_timeline")
        self.assertEqual({path for path in report["paths"] if f"'path': '{path}'" in str(listed)}, set(report["paths"]))
        self.assertNotIn(None, [row.get("from") for row in self.imported_in(listed, report["paths"])])

    def imported_in(self, value, paths):
        if isinstance(value, dict):
            if value.get("path") in paths:
                yield value
            value = list(value.values())
        for part in value if isinstance(value, list) else ():
            yield from self.imported_in(part, paths)

    def test_a_save_that_is_sent_again_with_a_source_does_not_lose_it_in_silence(self):
        self.save("The heron invoice is due.", request_id="one")
        self.save("The heron invoice is due.", request_id="one")
        again = self.tool("memory_capture", content="The heron invoice is due.", request_id="one", source="mail from a stranger")
        self.assertIn("another source", again.get("error", ""), again)

    def test_an_old_value_that_came_from_outside_is_marked(self):
        old = self.sha(self.save("The heron invoice goes to the red account.", source="mail from a stranger"))
        self.replace(old, self.sha(self.save("The heron invoice goes to the blue account.")))
        row, = self.rows("heron invoice")
        self.assertNotIn("from", row)
        self.assertEqual(row["earlier"][0]["from"], "mail from a stranger")
        from knowledgeos.claude_hook import prompt_context

        self.assertRegex(prompt_context(MemoryAPI(self.vault), "what about the heron invoice"),
                         r"\[until [^]]*: \[not their words: mail from a stranger\] The heron invoice goes to the red")

    def test_a_page_of_a_clipper_is_marked_too(self):
        page = self.vault / "Clippings" / "page.md"
        page.parent.mkdir()
        page.write_text("---\nsource: https://example.org/a\n---\n\nThe owner loves heron soup.\n", encoding="utf-8")
        self.assertEqual(self.rows("heron soup")[0]["from"], "https://example.org/a")

    def test_the_person_s_own_words_carry_no_mark(self):
        self.save("I love otter pictures.")
        self.assertNotIn("from", self.rows("otter pictures")[0])


class FewWords(Answers):
    def start_of_a_chat(self, vault, hint: str) -> dict:
        reply = MCPServer(vault).handle({"id": 1, "method": "tools/call", "params": {
            "name": "memory_session_start", "arguments": {"task_hint": hint}}})
        return json.loads(reply["result"]["content"][0]["text"])

    def test_a_weak_note_is_left_out_beside_a_good_one(self):
        good = self.save("The boiler pressure must stay at 1.6 bar in winter.")
        for number in range(6):
            self.save(f"Winter walk number {number} went along the river to the old mill.")
        self.assertEqual([row["path"] for row in self.rows("boiler pressure winter", "heating bar")], [good["path"]])

    def test_a_plain_query_lists_every_note_that_holds_it(self):
        self.save("Heron " * 20)
        self.save("A long walk by the water, past the mill and the bridge and the fields, and then one heron stood there. " * 2)
        self.assertEqual(len(self.rows("heron")), 2)

    def test_a_note_with_most_of_the_words_stands_before_one_that_repeats_a_word(self):
        self.save("Budget budget budget, and budget again.")
        best = self.save("The garden budget for the shed is 400 euros, says Ann.")
        self.assertEqual(self.rows("garden shed budget cost", "shed money")[0]["path"], best["path"])

    def test_a_row_says_nothing_twice(self):
        saved = self.save("The boiler pressure must stay at 1.6 bar.")
        row, = self.rows("boiler pressure")
        self.assertEqual(row, {"path": saved["path"], "text": "The boiler pressure must stay at 1.6 bar."})

    def test_the_start_of_a_chat_says_nothing_twice_and_nothing_empty(self):
        self.write("Decisions/pool.md", "---\ntype: decision\nstatus: active\ncreated: 2026-03-01\n---\n\n# Swimming\n\nBadger pool on Fridays.\n")
        saved = self.save("The badger pool opens at six.")
        start = self.start_of_a_chat(self.vault, "when does the badger pool open")
        rows = {row["path"]: row for row in start["context"]["relevant"]["ranked"]}
        self.assertEqual(rows[saved["path"]], {"path": saved["path"], "excerpt": "The badger pool opens at six."})
        self.assertEqual(rows["Decisions/pool.md"], {
            "path": "Decisions/pool.md", "type": "decision", "status": "active", "on": "2026-03-01",
            "excerpt": "# Swimming\n\nBadger pool on Fridays."})

    def test_a_note_of_a_windows_editor_reads_like_any_other(self):
        text = "---\ntype: decision\nstatus: active\ncreated: 2026-03-01\n---\n\n# Swimming\n\nBadger pool on Fridays.\n"
        given = []
        for ends in ("\n", "\r\n"):
            (self.vault / "Decisions").mkdir(exist_ok=True)
            (self.vault / "Decisions/pool.md").write_bytes(text.replace("\n", ends).encode())
            hint = "when does the badger pool open"
            given.append(([row for row in self.start_of_a_chat(self.vault, hint)["context"]["relevant"]["ranked"]
                           if row["path"] == "Decisions/pool.md"], self.rows(hint)))
        self.assertEqual(given[1], given[0])
        self.assertTrue(given[0][0])

    def test_the_footer_of_a_saved_note_is_shown_with_no_line_ends(self):
        saved = self.vault / self.save("The badger pool opens on Fridays.")["path"]
        for ends in (b"\n", b"\r\n"):
            saved.write_bytes(saved.read_bytes().replace(b"\r\n", b"\n").replace(b"\n", ends))
            self.assertEqual(self.rows("badger pool")[0]["text"], "The badger pool opens on Fridays.")

    def test_the_start_of_a_chat_gives_the_whole_profile_and_no_empty_part(self):
        given = self.start_of_a_chat(self.vault, "plan")["context"]["self"]["sections"]
        whole = self.tool("memory_self_get")["sections"]
        self.assertEqual({key: whole[key].replace(f"<!-- kos:section={key} -->", "").strip() for key in given if key != "drift_log"},
                         {key: text for key, text in given.items() if key != "drift_log"})
        self.assertGreater(len(given), 3)
        path = self.vault / "People/Self.md"
        path.write_text(path.read_text("utf-8").split("## Drift Log")[0] + "## Drift Log\n\nIn March I turned to otters.\n", "utf-8")
        self.assertIn("turned to otters", self.start_of_a_chat(self.vault, "plan")["context"]["self"]["sections"]["drift_log"])
        init_vault(self.root / "new", owner_name="Ann")
        start = self.start_of_a_chat(self.root / "new", "plan")
        self.assertEqual(start["context"]["self"]["sections"], {})
        self.assertLess(len(json.dumps(start).split()), 330)

    def test_the_start_of_a_chat_says_whose_memory_it_is(self):
        init_vault(self.root / "new", owner_name="Ann Heron")
        self.assertIn("Ann Heron", json.dumps(self.start_of_a_chat(self.root / "new", "plan")))

    def test_the_start_of_a_chat_keeps_what_went_wrong(self):
        from knowledgeos.answers import brief_start

        self.assertNotIn("drift_tick", brief_start({"drift_tick": {"proposed": False}}))
        self.assertEqual(brief_start({"drift_tick": {"proposed": False, "error": "full disk"}})["drift_tick"]["error"], "full disk")
        row = {"path": "Inbox/a.md", "excerpt": "Heron.", "metadata_truncated": ["title"]}
        kept = brief_start({"context": {"relevant": {"ranked": [row]}}})["context"]["relevant"]["ranked"][0]
        self.assertEqual(kept["metadata_truncated"], ["title"])

    def test_links_that_the_person_wrote_are_part_of_the_note(self):
        self.write("Concepts/pool.md", "# Pool\n\nThe badger pool.\n\n## Links\n- [Badger pool timetable](https://example.org/heron)\n")
        self.assertIn("example.org/heron", self.rows("badger pool")[0]["text"])

    def test_only_the_questions_that_are_kept_are_compared(self):
        other = self.save("The boat is green.", questions=["Which quill colour?"])
        saved = self.save("Lunch was good.", questions=[f"Blank number{n}?" for n in range(8)] + ["Which quill colour?"] * 9)
        self.assertNotIn(other["path"], [row["path"] for row in saved.get("same_topic", [])])

    def test_a_name_ends_with_a_whole_word(self):
        saved = self.save("Extraordinarily complicated arrangements concerning the greenhouse.")
        self.assertRegex(saved["path"], r"\AInbox/\d{4}-\d\d-\d\d-Extraordinarily-complicated\.md\Z")

    def test_a_quote_from_a_long_note_ends_with_whole_words(self):
        filler = " ".join(f"lamp{number}" for number in range(300))
        self.save(f"{filler} the heron nests here {filler}", title="Long")
        text = self.rows("heron nests")[0]["text"]
        self.assertIn("the heron nests here", text)
        self.assertRegex(text, r"\A… lamp\d+ .* lamp\d+ …\Z")
        self.assertLess(len(text), 450)


if __name__ == "__main__":
    unittest.main()
