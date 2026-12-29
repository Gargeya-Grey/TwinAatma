"""Which texts hold a credential: the lists of the life simulator, one text at a time.

`tests/life/data.json` was written by somebody who had not seen the recogniser. A credential
that is missed goes into memory, and an ordinary text that is refused is lost, so both count.
"""
from __future__ import annotations

import json
import re
import unittest
from pathlib import Path

from support import TempVaultCase
from knowledgeos.credentials import holds_credential
from knowledgeos.memory import dispatch
from test_every_script import FACTS

# The invented secrets are stored in pieces, or a secret scanner takes them for real ones.
DATA = json.loads((Path(__file__).parent / "life/data.json").read_text(encoding="utf-8").replace("¦", ""))


def text_of(entry) -> str:
    return entry if isinstance(entry, str) else entry["text"]


def as_file_name(text: str) -> str:
    return "Inbox/2026-12-28-" + "-".join(re.findall(r"\w+", text))[:60] + ".md"


ORDINARY = [*map(text_of, DATA["not_credentials"]), *map(text_of, DATA["facts"]), *map(text_of, DATA["requests"]),
            *(sentence for pair in FACTS.values() for sentence in pair)]


class WhatIsACredential(unittest.TestCase):
    def test_each_credential_is_recognised(self):
        for text in map(text_of, DATA["credentials"]):
            with self.subTest(text=text):
                self.assertTrue(holds_credential(text))

    def test_a_letter_in_another_form_or_a_hidden_sign_does_not_hide_it(self):
        for text in ("pass​word: hunter2!Rain", "ｐａｓｓｗｏｒｄ: hunter2!Rain", "PASSWORD = hunter2!Rain"):
            with self.subTest(text=ascii(text)):
                self.assertTrue(holds_credential(text))

    def test_no_word_beside_it_hides_it_and_none_makes_one(self):
        """`İ` is the one letter whose small form is longer, so places in the two texts could differ."""
        for word in ("İstanbul", "Straße", "ﬁne", "ΑΣ", "नमस्ते"):
            for text in map(text_of, DATA["credentials"]):
                with self.subTest(word=word, text=text):
                    self.assertTrue(holds_credential(f"{word}. {text}"))
            for text in ORDINARY:
                with self.subTest(word=word, text=text):
                    self.assertFalse(holds_credential(f"{word}. {text}"))

    def test_no_ordinary_text_is_taken_for_one(self):
        for text in ORDINARY:
            with self.subTest(text=text):
                self.assertFalse(holds_credential(text))

    def test_no_ordinary_text_is_taken_for_one_when_it_is_the_name_of_a_file(self):
        """The name of a note is its first words with `-` between them, and it is judged too."""
        for text in ORDINARY:
            with self.subTest(name=as_file_name(text)):
                self.assertFalse(holds_credential(as_file_name(text)))


class WhatIsSaved(TempVaultCase):
    def test_a_credential_is_refused_without_an_echo_or_a_trace(self):
        text = "The router password is hunter2!Rain"
        answer = dispatch(self.api(), "memory_capture", {"content": text})
        self.assertFalse(answer.get("ok"), answer)
        self.assertNotIn("hunter2", json.dumps(answer))
        self.assertFalse([path for path in self.vault.rglob("*") if path.is_file() and b"hunter2" in path.read_bytes()])


if __name__ == "__main__":
    unittest.main()
