"""Which metadata keeps a note private: the lists of the life simulator, one block at a time.

`tests/life/data.json` was written by somebody who had not seen `knowledgeos/marks.py`.
"""
from __future__ import annotations

import json
import unittest
from pathlib import Path

import support  # noqa: F401 - puts the checkout on the path
from knowledgeos.remembering import metadata_reason

DATA = json.loads((Path(__file__).parent / "life/data.json").read_text(encoding="utf-8").replace("¦", ""))


def note(entry) -> str:
    return "---\n" + entry["meta"] + "\n---\n\nThe body.\n"


class PrivacyMarks(unittest.TestCase):
    def test_a_note_that_a_person_marked_stays_private(self):
        for entry in DATA["private_notes"]:
            with self.subTest(why=entry["why"]):
                self.assertTrue(metadata_reason(note(entry)))

    def test_a_note_that_nobody_marked_is_in_memory(self):
        for entry in DATA["open_notes"]:
            with self.subTest(why=entry["why"]):
                self.assertIsNone(metadata_reason(note(entry)))

    def test_a_value_that_nobody_foresaw_keeps_the_note_private(self):
        for value in ("team", "wolf", "3", "[public, wolf]"):
            with self.subTest(value=value):
                self.assertTrue(metadata_reason(note({"meta": f"title: x\nprivacy: {value}"})))


if __name__ == "__main__":
    unittest.main()
