"""A value that looks like a password is given on no route, and the note that holds it is.

The words around it answer as before, and the file on the disk keeps every byte.
"""
from __future__ import annotations

import contextlib
import hashlib
import io
import json
import random
import subprocess
import sys
import unittest
from pathlib import Path
from unittest import mock

from support import ROOT, TempVaultCase

from knowledgeos import claude_hook, doctor
from knowledgeos.credentials import HIDDEN, hide
from knowledgeos.memory import MemoryAPI, dispatch
from test_draft_is_not_memory import RETURNS_NOTES

VALUES = ("HERON2024", "GartenTiger58", "Lake42Otter", "Sunshine1!", "BiscuitFalke77", "PalomaZorro31", "MangoLuna64")
NOTES = {
    "Projects/quokka router.md": "---\ntype: decision\ntitle: Quokka router\nstatus: accepted\nreview_date: 2026-01-01\n---\n\n# Quokka router\n\n"
                                 f"The quokka router stands in the hall. We changed its password last week, it is now {VALUES[0]}.\n\n"
                                 f"## Consequences\n\nThe ledger printer got a password in May, and that one was {VALUES[1]}.\n\nSee [[Quokka ledger]].\n",
    "Concepts/Quokka ledger.md": f"---\ntitle: Quokka ledger\ndescription: the password of the ledger is, since May, {VALUES[2]}\ntags: [ledger]\n---\n\n"
                                 f"The quokka ledger is deployed on Friday afternoon. Zinnia holds the key.\n\n## Passwords\n\n- Ledger: {VALUES[2]}\n- Forum: {VALUES[3]}\n\n"
                                 "See [[quokka router]].\n",
    "Inbox/table.md": "# Quokka accounts\n\n| Quokka site | User | Password |\n| --- | --- | --- |\n" + f"| Ledger forum | maria | {VALUES[4]} |\n",
    "Concepts/日本語.md": f"# Quokka 別荘\n\nquokka ledger 別荘のWiFiのパスワードは{VALUES[5]}です。\n",
}


class HiddenCase(TempVaultCase):
    def setUp(self) -> None:
        super().setUp()
        self.files = [self.write(rel, text) for rel, text in NOTES.items()]
        self.before = [path.read_bytes() for path in self.files]

    def tool(self, name, **arguments):
        return dispatch(MemoryAPI(self.vault), name, arguments)

    def assert_given_nowhere(self, answer, where):
        said = answer if isinstance(answer, str) else json.dumps(answer, ensure_ascii=False)
        self.assertEqual([value for value in VALUES if value.rstrip("!") in said], [], where)

    def stored(self, value: str) -> list[str]:
        """The files that hold it: the vault, the index and the state folder."""
        signs = (value.encode("utf-8"), value.encode("utf-16-le"))
        return [path.name for root in (self.vault, self.root / "state") for path in root.rglob("*")
                if path.is_file() and any(sign in path.read_bytes() for sign in signs)]


class NoRouteGivesIt(HiddenCase):
    def test_no_tool(self):
        calls = {**RETURNS_NOTES, "memory_get_note": [{"path_or_id": rel} for rel in NOTES] + [
            {"path_or_id": rel, "task_hint": "what is the password of the quokka router"} for rel in NOTES],
            "memory_list_self_proposals": [{}],
            "memory_related": [{"path_or_id": rel, "hops": hops} for rel in NOTES for hops in (1, 2)]}
        calls["memory_search"] = [*calls["memory_search"], *({"query": value} for value in VALUES), {"query": "password", "limit": 50},
                                  {"query": "WiFi password of the quokka router", "other_words": ["login", "secret"]}, {"query": "パスワード"}]
        shown = ""
        for tool, arguments in ((tool, one) for tool, many in calls.items() for one in many):
            answer = self.tool(tool, **arguments)
            with self.subTest(tool=tool, arguments=arguments):
                self.assertNotIn("error", answer)
                if tool != "memory_search" or arguments["query"] not in VALUES:  # an answer repeats the question
                    self.assert_given_nowhere(answer, tool)
                else:
                    self.assert_given_nowhere(answer.get("ranked", []) + answer.get("possibly_related", []), tool)
            shown += json.dumps(answer, ensure_ascii=False)
        self.assertGreater(shown.count(HIDDEN), 10, "the notes were given, each without the value")

    def test_no_hook_and_no_command(self):
        for event in ({"hook_event_name": "SessionStart", "source": "startup"},
                      {"hook_event_name": "UserPromptSubmit", "prompt": "what is the password of the quokka router in the hall"},
                      {"hook_event_name": "UserPromptSubmit", "prompt": "quokka ledger on Friday afternoon"}):
            said = io.StringIO()
            self.assertEqual(claude_hook.main(["--vault", str(self.vault)], io.StringIO(json.dumps(event)), said), 0)
            self.assert_given_nowhere(said.getvalue(), event)
        for line in (["memory", "memory_search", "--query", "quokka password"], ["memory", "memory_decisions"], ["breathe"], ["doctor"], ["validate"],
                     ["ids", "assign"], ["self", "summary"], ["self", "pending"]):
            done = subprocess.run([sys.executable, "-m", "knowledgeos", *line, "--vault", str(self.vault)], capture_output=True, text=True, encoding="utf-8",
                                  stdin=subprocess.DEVNULL, cwd=ROOT)
            with self.subTest(line=line):
                self.assertNotIn("Traceback", done.stderr)
                self.assertTrue(done.stdout)
                self.assert_given_nowhere(done.stdout + done.stderr, line)

    def test_a_broken_link_is_told_without_it(self):
        from knowledgeos.validator import validate_vault

        self.write("Projects/links.md", f"---\ntype: project\ntitle: Links\ndescription: d\ntags: [t]\n---\n\n# Links\n\nThe password of the page is now {VALUES[6]}, see [[{VALUES[6]}]] and [[Nobody wrote this]].\n")
        told = json.dumps(validate_vault(self.vault))
        self.assertNotIn(VALUES[6], told)
        self.assertIn(HIDDEN, told)
        self.assertIn("Nobody wrote this", told)

    def test_no_file_of_the_toolkit_holds_it_and_the_notes_keep_every_byte(self):
        started = self.tool("memory_session_start", task_hint="quokka router")
        self.tool("memory_search", query="quokka")
        self.tool("memory_session_end", session_id=started["session_id"], summary="We looked at the quokka router.")
        for value, rel in zip(VALUES[:6], (0, 0, 1, 1, 2, 3)):
            self.assertEqual(self.stored(value), [self.files[rel].name], value)
        self.assertEqual([path.read_bytes() for path in self.files], self.before)


    def test_a_title_with_it_is_named_without_it(self):
        from knowledgeos.ids import assign_ids_for_vault

        self.write("Concepts/cabin.md", f"---\ntitle: The password of the cabin is {VALUES[6]}\n---\n\nIt stands at the lake. See [[Quokka ledger]].\n")
        near = self.tool("memory_related", path_or_id="Concepts/Quokka ledger.md")
        self.assertIn("The password of the cabin is", json.dumps(near))
        self.assert_given_nowhere(near, "memory_related")
        said = json.dumps(assign_ids_for_vault(self.vault, write=True), default=str)
        self.assertIn("password-of-the-cabin", said)
        self.assertNotIn(VALUES[6].casefold(), said.casefold())


class TheNoteStays(HiddenCase):
    def test_the_words_around_it_are_found(self):
        for query, rel in (("Where does the quokka router stand?", 0), ("Who holds the key of the ledger? Zinnia", 1), ("maria ledger forum", 2)):
            found = self.tool("memory_search", query=query)
            self.assertIn(list(NOTES)[rel], [row["path"] for row in found["ranked"]], query)

    def test_a_note_that_only_looks_like_one_is_saved_and_found(self):
        """A release that refused them lost facts at the update, and nobody was told."""
        for number, text in enumerate((
            "The staging server is srv-stage-02.\nLogin goes through the SSO of the office.",
            "We use claude-haiku-4-5-20251001 for the summaries, it saves tokens.",
            "Access tokens are encrypted with AES-256-GCM.",
            "My login for the tax portal is maria1987, the password is in 1Password.",
            "Finished the code review for PR 10482, two small remarks.",
            "Confirmation code 482913 for the museum, entrance at 11:30.",
        )):
            words = " ".join(text.split()[:5])
            for path, answer in (("saved", self.tool("memory_capture", content=text)), (f"Projects/by hand {number}.md", None)):
                with self.subTest(text=text, by_hand=answer is None):
                    if answer is None:
                        self.write(path, text + "\n")
                    else:
                        self.assertTrue(answer.get("ok"), answer)
                        self.assertNotIn("hidden", answer)
                        path = answer["path"]
                    self.assertIn(path, [row["path"] for row in self.tool("memory_search", query=words, limit=50)["ranked"]])
                    self.assertIn(text.split("\n")[-1], self.tool("memory_get_note", path_or_id=path)["body"])
        self.write("Projects/SSH login to web-prod-01.md", "The bastion is in Lamp Street.\n")
        self.assertIn("Projects/SSH login to web-prod-01.md", [row["path"] for row in self.tool("memory_search", query="bastion")["ranked"]])

    def test_a_name_takes_a_note_away_only_when_it_is_a_clear_one(self):
        """Every answer says the name of its note. A guess is no reason to lose the note, so the doctor tells the person."""
        names = {"Projects/Wifi password Otter2031.md": "The bastion is in Lamp Street.", "Projects/The password for server01 is with Jonas.md": "The heron is in Lamp Street.",
                 "Projects/Wifi password Kaffee2024!.md": "The otter is in Lamp Street."}
        for rel, text in names.items():
            self.write(rel, text + "\n")
        found = [row["path"] for row in self.tool("memory_search", query="Lamp Street", limit=50)["ranked"]]
        self.assertEqual(sorted(found), sorted(names)[:1] + sorted(names)[2:])
        self.assertIn("error", self.tool("memory_get_note", path_or_id=sorted(names)[1]))
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            doctor.run_doctor(self.vault)
        said = out.getvalue()
        self.assertRegex(said, r"\[INFO\] 1 note\(s\) have a name that says what looks like a password")
        self.assertRegex(said, r"\[WARNING\] 1 not in memory: the name of the file holds .* a password[^\[]*a file in Projects/ .*changed on \d{4}-")
        for value in ("Otter2031", "Kaffee2024"):
            self.assertNotIn(value, said)

    def test_a_passage_that_reads_like_a_credential_takes_no_note_away_in_silence(self):
        """A quote joins lines that the note keeps apart. The row stays, and it says that words are left out."""
        from knowledgeos.remembering import LEFT_OUT, RememberingPolicy

        rows = [{"path": "Projects/parts.md", "text": "password: Kaffee2024!"}, {"path": "Projects/boats.md", "text": "The boat is green."}]
        self.assertEqual(RememberingPolicy(self.vault).release({"ranked": rows})["ranked"], [{**rows[0], "text": LEFT_OUT}, rows[1]])

    def test_the_doctor_names_the_notes_and_the_line(self):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            doctor.run_doctor(self.vault)
        said = out.getvalue()
        self.assertIn(f"[INFO] {len(NOTES)} note(s) hold a word that looks like a password", said)
        for rel, line in zip(NOTES, (10, 3, 5, 3)):
            self.assertIn(rel, said)
            self.assertRegex(said, rf"{rel}.*line {line}\b")


class WhoWritesTheNoteAgain(HiddenCase):
    """The words that stand for the value belong into an answer, and never into the file."""

    def test_an_outcome_and_an_id(self):
        rel = "Projects/quokka router.md"
        text = (self.vault / rel).read_text(encoding="utf-8")
        from knowledgeos.ids import assign_ids_for_vault
        from knowledgeos.outcomes import OutcomeReview, record_outcome

        assign_ids_for_vault(self.vault, write=True)
        with_id = (self.vault / rel).read_text(encoding="utf-8")
        self.assertNotEqual(with_id, text)
        digest = self.tool("memory_get_note", path_or_id=rel)["sha256"]
        self.assertEqual(digest, hashlib.sha256((self.vault / rel).read_bytes()).hexdigest())
        done = record_outcome(self.vault, OutcomeReview(rel, digest, "confirmed", "It works in the hall.", "Ask Zinnia first."))
        self.assertNotIn("error", done)
        for path in self.files:
            now = path.read_text(encoding="utf-8")
            self.assertNotIn(HIDDEN, now)
        now = (self.vault / rel).read_text(encoding="utf-8")
        self.assertNotEqual(now, with_id)
        self.assertIn(VALUES[0], now)
        self.assertIn(VALUES[1], now)


class ANewText(HiddenCase):
    def test_a_password_in_a_new_text(self):
        """One that is sure is refused, and another is kept in the file, with no value in the name and the title."""
        refused = self.tool("memory_capture", content="The password for the guest network is Kaffee2024!")
        self.assertIn("error", refused)
        self.assertNotIn("Kaffee2024", json.dumps(refused))
        self.assertEqual(self.stored("Kaffee2024"), [])
        kept = self.tool("memory_capture", content=f"{VALUES[6]} is the new password of the photo site")
        self.assertTrue(kept.get("ok"), kept)
        self.assertIn("password manager", kept["hidden"])
        self.assert_given_nowhere(kept, "the answer to the save")
        self.assertEqual(self.stored(VALUES[6]), [Path(kept["path"]).name])
        self.assertNotIn(VALUES[6].lower(), kept["path"].lower())
        self.assertIn("photo site", self.tool("memory_get_note", path_or_id=kept["path"])["body"])
        again = self.tool("memory_capture", title=f"{VALUES[6]} (password of the forum)", content="The forum is about boats.")
        self.assertTrue(again.get("ok"), again)
        self.assert_given_nowhere(again, "a title")

    def test_a_question_and_the_goal_of_a_chat_are_not_kept_with_it(self):
        self.tool("memory_session_start", task_hint=f"my password for the photo site changed, it is now {VALUES[6]}")
        self.assertEqual(self.stored(VALUES[6]), [])


    def test_the_sign_itself_is_not_saved(self):
        """An assistant that rewrites a note from what it was given would put the sign in the place of the password."""
        path = self.tool("memory_capture", content=f"{VALUES[6]} is the password of the photo site")["path"]
        note = self.tool("memory_get_note", path_or_id=path)
        said = next(line for line in note["body"].splitlines() if "photo site" in line)
        self.assertIn(HIDDEN, said)
        for name, arguments in (("memory_capture", {"content": said + " since May"}), ("memory_capture", {"content": "The forum is about boats.", "title": f"Forum {HIDDEN}"}),
                                ("memory_propose_self_update", {"summary": "A password", "section": "values", "proposed_markdown": f"* My password is {HIDDEN}", "rationale": "They said so."})):
            with self.subTest(tool=name, arguments=arguments):
                before = sorted(self.vault.rglob("*.md"))
                answer = self.tool(name, **arguments)
                self.assertIn("The person has the word in their own file", str(answer.get("error")))
                self.assertEqual(sorted(self.vault.rglob("*.md")), before)

    def test_a_lesson_is_no_way_around_it(self):
        self.write("Decisions/router.md", f"---\ntype: decision\ntitle: Router\n---\n\n# Router\n\n## Lesson\n\nThe password of the router changed in May, it is now {VALUES[6]}.\n")
        answer = self.tool("memory_propose_from_lesson", path_or_id="Decisions/router.md")
        self.assertIn("error", answer)
        self.assertEqual(self.stored(VALUES[6]), ["router.md"])
        self.assertFalse([path for path in (self.vault / "People").rglob("*.md") if HIDDEN in path.read_text(encoding="utf-8")])


class WhatIsSavedIsThere(TempVaultCase):
    """A save that says ok can be read back, whatever the text looks like.

    The same question is asked at the save and at each reading. 0.6.3 first asked the reader for more, and facts were
    saved with `ok` and given to nobody.
    """

    def test_a_fact_with_the_name_of_a_thing_beside_a_word_for_a_password(self):
        from test_credentials import NamesOfThings

        rng = random.Random(20261231)
        facts = [said.format(name) for said in NamesOfThings.SAID for name in rng.sample(NamesOfThings.NAMES, 6)] + [
            "Boarding pass: LH2054, gate B42, seat 23A.", "The ski pass is ZM4471 and costs 49 euro.", "Please pass the message to Ivo: room B204 at 14:30."] + list(
                NamesOfThings.LONGER_WORDS)
        api = MemoryAPI(self.vault)
        for fact in facts:
            with self.subTest(fact=fact):
                answer = dispatch(api, "memory_capture", {"content": fact})
                self.assertTrue(answer.get("ok"), answer)
                body = dispatch(api, "memory_get_note", {"path_or_id": answer["path"]}).get("body", "")
                self.assertIn(hide(fact), body)
                found = dispatch(api, "memory_search", {"query": fact, "limit": 50})
                self.assertIn(answer["path"], [row["path"] for row in found["ranked"] + found.get("possibly_related", [])])

    def test_a_fact_is_not_refused_for_the_name_that_is_made_of_it(self):
        """The toolkit makes the name, so it takes a plain one when the words of the title read like a password there."""
        from knowledgeos.remembering import RememberingPolicy

        real = RememberingPolicy.content_reason
        with mock.patch.object(RememberingPolicy, "content_reason",
                               lambda policy, text: "credential_pattern" if str(text).endswith("heron-sleeps.md") else real(policy, text)):
            api = MemoryAPI(self.vault)
            for _time in range(2):
                answer = dispatch(api, "memory_capture", {"title": "The heron sleeps", "content": "It sleeps in the harbour."})
                self.assertTrue(answer.get("ok"), answer)
                self.assertIn("-capture", answer["path"])
                self.assertIn("The heron sleeps", dispatch(api, "memory_get_note", {"path_or_id": answer["path"]})["body"])

    def test_a_note_that_nobody_could_read_is_not_written(self):
        """The text is harmless and what is written of it is not: then the save says no."""
        from knowledgeos.remembering import RememberingPolicy

        before = sorted(self.vault.rglob("*.md"))
        with mock.patch.object(RememberingPolicy, "withheld_for", lambda *_any: "credential_pattern"):
            answer = dispatch(MemoryAPI(self.vault), "memory_capture", {"content": "The heron sleeps in the harbour."})
        self.assertIn("looks like a password", str(answer.get("error")))
        self.assertEqual(sorted(self.vault.rglob("*.md")), before)


class AnEarlierVersion(HiddenCase):
    """0.6.2 gave such a value and stored it. After the update it is gone from the files of the toolkit."""

    def test_the_goal_of_a_chat_that_is_open(self):
        started = self.tool("memory_session_start", task_hint="the photo site")
        states = [path for path in self.vault.rglob("*.json") if "the photo site" in path.read_text(encoding="utf-8")]
        self.assertTrue(states)
        for path in states:
            path.write_text(path.read_text(encoding="utf-8").replace("the photo site", f"my password of the photo site, it is now {VALUES[6]}"), encoding="utf-8")
        self.assertTrue(self.stored(VALUES[6]))
        answers = [self.tool("memory_ops_status"), self.tool("memory_session_start", task_hint="boats"),
                   self.tool("memory_session_end", session_id=started["session_id"], summary="We looked at boats.")]
        for answer in answers:
            self.assertNotIn(VALUES[6], json.dumps(answer))
        self.assertEqual(self.stored(VALUES[6]), [])

    def test_the_index_keeps_no_byte_of_it(self):
        """The row goes, and its bytes would stay in the free pages of the file."""
        with mock.patch("knowledgeos.remembering.hide", lambda text, name="": text), mock.patch("knowledgeos.__version__", "0.6.2"):
            self.tool("memory_search", query="quokka")
            self.assertIn("knowledge_index.db", self.stored(VALUES[0]))
        self.tool("memory_search", query="quokka")
        for value in VALUES[:6]:
            self.assertEqual([name for name in self.stored(value) if name.startswith("knowledge_index")], [], value)
            self.assertNotIn(value.lower().encode(), (self.vault / "knowledge_index.db").read_bytes().lower())


class TheProfile(HiddenCase):
    def test_a_line_with_one_is_given_without_it_and_is_no_change_outside_approval(self):
        profile = self.vault / "People/Self.md"
        text = profile.read_text(encoding="utf-8").replace("\n* Close loops", f"\n* Changes the password each month, it is now {VALUES[6]} and stands on paper.\n* Close loops", 1)
        profile.write_text(text, encoding="utf-8")
        from knowledgeos.approved_profile import record

        told = json.dumps(self.tool("memory_session_start", task_hint="a plan"))
        self.assertIn("not_approved", told)
        self.assertNotIn(VALUES[6], told)
        record(self.vault, text)
        started = json.dumps(self.tool("memory_session_start", task_hint="a plan"))
        self.assertNotIn("not_approved", started)
        profile.write_text(text.replace("\n* Close loops", "\n* Drinks walnut tea at noon.\n* Close loops", 1), encoding="utf-8")
        change = self.tool("memory_session_start", task_hint="a plan")
        self.assertIn('"not_approved": ["* Drinks walnut tea at noon."]', json.dumps(change))
        for answer in (started, json.dumps(self.tool("memory_self_get"))):
            self.assertNotIn(VALUES[6], answer)
            self.assertIn("stands on paper", answer)


if __name__ == "__main__":
    unittest.main()
