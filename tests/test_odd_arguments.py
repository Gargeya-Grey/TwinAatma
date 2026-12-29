"""A model fills in the arguments of a tool. It sends lists for text, words for numbers and `null`.

Whatever arrives, the tool uses it as it was meant or says which argument is wrong. It never
answers "saved" for a text that it dropped, and it never shows a Python error.
"""
from __future__ import annotations

import json
import re
import unittest

from support import TempVaultCase

from knowledgeos.memory import TOOL_SPECS, MemoryAPI, dispatch

ODD = [None, "", "x", 7, -1, 0, 3.5, 1e999, float("nan"), 10 ** 30, True, False, [], ["a", "b"], [None], [["a"]],
       {}, {"a": 1}, "\ud800", "a\x00b", "../../etc/passwd", "x" * 5000]
CRASH = re.compile(r"\b[A-Z][A-Za-z]+(?:Error|Exception|Interrupt)\b|Traceback|NoneType|object has no attribute")


class OddArguments(TempVaultCase):
    def setUp(self):
        super().setUp()
        self.memory = MemoryAPI(self.vault)

    def call(self, tool, arguments):
        return dispatch(self.memory, tool, arguments)

    def saved(self, answer):
        return (self.vault / answer["path"]).read_text(encoding="utf-8")

    def test_no_tool_shows_a_python_error(self):
        for spec in TOOL_SPECS:
            fields = spec["inputSchema"].get("properties") or {}
            usual = {name: "People/Self.md" if "path" in name else "marigold" for name, rule in fields.items()
                     if name in (spec["inputSchema"].get("required") or ())}
            for name in fields:
                for value in ODD:
                    with self.subTest(tool=spec["name"], argument=name, value=repr(value)[:40]):
                        answer = self.call(spec["name"], {**usual, name: value})
                        json.dumps(answer, default=str)
                        said = str(answer.get("error") or "") if isinstance(answer, dict) else ""
                        self.assertIsNone(CRASH.search(said), said)

    def test_arguments_that_are_no_object_are_refused(self):
        for value in (["bogus"], "text", 5):
            self.assertIn("arguments", self.call("memory_self_get", value)["error"])
        self.assertIn("sections", self.call("memory_self_get", None))

    def test_a_text_in_another_form_is_not_dropped(self):
        for content in (["I like tea.", "I like coffee."], {"fact": "I like coffee."}):
            answer = self.call("memory_capture", {"title": "Two facts", "content": content})
            self.assertNotEqual(answer.get("ok"), True)
            self.assertIn("content", answer["error"])
        answer = self.call("memory_capture", {"title": "A fact", "text": "I like coffee."})
        self.assertNotEqual(answer.get("ok"), True, "a text under an unknown name was dropped")
        self.assertIn("content", answer["error"])
        self.assertIn("1984", self.saved(self.call("memory_capture", {"title": "Year", "content": 1984})))

    def test_tags_are_words(self):
        for tags, wanted in (("health, sport", "[health, sport]"), ("backend", "[backend]"),
                             (["health", "sport"], "[health, sport]"), ('["health", "sport"]', "[health, sport]")):
            with self.subTest(tags=tags):
                text = self.saved(self.call("memory_capture", {"content": "Otters swim.", "tags": tags}))
                self.assertIn(f"\ntags: {wanted}\n", text)

    def test_a_word_for_no_is_no(self):
        proposal = {"summary": "R", "section": "heuristics", "proposed_markdown": "* Only one", "mode": "replace"}
        profile = self.vault / "People" / "Self.md"
        profile.write_text(profile.read_text(encoding="utf-8").replace(
            "## Values Hierarchy", "* one\n* two\n* three\n* four\n\n## Values Hierarchy"), encoding="utf-8")
        plain = self.call("memory_propose_self_update", proposal)
        self.assertFalse(plain.get("ok"), plain)
        for value in ("false", "no", "False", "0", 0):
            self.assertFalse(self.call("memory_propose_self_update", {**proposal, "allow_destructive": value}).get("ok"))
        self.assertIn("allow_destructive", self.call(
            "memory_propose_self_update", {**proposal, "allow_destructive": "perhaps"})["error"])
        self.assertTrue(self.call("memory_propose_self_update", {**proposal, "allow_destructive": "true"}).get("ok"))

    def test_a_limit_never_hides_the_last_note(self):
        for number in range(4):
            self.call("memory_capture", {"title": f"Fact {number}", "content": f"The otter {number} swims."})
        whole = self.call("memory_timeline", {"days": 7})["count"]
        for limit in (-1, 0, "many", 1e999, None):
            self.assertEqual(self.call("memory_timeline", {"days": 7, "limit": limit})["count"], whole)
        self.assertEqual(self.call("memory_timeline", {"days": 7, "limit": "2"})["count"], 2)
        self.assertEqual(self.call("memory_timeline", {"days": 7, "limit": 2.0})["count"], 2)

    def test_a_chat_starts_with_an_empty_goal(self):
        for hint in (None, "", [], 5):
            answer = self.call("memory_session_start", {"task_hint": hint})
            self.assertTrue(answer.get("session_id") or "task_hint" in answer.get("error", ""), answer)
        self.assertTrue(self.call("memory_session_start", {"task_hint": None, "limit": None}).get("session_id"))


if __name__ == "__main__":
    unittest.main()
