"""What is not in memory: everything else still answers, and `doctor` says what, why and the cure."""
from __future__ import annotations

import contextlib
import hashlib
import io
import json
import os
import random
import time
import unittest
from unittest import mock
from pathlib import Path

from knowledgeos import doctor
from knowledgeos.memory import dispatch
from support import ROOT, TempVaultCase


class LeftOut(TempVaultCase):
    def said(self) -> str:
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            doctor.run_doctor(self.vault)
        return out.getvalue()

    def forget(self, rel):
        digest = hashlib.sha256((self.vault / rel).read_bytes()).hexdigest()
        result = dispatch(self.api(), "memory_forget", {"path_or_id": rel, "expected_sha256": digest})
        self.assertTrue(result.get("ok"), result)
        return result

    def test_the_doctor_names_each_note_that_nobody_chose_to_leave_out(self):
        self.write("Concepts/good.md", "# Good\n\nquartzite is a stone.\n")
        (self.vault / "Concepts/latin.md").write_bytes(b"# Caf\xe9\n\nquartzite\n")
        self.write("Concepts/first.md", "# First\n\nquartzite twice\n")
        os.link(self.vault / "Concepts/first.md", self.vault / "Concepts/second.md")
        self.write("Concepts/odd.md", "---\n? key\n: value\n---\n\nquartzite\n")
        self.write("Concepts/unknown.md", "---\nprivacy: grandma\n---\n\nquartzite\n")
        self.write("Concepts/private.md", "---\nprivacy: private\n---\n\nquartzite\n")
        self.write("Concepts/router.md", "# Router\n\nThe wifi password is Tr0ub4dor&3xyz\n")
        self.write("Templates/My garden.md", "# Garden\n\nquartzite path\n")
        self.write("Concepts/gone.md", "# Gone\n\nWe sell the house in May.\n")
        self.forget("Concepts/gone.md")
        answer = dispatch(self.api(), "memory_search", {"query": "quartzite"})
        self.assertEqual([row["path"] for row in answer["ranked"]], ["Concepts/good.md"])
        self.assertEqual(answer["unread_notes"], 3)
        said = self.said()
        for name in ("latin", "first", "second", "odd", "unknown", "router"):
            self.assertIn(f"            Concepts/{name}.md", said)
        self.assertIn("Templates/My garden.md", said)
        self.assertNotIn("private.md", said)
        self.assertNotIn("gone.md", said)
        self.assertIn("1 note(s) are forgotten", said)
        self.assertIn("(privacy: grandma)", said)

    def test_a_word_that_nobody_knows_behind_any_privacy_key_is_named(self):
        """`private: maybe` keeps a note private too. The word can be a secret (`secret: hunter2`), so only the key is shown."""
        for line, shown in (("private: maybe", "private"), ("confidential: partly", "confidential"), ("secret: hunter2", "secret"),
                            ("Vertraulich: teilweise", "vertraulich"), ("sensitivity: unclear", "sensitivity: unclear")):
            with self.subTest(line=line):
                self.write("Concepts/doubt.md", f"---\n{line}\n---\n\nquartzite\n")
                said = self.said()
                self.assertIn(f"Concepts/doubt.md  ({shown})", said)
                self.assertNotIn("hunter2", said)
        for line in ("private: true", "secret: yes", "confidential: high", "private: no", "personal: private"):
            with self.subTest(line=line):
                self.write("Concepts/doubt.md", f"---\n{line}\n---\n\nquartzite\n")
                self.assertNotIn("a privacy key is not known", self.said())

    def test_every_markdown_file_is_in_memory_or_named(self):
        """No list of reasons here: what is on the disk is compared with what is found and what is named.

        The walk passed over `Tools/Claude.md`, `_assets/` and `Templates/Meetings/`, and `doctor` said that no
        note is left out. A new rule that leaves a file out fails here until `doctor` names it.
        """
        rng = random.Random(20261231)
        names = ("Claude.md", "CLAUDE.md", "agents.md", "README.md", "Changelog.md", "Self.md", "Index.md", "_Index.md", "License.md", "plan.new.md", "plan.md",
                 "Weekly.MD", "notes.markdown", "talk.mdx", "2026-12-30.md", ".hidden.md", "~draft.md", "Note (1).md", "a.b.c.md", "MEMORY.md")
        folders = ("", "Tools", "AI", "Templates", "Templates/Meetings", "templates of mine", "_assets", "assets", "Docs", "docs", "tests", "work", "scripts", "build",
                   "venv", "node_modules/some/package", "Archive/2019", "Inbox", "People", "People/Friends", "Projects/app", "MOCs", "private", ".notes")
        before = {path for path in self.vault.rglob("*") if path.is_file()}
        made = {}
        for number in range(260):
            path = self.vault / rng.choice(folders) / rng.choice(names)
            if path not in before and not path.exists() and path.name.lower() != "self.md":
                word = "quartz" + "".join(chr(97 + int(digit)) for digit in str(number)) + "x"
                made[self.write(path.relative_to(self.vault).as_posix(), f"Our contract about {word} renews on 14 March.\n")] = word
        self.assertGreater(len(made), 150)
        with mock.patch.object(doctor, "_NAMED", 10**6):
            said = self.said()
        api, missing = self.api(), []
        for path, word in made.items():
            rel = path.relative_to(self.vault).as_posix()
            found = {row["path"].casefold() for row in dispatch(api, "memory_search", {"query": word})["ranked"]}
            if (rel.casefold() in found) == (f"            {rel}\n".casefold() in said.casefold()):  # `Docs` is `docs` on a Mac
                missing.append((rel, "found and named" if found else "neither found nor named"))
        self.assertEqual(missing, [], missing)

    def test_a_replaced_note_whose_newer_one_is_gone_is_named(self):
        api, paths = self.api(), []
        for text in ("The dentist is Dr. Heron in Lamp Street.", "The dentist is Dr. Swan in Mill Lane."):
            paths.append(dispatch(api, "memory_capture", {"content": text})["path"])
        old, new = [{"path": path, "sha256": hashlib.sha256((self.vault / path).read_bytes()).hexdigest()} for path in paths]
        done = dispatch(api, "memory_supersede", {"path_or_id": old["path"], "expected_sha256": old["sha256"],
                                                  "replacement_path_or_id": new["path"], "replacement_sha256": new["sha256"]})
        self.assertTrue(done.get("ok"), done)
        self.assertNotIn(old["path"], self.said())
        (self.vault / new["path"]).unlink()
        self.assertEqual(dispatch(api, "memory_search", {"query": "dentist"})["ranked"], [])
        self.assertIn(f"            {old['path']}\n", self.said())

    def test_of_a_chain_of_values_only_a_missing_last_one_is_told(self):
        """`doctor` looked at the next value, which is an old one too, and named each older note of a chain."""
        api, rows = self.api(), []
        for name in ("Heron", "Swan", "Otter"):
            path = dispatch(api, "memory_capture", {"content": f"The dentist is Dr. {name}, since the autumn."})["path"]
            rows.append({"path": path, "sha256": hashlib.sha256((self.vault / path).read_bytes()).hexdigest()})
            if len(rows) > 1:
                done = dispatch(api, "memory_supersede", {"path_or_id": rows[-2]["path"], "expected_sha256": rows[-2]["sha256"],
                                                          "replacement_path_or_id": path, "replacement_sha256": rows[-1]["sha256"]})
                self.assertTrue(done.get("ok"), done)
        (self.vault / rows[1]["path"]).unlink()
        self.assertNotIn("a newer note replaced it", self.said(), "the value of today is there")
        (self.vault / "Projects").mkdir(exist_ok=True)
        (self.vault / rows[2]["path"]).rename(self.vault / "Projects/teeth.md")
        self.assertNotIn("a newer note replaced it", self.said(), "it was only moved")
        (self.vault / "Projects/teeth.md").unlink()
        self.assertIn(f"            {rows[0]['path']}\n", self.said())

    def test_only_the_exact_name_is_a_file_of_instructions_or_a_folder_of_templates(self):
        for rel in ("Tools/Claude.md", "Projects/app/CLAUDE.md", "Projects/app/AGENTS.md", "templates/letter.md"):
            self.write(rel, "# Note\n\nThe quartzite stands in the hall.\n")
        exact = "Templates" if (self.vault / "templates").samefile(self.vault / "Templates") else "templates"  # one folder on a Mac
        found = {row["path"] for row in dispatch(self.api(), "memory_search", {"query": "quartzite"})["ranked"]}
        said = self.said()
        self.assertIn("Tools/Claude.md", found)
        for rel in ("Projects/app/CLAUDE.md", "Projects/app/AGENTS.md"):
            self.assertNotIn(rel, found)
            self.assertIn(f"            {rel}\n", said)
        self.assertNotEqual(f"{exact}/letter.md" in found, f"            {exact}/letter.md\n" in said)
        self.assertRegex(said, r"\[INFO\] 2 not in memory: assistants read a file of this name")

    def test_the_contract_of_the_toolkit_is_not_named_and_one_of_the_person_is(self):
        self.assertNotIn("AGENTS.md\n", self.said())
        (self.vault / "AGENTS.md").write_text("# My rules\n\nAlways answer in Hindi.\n", encoding="utf-8")
        self.assertIn("            AGENTS.md\n", self.said())

    def test_a_file_that_is_passed_over_is_not_named_when_its_name_is_withheld(self):
        self.write("Templates/Wifi password Kaffee2024!.md", "# Pattern\n")
        self.write("Projects/Wifi password Kaffee2024!.markdown", "# Pattern\n")
        said = self.said()
        self.assertNotIn("Kaffee2024", said)
        self.assertIn("2 not in memory: the name of the file holds", said)
        self.assertRegex(said, r"a file in Projects/ *\(?.*changed on \d{4}-\d\d-\d\d")
        self.assertRegex(said, r"a file in Templates/ *\(?.*changed on \d{4}-\d\d-\d\d")

    @unittest.skipIf(os.name == "nt" or not hasattr(os, "geteuid") or os.geteuid() == 0, "needs file permissions")
    def test_a_closed_folder_and_a_link_are_named(self):
        self.write("Closed/note.md", "# N\n\nquartzite\n")
        closed = self.vault / "Closed"
        closed.chmod(0)
        self.addCleanup(closed.chmod, 0o700)
        outside = Path(self.vault).parent / "outside"
        outside.mkdir(exist_ok=True)
        (self.vault / "Linked").symlink_to(outside, target_is_directory=True)
        said = self.said()
        self.assertIn("            Closed\n", said)
        self.assertIn("            Linked\n", said)
        answer = dispatch(self.api(), "memory_search", {"query": "quartzite"})
        self.assertEqual(answer["unread_notes"], 1, "a link is a choice, and no question changes it")

    def test_many_notes_for_one_reason_are_cut_short(self):
        for number in range(25):
            (self.vault / f"Concepts/latin{number:02}.md").write_bytes(b"\xe9\n")
        said = self.said()
        self.assertEqual(said.count("Concepts/latin"), 20)
        self.assertIn("and 5 more", said)

    def test_the_doctor_tells_the_state_of_the_list_and_its_cure(self):
        self.write("Concepts/gone.md", "# Gone\n\nWe sell the house in May.\n")
        self.forget("Concepts/gone.md")
        from knowledgeos.remembering import RememberingPolicy

        copy = self.vault / ".knowledgeos/remembering-policy.json"
        record = RememberingPolicy.record_path(self.vault)
        good_copy, good_record = copy.read_bytes(), record.read_bytes()
        self.assertIn("The list of forgotten notes is readable", self.said())
        copy.write_text("{", encoding="utf-8")
        self.assertIn("The copy of the list of forgotten notes cannot be read", self.said())
        record.unlink()
        copy.write_bytes(good_copy)
        said = self.said()
        self.assertIn("1 note(s) are withheld only by the copy", said)
        self.assertIn(str(copy), said)
        record.write_bytes(good_record.replace(b'"mac": "', b'"mac": "0'))
        self.assertIn("was not signed by this computer, or is damaged", self.said())
        copy.unlink()
        said = self.said()
        self.assertIn("The list of forgotten notes cannot be read", said)
        self.assertIn(str(record), said)
        self.assertIn("Environment check FAILED", said)

    def test_an_old_backup_gets_the_whole_list_at_the_next_chat(self):
        """The restored folder travels to another computer, and only the list inside it goes along."""
        for name, text in (("one", "We sell the house in May."), ("two", "Dana leaves the company in June.")):
            self.write(f"Concepts/{name}.md", f"# {name}\n\n{text}\n")
        self.forget("Concepts/one.md")
        copy = self.vault / ".knowledgeos/remembering-policy.json"
        backup = copy.read_bytes()
        self.forget("Concepts/two.md")
        whole = copy.read_bytes()
        copy.write_bytes(backup)
        dispatch(self.api(), "memory_session_start", {"task_hint": "a plan"})
        self.assertEqual(copy.read_bytes(), whole)

    def test_one_excluded_line_takes_nothing_else_from_an_answer(self):
        profile = self.vault / "People/Self.md"
        text = profile.read_text(encoding="utf-8")
        profile.write_text(text.replace("\n## ", "\n* The door code for the office is 4821 and password: Tr0ub4dor&3xyz\n\n## ", 1),
                           encoding="utf-8")
        got = dispatch(self.api(), "memory_self_get", {})
        self.assertNotIn("error", got)
        self.assertEqual(got["withheld_lines"], 1)
        self.assertNotIn("Tr0ub4dor", json.dumps(got))
        self.assertEqual(got["sha256"], hashlib.sha256(profile.read_bytes()).hexdigest())
        started = dispatch(self.api(), "memory_session_start", {"task_hint": "a plan"})
        self.assertNotIn("error", started)
        self.assertNotIn("Tr0ub4dor", json.dumps(started))

    def test_a_question_with_a_key_in_it_is_answered_and_not_kept(self):
        self.write("Concepts/good.md", "# Router\n\nThe router stands in the hall.\n")
        hint = "The router password: Tr0ub4dor&3xyz does not work"
        started = dispatch(self.api(), "memory_session_start", {"task_hint": hint})
        self.assertNotIn("error", started)
        self.assertIn("The router stands in the hall", json.dumps(started))
        dispatch(self.api(), "memory_search", {"query": "router password: Tr0ub4dor&3xyz"})
        kept = [path for path in self.vault.rglob("*") if path.is_file() and b"Tr0ub4dor" in path.read_bytes()]
        self.assertEqual(kept, [])
        refused = dispatch(self.api(), "memory_capture", {"title": "Router", "content": hint})
        self.assertIn("error", refused)

    def test_no_note_is_searched_for_forgotten_words_by_a_question(self):
        """An import of 75 facts read a vault of 113 notes 75 times: 26 s. With 50 forgotten notes a search took twice as long."""
        from knowledgeos import remembering

        self.forget(dispatch(self.api(), "memory_capture", {"content": "I live in Pune."})["path"])
        self.write("Research/big.md", "# Big\n\n" + "A long line about the harbour and its boats.\n" * 5000)
        with mock.patch.object(remembering, "_window_digests", side_effect=AssertionError("searched")):
            self.assertTrue(dispatch(self.api(), "memory_search", {"query": "harbour"})["ranked"])

    def test_a_long_log_does_not_hold_up_a_question(self):
        lines = [f"2026-12-{i % 28 + 1:02} worker {i} error timeout on ledger" for i in range(12_000)]
        lines[9_000] = "The harbour crane also reported a worker error timeout."
        self.write("Research/log.md", "# Worker log\n\n" + "\n".join(lines) + "\n")
        began = time.process_time()
        answer = dispatch(self.api(), "memory_search", {"query": "harbour worker timeout"})
        self.assertLess(time.process_time() - began, 5)
        self.assertIn("harbour crane", answer["ranked"][0]["text"], "the part with the most words is quoted")

    def test_a_note_that_says_the_title_or_a_long_heading_is_named(self):
        self.write("Concepts/deal.md", "---\ntitle: Secret acquisition of Globex Corp\n---\n\n"
                   "## Confidential terms for the Globex purchase\n\n### What happened this week\n\nSee the deck.\n")
        self.write("Concepts/copy.md", "# Lunch\n\nWe discussed secret acquisition of Globex Corp today.\n")
        self.write("Concepts/copy2.md", "# Tea\n\nThen confidential terms for the Globex purchase came up.\n")
        self.write("Concepts/week.md", "# Week 51\n\n### What happened this week\n\nThe Globex street was closed.\n")
        digest = hashlib.sha256((self.vault / "Concepts/deal.md").read_bytes()).hexdigest()
        answer = dispatch(self.api(), "memory_forget", {"path_or_id": "Concepts/deal.md", "expected_sha256": digest})
        self.assertEqual({row["text"]: row["paths"] for row in answer["still_says"]}, {
            "Secret acquisition of Globex Corp": ["Concepts/copy.md"], "Confidential terms for the Globex purchase": ["Concepts/copy2.md"]})
        found = dispatch(self.api(), "memory_search", {"query": "Globex"})
        self.assertEqual({row["path"] for row in found["ranked"]}, {"Concepts/copy.md", "Concepts/copy2.md", "Concepts/week.md"})
        for number, text in enumerate(("We discussed secret acquisition of Globex Corp today.", "Then confidential terms for the Globex purchase came up.")):
            (self.vault / f"Concepts/copy{'2' * number}.md").unlink()
            self.assertFalse(dispatch(self.api(), "memory_capture", {"content": text}).get("ok"), text)

    def test_a_title_and_a_template_line_that_other_notes_share_hide_nothing(self):
        template = next(path for path in sorted((ROOT / "Templates").glob("*.md"))
                        if len(path.read_text(encoding="utf-8").split("---", 2)[-1].split()) > 20)
        body = template.read_text(encoding="utf-8").split("---", 2)[-1]
        for number in (1, 2):
            self.write(f"Projects/review{number}.md",
                       f"---\ntitle: Weekly review of the garden\n---\n{body}\nTomato plant number {number} grew well.\n")
        self.forget("Projects/review1.md")
        got = dispatch(self.api(), "memory_get_note", {"path_or_id": "Projects/review2.md"})
        self.assertNotIn("error", got)
        self.write("Projects/review3.md", f"# Another\n{body}\nThe roses froze.\n")
        self.assertNotIn("error", dispatch(self.api(), "memory_get_note", {"path_or_id": "Projects/review3.md"}))

    def test_the_words_that_the_toolkit_puts_before_a_title_hide_nothing(self):
        """`Inbox capture — Notes from the long call with` was the same eight words in both notes."""
        notes = [dispatch(self.api(), "memory_capture", {"title": f"Notes from the long call with {name}", "content": f"{name} paints boats."})
                 for name in ("Marit", "Oluwaseun")]
        self.forget(notes[0]["path"])
        self.assertNotIn("error", dispatch(self.api(), "memory_get_note", {"path_or_id": notes[1]["path"]}))
        later = dispatch(self.api(), "memory_capture", {"title": "Notes from the long call with Jorge", "content": "Jorge bakes."})
        self.assertNotIn("error", dispatch(self.api(), "memory_get_note", {"path_or_id": later["path"]}))

    def test_forgetting_one_chat_leaves_the_other_chats_of_that_day(self):
        """The toolkit writes the title `Session <day>` into the summary of every chat."""
        def chat(text):
            start = dispatch(self.api(), "memory_session_start", {})["session_id"]
            return dispatch(self.api(), "memory_session_end", {"session_id": start, "summary": text})["captured"]
        self.forget(chat("We chose the heron logo.")["path"])
        other = chat("We ordered the blue paper.")
        self.assertTrue(other.get("ok"), other)
        self.assertNotIn("error", dispatch(self.api(), "memory_get_note", {"path_or_id": other["path"]}))

    def test_forgetting_one_imported_fact_leaves_the_others_of_that_import(self):
        """The toolkit writes the same line about the source into each of them."""
        from knowledgeos.importer import import_items, split_items

        source = "## About me\n\n- My desk stands in Pune.\n- The heron logo is blue.\n"
        made = import_items(self.api(), split_items(source), "ChatGPT")["paths"]
        self.forget(next(rel for rel in made if "Pune" in (self.vault / rel).read_text(encoding="utf-8")))
        self.assertEqual(len(dispatch(self.api(), "memory_search", {"query": "heron logo"})["ranked"]), 1)
        later = import_items(self.api(), split_items("## About me\n\n- The boat is green.\n"), "ChatGPT")
        self.assertEqual((later["imported"], later["withheld_by_policy"]), (1, 0))

    def test_an_import_of_an_older_version_keeps_its_other_facts(self):
        """Up to 0.6.1 the line about the source stood in the body of each fact."""
        for name, fact in (("desk", "My desk stands in Pune."), ("logo", "The heron logo is blue.")):
            (self.vault / "Inbox" / f"{name}.md").write_text(
                f"---\ntitle: {name}\ntags: [imported, from-chatgpt]\n---\n\n# {name}\n\n{fact}\n\nImported from ChatGPT (About me).\n", encoding="utf-8")
        self.assertNotIn("still_says", self.forget("Inbox/desk.md"))
        self.assertEqual(len(dispatch(self.api(), "memory_search", {"query": "heron logo"})["ranked"]), 1)

    def test_forgetting_the_newer_note_leaves_the_older_one_and_no_name(self):
        old, new = (dispatch(self.api(), "memory_capture", {"title": title, "content": text})["path"] for title, text in (
            ("Old logo", "The logo is a heron in blue."), ("New logo", "The sign is an otter on green ground.")))
        sha = {rel: hashlib.sha256((self.vault / rel).read_bytes()).hexdigest() for rel in (old, new)}
        done = dispatch(self.api(), "memory_supersede", {"path_or_id": old, "expected_sha256": sha[old],
                                                         "replacement_path_or_id": new, "replacement_sha256": sha[new]})
        self.assertTrue(done.get("ok"), done)
        self.forget(new)
        read = dispatch(self.api(), "memory_get_note", {"path_or_id": old})
        self.assertIn("heron in blue", read.get("body", ""), read)
        self.assertNotIn(new, json.dumps(read))

    def test_what_the_copy_in_the_vault_adds_is_withheld_and_never_signed(self):
        """Anything that writes notes can write that copy. Without it, the note is in memory again."""
        from knowledgeos.remembering import RememberingPolicy

        kept, other = (dispatch(self.api(), "memory_capture", {"content": text})["path"]
                       for text in ("Our staging database is in Frankfurt.", "The otter swims."))
        copy = self.write(".knowledgeos/remembering-policy.json", json.dumps({"version": 1, "superseded": {}, "forgotten": {
            kept: {"sha256": "0" * 64, "recorded_at": "2026-01-01T00:00:00+00:00", "fingerprints": []}}}))
        self.assertEqual(dispatch(self.api(), "memory_search", {"query": "Frankfurt"})["ranked"], [])
        self.assertIn("withheld only by the copy", self.said())
        self.forget(other)
        self.assertEqual(list(RememberingPolicy(self.vault).signed["forgotten"]), [other])
        copy.unlink()
        self.assertEqual(len(dispatch(self.api(), "memory_search", {"query": "Frankfurt"})["ranked"]), 1)

    def test_a_chat_start_does_not_name_a_note_that_just_became_private(self):
        path = self.write("Projects/Zebra diary.md", "# Zebra diary\n\nThe zebra eats.\n")
        dispatch(self.api(), "memory_session_start", {})
        path.write_text("---\nprivacy: private\n---\n\n# Zebra diary\n\nThe zebra eats.\n", encoding="utf-8")
        self.assertNotIn("Zebra", json.dumps(dispatch(self.api(), "memory_session_start", {})))

    def test_validate_names_no_private_note(self):
        from knowledgeos.validator import validate_vault

        head = ("description: d\nschema: knowledgeos-v0.2\nstatus: active\ncreated: 2026-12-28\n"
                "updated: 2026-12-28\ntags: [w]\nid: kos:concept:x\n")
        self.write("Concepts/SecretPlan.md", f"---\ntype: concept\ntitle: Secret\n{head}privacy: private\n---\n\nText.\n")
        self.write("Projects/SecretPlan.md", f"---\ntype: project\ntitle: Other\n{head.replace(':x', ':y')}---\n\nText.\n")
        self.write("Projects/Pub.md", f"---\ntype: project\ntitle: Pub\n{head}---\n\nSee [[SecretPlan]].\n")
        said = json.dumps(validate_vault(self.vault))
        self.assertIn("Projects/Pub.md", said)
        self.assertNotIn("Concepts/SecretPlan", said)

    def test_a_title_of_a_forgotten_note_can_be_used_again(self):
        """Both would have the same file name on that day."""
        first = dispatch(self.api(), "memory_capture", {"title": "Call", "content": "Marit paints boats."})["path"]
        self.forget(first)
        second = dispatch(self.api(), "memory_capture", {"title": "Call", "content": "Jorge bakes bread."})
        self.assertTrue(second.get("ok"), second)
        self.assertNotEqual(second["path"], first)
        (self.vault / second["path"]).unlink()
        (self.vault / first).unlink()
        self.assertTrue(dispatch(self.api(), "memory_capture", {"title": "Call", "content": "Jorge bakes bread."}).get("ok"))

    def test_forgetting_a_list_of_links_leaves_the_linked_notes(self):
        self.write("Concepts/Graceful shutdown in Tokio.md", "# Tokio\n\nUse one token.\n")
        self.write("MOCs/Playbook.md", "# Playbook\n\n- [[Concepts/Graceful shutdown in Tokio]]\n"
                   "- [Graceful shutdown in Tokio](../Concepts/x.md)\n- [[Projects/a|The boat is sold in May]], he said.\n")
        self.assertNotIn("still_says", self.forget("MOCs/Playbook.md"), "a link is the name of another note, and says nothing")
        self.assertNotIn("error", dispatch(self.api(), "memory_get_note", {"path_or_id": "Concepts/Graceful shutdown in Tokio.md"}))
        self.assertTrue(dispatch(self.api(), "memory_capture", {"content": "He said the boat is sold in May, he said."}).get("error"))

    @unittest.skipIf(os.name == "nt" or os.geteuid() == 0, "folder rights work in another way here")
    def test_validate_goes_on_beside_a_note_that_nobody_may_read(self):
        """Nobody can say that it is not private, so `validate` gives no name. `doctor` does."""
        from knowledgeos.validator import validate_vault

        self.write("Projects/locked.md", "# Locked\n").chmod(0)
        self.assertIn("unreadable", [error["issue"] for error in validate_vault(self.vault)["errors"]])
        self.assertIn("Projects/locked.md", self.said())

    def test_a_fact_that_was_forgotten_is_refused_with_the_reason(self):
        saved = dispatch(self.api(), "memory_capture", {"content": "I live in Pune."})
        self.forget(saved["path"])
        again = dispatch(self.api(), "memory_capture", {"content": "I live in Pune."})
        self.assertIn("asked to forget", again["error"])
        self.assertTrue(dispatch(self.api(), "memory_capture", {"content": "My home is in Pune."}).get("ok"))

    def test_a_vault_made_new_at_the_same_place_starts_new(self):
        import shutil

        from knowledgeos.init_vault import init_vault
        from knowledgeos.remembering import RememberingPolicy

        self.write("Concepts/gone.md", "# Gone\n\nWe sell the house in May.\n")
        self.forget("Concepts/gone.md")
        before = RememberingPolicy.record_path(self.vault)
        init_vault(self.vault, source_root=ROOT, owner_name="Test", force=True)
        self.assertEqual(RememberingPolicy.record_path(self.vault), before, "a second run keeps everything")
        (self.vault / ".knowledgeos-vault.json").unlink()
        init_vault(self.vault, source_root=ROOT, owner_name="Test", force=True)
        self.assertEqual(RememberingPolicy.record_path(self.vault), before, "so does a lost marker")
        shutil.rmtree(self.vault)
        init_vault(self.vault, source_root=ROOT, owner_name="Test")
        self.assertNotEqual(RememberingPolicy.record_path(self.vault), before)
        saved = dispatch(self.api(), "memory_capture", {"content": "We sell the house in May."})
        self.assertTrue(saved.get("ok"), saved)
        self.assertIsNone(__import__("knowledgeos.gate").gate.vault_marker_mismatch(self.vault))


if __name__ == "__main__":
    unittest.main()
