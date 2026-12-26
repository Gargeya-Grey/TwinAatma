"""What a host learns before any call: what this server is for, and which tools may run without a question.

Codex in `codex exec`, and any host that asks before a tool that may change something, cancels
every call of a server that says nothing about its tools.
"""
from __future__ import annotations

import hashlib
import json
import unittest

from support import TempVaultCase

from knowledgeos.mcp_server import MCPServer

# What a tool does to the person's files. A new tool belongs in one of the three.
CHANGES_NOTHING = {
    "memory_self_get": {}, "memory_search": {"query": "tea"}, "memory_related": {"path_or_id": "People/Self.md"},
    "memory_get_note": {"path_or_id": "People/Self.md"}, "memory_decisions": {}, "memory_drift": {},
    "memory_timeline": {}, "memory_bootstrap_context": {"task_hint": "tea"}, "memory_pending_outcomes": {},
    "memory_list_self_proposals": {}, "memory_ops_status": {},
    # It always refuses. A host that asked "allow this?" would suggest that a yes in chat counts.
    "memory_accept_self_update": {"proposal_path": "People/Self-Proposals/any.md"},
}
ONLY_ADDS = {
    "memory_session_start": {"task_hint": "tea"}, "memory_breathe": {},
    "memory_capture": {"content": "I drink green tea in the morning."},
    "memory_propose_self_update": {"summary": "Tea", "section": "heuristics", "mode": "append",
                                   "proposed_markdown": "* Tea before coffee."},
    "memory_propose_note_update": {"path_or_id": "Decisions/tea.md", "summary": "Tea", "patch_markdown": "More tea."},
    "memory_propose_from_drift": {}, "memory_propose_from_lesson": {"path_or_id": "Decisions/tea.md"},
    "memory_session_end": {"summary": "We spoke about tea."},
}
ASK_FIRST = {"memory_forget", "memory_supersede", "memory_reject_self_update", "memory_record_outcome"}


class WhatAHostSees(TempVaultCase):
    def setUp(self) -> None:
        super().setUp()
        self.write("Decisions/tea.md", "---\ntype: decision\ntitle: Tea\noutcome_status: confirmed\n"
                                       "lesson: Buy more tea.\n---\n\nDrink tea.\n")
        self.server = MCPServer(self.vault)

    def ask(self, method: str, **params):
        return self.server.handle({"jsonrpc": "2.0", "id": 1, "method": method, "params": params})["result"]

    def notes(self) -> dict[str, str]:
        return {path.relative_to(self.vault).as_posix(): hashlib.sha256(path.read_bytes()).hexdigest()
                for path in self.vault.rglob("*.md")}

    def test_every_tool_has_a_place_and_says_so(self):
        tools = {tool["name"]: tool["annotations"] for tool in self.ask("tools/list")["tools"]}
        self.assertEqual(set(tools), {*CHANGES_NOTHING, *ONLY_ADDS, *ASK_FIRST})
        for name, hints in tools.items():
            with self.subTest(tool=name):
                self.assertEqual(hints, {"readOnlyHint": name in CHANGES_NOTHING,
                                         "destructiveHint": name in ASK_FIRST, "openWorldHint": False})

    def test_a_tool_that_may_run_without_a_question_changes_no_note(self):
        for name, arguments in {**CHANGES_NOTHING, **ONLY_ADDS}.items():
            with self.subTest(tool=name):
                before = self.notes()
                reply = self.ask("tools/call", name=name, arguments=arguments)
                after = self.notes()
                self.assertEqual(reply["isError"], name == "memory_accept_self_update", reply)
                self.assertEqual({path: after.get(path) for path in before}, before)
                if name in CHANGES_NOTHING:
                    self.assertEqual(after, before, "a new note appeared")

    def test_the_first_words_say_whose_memory_it_is_and_when_to_ask_it(self):
        # Codex hides the tools behind a search and shows its model the first 247 characters of
        # this text, and nothing else. Both orders have to stand there.
        text = self.ask("initialize")["instructions"]
        for needed in ("The person's own", "When they state a fact", "memory_capture", "unasked.",
                       "Before you answer about them", "memory_session_start."):
            self.assertIn(needed, text[:240])
        for needed in ("search files", "memory_search", "translate"):
            self.assertIn(needed, text.splitlines()[0])

    def test_a_fact_is_saved_in_the_language_it_was_told_in(self):
        """Both hosts wrote a Hindi and a Japanese fact down in English. The next question comes
        in the person's language, and a search by words then finds nothing."""
        tools = {tool["name"]: tool for tool in self.ask("tools/list")["tools"]}
        self.assertIn("in the language the person used", tools["memory_capture"]["description"])
        for name, field in (("memory_search", "query"), ("memory_session_start", "task_hint"),
                            ("memory_breathe", "task_hint"), ("memory_bootstrap_context", "task_hint")):
            asked = tools[name]["inputSchema"]["properties"][field]
            self.assertIn("in the language the person used", asked.get("description", ""), name)


if __name__ == "__main__":
    unittest.main()
