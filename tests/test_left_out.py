"""What is not in memory: everything else still answers, and `doctor` says what, why and the cure."""
from __future__ import annotations

import contextlib
import hashlib
import io
import json
import os
import time
import unittest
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

    def test_a_long_log_does_not_hold_up_a_question(self):
        lines = [f"2026-12-{i % 28 + 1:02} worker {i} error timeout on ledger" for i in range(12_000)]
        lines[9_000] = "The harbour crane also reported a worker error timeout."
        self.write("Research/log.md", "# Worker log\n\n" + "\n".join(lines) + "\n")
        began = time.process_time()
        answer = dispatch(self.api(), "memory_search", {"query": "harbour worker timeout"})
        self.assertLess(time.process_time() - began, 5)
        self.assertIn("harbour crane", answer["ranked"][0]["snippet"], "the part with the most words is quoted")

    def test_a_copy_of_the_title_or_of_a_long_heading_stays_forgotten(self):
        self.write("Concepts/deal.md", "---\ntitle: Secret acquisition of Globex Corp\n---\n\n"
                   "## Confidential terms for the Globex purchase\n\n### What happened this week\n\nSee the deck.\n")
        self.write("Concepts/copy.md", "# Lunch\n\nWe discussed secret acquisition of Globex Corp today.\n")
        self.write("Concepts/copy2.md", "# Tea\n\nThen confidential terms for the Globex purchase came up.\n")
        self.write("Concepts/week.md", "# Week 51\n\n### What happened this week\n\nThe Globex street was closed.\n")
        self.forget("Concepts/deal.md")
        found = dispatch(self.api(), "memory_search", {"query": "Globex"})
        self.assertEqual([row["path"] for row in found["ranked"]], ["Concepts/week.md"])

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
