"""Work with other people is saved. What not to save about them is told to the assistant in words."""
from __future__ import annotations

import json
import unittest

from support import TempVaultCase
from knowledgeos.memory import dispatch


class CollaborationTests(TempVaultCase):
    def test_no_rule_refuses_a_text_for_the_words_it_uses(self):
        statements = (
            "My colleague reviews Rill release plans with me every Monday.",
            "Our clinical software project will ship its next release on Friday.",
            "The banking integration project uses a three-stage release process.",
            "Our team's private repository contains the project's build scripts.",
            "The client wants the test results in one table before Friday.",
            "Priya is testing the salary import, and her report comes on Monday.",
            "My sister has a care plan for her garden, and I water it in July.",
        )
        for text in statements:
            with self.subTest(text=text):
                saved = dispatch(self.api(), "memory_capture", {"title": "Work with others", "content": text})
                self.assertTrue(saved.get("ok"), saved)
                self.assertIn(text, dispatch(self.api(), "memory_get_note", {"path_or_id": saved["path"]})["body"])

    def test_the_assistant_is_told_what_not_to_save_about_other_people(self):
        self.assertIn("Exclude credentials and sensitive third-party details",
                      json.dumps(dispatch(self.api(), "memory_session_start", {"task_hint": "plan"})))


if __name__ == "__main__":
    unittest.main()
