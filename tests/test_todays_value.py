"""What tells this memory from a folder of notes.

A question gets the value of today, what was true before it, and whose words they are, also when
it is asked in other words or in another language than the note.
"""
from __future__ import annotations

import json
import unittest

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
        self.assertTrue(self.tool("memory_forget", path_or_id=gone["path"], expected_sha256=gone["sha256"])["ok"])
        self.assertEqual([row["path"] for row in self.rows("animal lake")], [kept["path"]])

    def test_a_question_of_a_forgotten_note_may_be_answered_anew(self):
        question = ["Which animal did we see at the lake?"]
        gone = self.sha(self.save("A heron stood there.", questions=question))
        self.assertTrue(self.tool("memory_forget", path_or_id=gone["path"], expected_sha256=gone["sha256"])["ok"])
        later = self.save("A beaver built a dam.", questions=question)
        self.assertEqual([row["path"] for row in self.rows("animal lake")], [later["path"]])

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
