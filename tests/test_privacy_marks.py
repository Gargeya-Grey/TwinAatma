"""Which metadata keeps a note private: the lists of the life simulator, one block at a time.

`tests/life/data.json` was written by somebody who had not seen `knowledgeos/marks.py`.
"""
from __future__ import annotations

import json
import re
import unittest
from pathlib import Path

import support  # noqa: F401 - puts the checkout on the path
from knowledgeos.marks import unknown_level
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


class TheWrittenTable(unittest.TestCase):
    """The reference once promised "the usual words" in 12 languages. For 35 of the 132 marks no wording worked at all."""

    DOCS = Path(__file__).resolve().parents[1] / "docs"

    def table(self):
        found, language = {}, None
        for line in (self.DOCS / "private-marks.md").read_text(encoding="utf-8").splitlines():
            if line.startswith("## "):
                language = found.setdefault(line[3:], {})
            elif line.startswith("- `"):
                english, *written = re.findall(r"`([^`]+)`", line)
                language[english] = written
        return found

    def test_each_written_line_keeps_a_note_private(self):
        for language, marks in self.table().items():
            for english, written in marks.items():
                for line in (english, *written, *(line.casefold() for line in written)):
                    with self.subTest(language=language, line=line):
                        self.assertTrue(metadata_reason(note({"meta": f"title: x\n{line}"})))
                        self.assertIsNone(unknown_level(dict([line.split(": ", 1)])))  # and `doctor` does not call it unknown

    def test_the_tags_for_private_life_that_keep_a_note_back_are_written_down(self):
        words = re.findall(r"`([^`]+)`", (self.DOCS / "private-marks.md").read_text(encoding="utf-8").partition("The tag `personal`")[2].partition("\n\n")[0])
        self.assertEqual(len(words), 6)
        self.assertEqual([word for word in (*words, "personal", "personnel", "개인", "個人") if metadata_reason(note({"meta": f"title: x\ntags: [{word}]"}))], words)

    def test_a_no_after_a_key_about_who_sees_it_keeps_the_note_private(self):
        """`sharing: no` gave the note, and `sharing: yes` kept it back."""
        for key in ("sharing", "visibility", "sichtbarkeit", "visibilité", "可见性"):
            for value, private in (("no", True), ("false", True), ("none", True), ("nobody", True), ("private", True), ("public", False), ("everyone", False), ("", False)):
                with self.subTest(key=key, value=value):
                    self.assertEqual(bool(metadata_reason(note({"meta": f"title: x\n{key}: {value}"}))), private)
        self.assertIsNone(metadata_reason(note({"meta": "title: x\nsharing: yes"})))
        self.assertIsNone(metadata_reason(note({"meta": "title: x\nprivacy: none"})))

    def test_each_language_of_the_reference_has_each_mark_of_the_reference(self):
        private = (self.DOCS / "reference.md").read_text(encoding="utf-8").partition("## Private notes")[2].partition("\n## ")[0]
        marks = re.findall(r"`([^`]+)`", "".join(line for line in private.splitlines() if line.startswith("- `")).replace("The tag `personal`", ""))
        languages = re.findall(r"[A-Z]\w+", private.partition("the same marks in ")[2].partition(", each one written out")[0])
        self.assertEqual(len(languages), 12)
        self.assertEqual({language: list(written) for language, written in self.table().items()}, {language: marks for language in languages})

    def test_an_ordinary_line_with_a_word_near_private_closes_no_note(self):
        """`share: 200`, `personale: 12`, `status: closed`: written by a model that had not seen the lists."""
        lines = json.loads((Path(__file__).parent / "fixtures/ordinary-metadata.json").read_text(encoding="utf-8"))
        self.assertGreater(sum(map(len, lines.values())), 300)
        for language, ordinary in lines.items():
            for line in ordinary:
                with self.subTest(language=language, line=line):
                    self.assertIsNone(metadata_reason(note({"meta": f"title: x\n{line}"})))


class BelowAnEmptyBlock(unittest.TestCase):
    def test_a_mark_below_an_empty_block_counts(self):
        """With PyYAML, `test_privacy_yaml_oracle.py` asks the same of thousands of texts."""
        from knowledgeos.remembering import marked_excluded

        for above in ("---\n---\n", "---\n\n---\n\n", "---\n# header\n---\n", "---\n...\n", "---\n...\n---\n", "---\n--- # two\n\n\n",
                      "---\r\n# header\r\n---\r\n"):
            for mark in ("privacy: private", "title: x\nmetadata: {privacy: private}", 'title: x\n"priv\\u0061cy": private', "{access: restricted}",
                         "tags: &x [restricted]", "tags: &x\n  - fine\n  - restricted", '"\\U00000070rivacy": "\\U00000070rivate"', "? privacy\n: private",
                         "!!str privacy: !!str private", "{share: no}", "a: &b {confidential: yes}", "*x : y\nvisibility: only me",
                         '{"title": "x", "privacy": "private"}', "privacy: private\nnote: words"):
                for end in ("---\nThe body.", "--- # end\nThe body.", "...\nThe body.", "\nThe body.", ""):
                    with self.subTest(above=above, mark=mark, end=end):
                        self.assertTrue(marked_excluded(f"{above}{mark}\n{end}\n"))
            with self.subTest(above=above):
                self.assertFalse(marked_excluded(f"{above}title: A day\n---\nWe spoke about privacy: private rooms cost more.\n"))

    def test_a_large_text_below_an_empty_block_is_judged_at_once(self):
        """Every request asks it of every note, so its time may not grow with the square of the size."""
        import time
        from knowledgeos.remembering import metadata_reason

        for part in ("\n", "key: value here\n", ":", "word ", "&a ", "*a ", "\n  - x", "tags: [", "privacy: [", "&a tags: [", "tags:\n - ", "no\ntags: [", "tags: ", " ", "- ", "privacy: open, "):
            with self.subTest(part=part):
                started = time.process_time()
                metadata_reason("---\n---\n\n{x\n" + part * 20_000 + "\n---\nWords.\n")
                self.assertLess(time.process_time() - started, 1)

    def test_an_ordinary_text_below_an_empty_block_or_a_framed_title_is_shared(self):
        from knowledgeos.remembering import marked_excluded

        for above in ("---\n# Meeting Notes\n---\n", "---\n---\n\n", "---\n\n---\n\n", "---\n---\n"):
            for text in ("Date: 2026-12-28\nWe discussed launch.", "- **Step 1**: buy milk\n- **Step 2**: call mom", "**Summary**: everything went fine.",
                         "[Plan](plan.md): done\nMore words.", "Status: private beta starts on Monday\nWe are ready.", "Private: call mom\nThen the shop.",
                         "Visibility: high\nWind: light", "**privacy:** private\nMore words.", "Access: the restricted road is closed\nTake the other one.", "| a: b | c |\n|---|---|\n| 1 | 2 |", "> Anna: the secret is time\n> Ben: yes",
                         "Todo: {one}, [two\nMore words.\n\nprivacy: private rooms cost more"):
                for end in ("", "\n\nMore words.") + (() if above == "---\n---\n" else ("\n\n---\n\nMore words.",)):
                    with self.subTest(above=above, text=text, end=end):
                        self.assertFalse(marked_excluded(above + text + end + "\n"))


if __name__ == "__main__":
    unittest.main()
