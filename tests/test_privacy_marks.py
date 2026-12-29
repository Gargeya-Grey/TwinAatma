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

    def test_each_word_is_judged_although_no_word_is_read_twice(self):
        """The reader skips what it has judged. A plain one that reads every value whole says the same."""
        import random
        import re
        from knowledgeos import marks, remembering

        def plainly(text: str) -> bool:
            start = 0
            for end in remembering._ENTRY_SIGN.finditer(text):
                key, start = text[start:end.start()].strip().lstrip("?- "), end.end()
                value = remembering._ENTRY_VALUE.match(text, start) if end[0] == ":" and len(key) <= 100 else None
                words = next(filter(None, value.groups()), "") if value else ""
                if any(marks.plain(remembering._YAML_COMMENT.sub("", word).strip(" \t-\"'[]")) in marks.closing_words(key)
                       for word in re.split(r"[,\n]", words)):
                    return True
            return False

        cut = "tags:\n- tags: [\n- owner]s,"  # the bracket ends the last word for the second key only
        self.assertTrue(plainly(cut) and remembering._says_private(cut.split("\n")))
        parts = ["tags: [", "privacy: [", "share: ", "tags:\n - ", "private: ", "tags", "privacy", "private", "public", "no", "yes", "restricted",
                 "confidential", "day", ": ", ",", ", ", "\n", "\n- ", "\n  - ", " [", "]", "{", "}", " # c", "'", "? ", "open", "a b", "x" * 120]
        rnd, private = random.Random(7), 0
        for _ in range(20_000):
            lines = [line for line in "".join(rnd.choices(parts, k=rnd.randint(2, 40))).split("\n") if line.strip()]
            text = re.sub(r"\n[ \t]*:(?=\s)", ":", "\n".join(lines))
            private += plainly(text)
            self.assertEqual(remembering._says_private(lines), plainly(text), text)
        self.assertGreater(private, 500)

    def test_an_ordinary_text_below_an_empty_block_or_a_framed_title_is_shared(self):
        from knowledgeos.remembering import marked_excluded

        for above in ("---\n# Meeting Notes\n---\n", "---\n---\n\n", "---\n\n---\n\n", "---\n---\n"):
            for text in ("Date: 2026-12-28\nWe discussed launch.", "- **Step 1**: buy milk\n- **Step 2**: call mom", "**Summary**: everything went fine.",
                         "[Plan](plan.md): done\nMore words.", "Status: private beta starts on Monday\nWe are ready.", "Private: call mom\nThen the shop.",
                         "Access: the restricted road is closed\nTake the other one.", "| a: b | c |\n|---|---|\n| 1 | 2 |", "> Anna: the secret is time\n> Ben: yes",
                         "Todo: {one}, [two\nMore words.\n\nprivacy: private rooms cost more"):
                for end in ("", "\n\nMore words.") + (() if above == "---\n---\n" else ("\n\n---\n\nMore words.",)):
                    with self.subTest(above=above, text=text, end=end):
                        self.assertFalse(marked_excluded(above + text + end + "\n"))


if __name__ == "__main__":
    unittest.main()
