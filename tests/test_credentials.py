"""Which texts hold a credential: the lists of the life simulator, one text at a time.

`tests/life/data.json` was written by somebody who had not seen the recogniser. A credential
that is missed goes into memory, and an ordinary text that is refused is lost, so both count.
"""
from __future__ import annotations

import json
import random
import re
import string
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

    def test_a_chance_word_inside_does_not_excuse_it(self):
        """A random password with `xxx`, `your` or a `$` in it is judged like the same one with `zzz` or `Q`."""
        rng, missed, judged = random.Random(20261229), {"signs": [], "letters": []}, 0
        letters = string.ascii_letters + string.digits
        for _ in range(20000):
            kind, size = rng.choice((("signs", rng.randint(9, 16)), ("letters", rng.randint(20, 40))))
            signs = [rng.choice(letters + "!#%*@^?+~" * (kind == "signs")) for _ in range(size)]
            word, plain = rng.choice((("xxx", "zzz"), ("XXX", "ZZZ"), ("your", "zoqz"), ("fake", "zqke"), ("sample", "zqmqle"), ("$", "Q"), ("abcdef", "zbqdzf")))
            at = 0 if word == "$" else rng.randint(0, size - len(word))
            shape = rng.choice(("password: {}", "password = '{}'", "The API key is {}", "postgres://db:{}@db.local/app"))
            texts = [shape.format("".join(signs[:at]) + part + "".join(signs[at + len(word):])) for part in (word, plain)]
            if kind == "signs" and not re.search(r"[!#%*^?+~]", texts[0]) or "://" in shape and "@" in "".join(signs):
                continue
            if holds_credential(texts[1]):
                judged += 1
                missed[kind] += [] if holds_credential(texts[0]) else [texts[0]]
        self.assertGreater(judged, 10000)
        self.assertLess(len(missed["signs"]), judged // 1000, missed["signs"][:9])  # `3sampleuhd` is made of words
        self.assertLess(len(missed["letters"]), judged // 200, missed["letters"][:9])

    def test_a_reference_to_a_variable_is_none(self):
        rng = random.Random(20261229)
        for _ in range(3000):
            name = rng.choice(string.ascii_uppercase) + "".join(rng.choice(string.ascii_uppercase + string.digits + "_") for _ in range(rng.randint(3, 24)))
            for shape in ("password: ${%s}", "password=${%s}", "(password: ${%s}).", "PASSWORD=$%s", "token: {{ %s }}", "Bearer ${%s}", "postgres://db:${%s}@db.local/app"):
                self.assertFalse(holds_credential(shape % name), shape % name)

    def test_no_ordinary_text_is_taken_for_one(self):
        for text in ORDINARY:
            with self.subTest(text=text):
                self.assertFalse(holds_credential(text))

    def test_no_ordinary_text_is_taken_for_one_in_the_note_that_holds_it(self):
        """A note says its first words in its title, its description and its text, one line above the other."""
        for text in ORDINARY:
            with self.subTest(text=text):
                self.assertFalse(holds_credential(f"---\ntitle: {text}\ndescription: Inbox capture — {text}\n---\n\n# {text}\n\n{text}\n"))

    def test_no_ordinary_text_is_taken_for_one_when_it_is_the_name_of_a_file(self):
        """The name of a note is its first words with `-` between them, and it is judged too."""
        for text in ORDINARY:
            with self.subTest(name=as_file_name(text)):
                self.assertFalse(holds_credential(as_file_name(text)))


class SentencesOfPeople(unittest.TestCase):
    """The value stands where people write it: `the password for the guest network is ...`, `... (tax site password)`.

    Until 0.6.2 the rule looked directly behind the word. It found 309 of 1,920 passwords here, and 22 of
    200 numbers. Not every sentence has a word that names a password, so not every value can be found.
    """
    SENTENCES = json.loads((Path(__file__).parent / "life/sentences.json").read_text(encoding="utf-8"))
    WORD = re.compile(r"pass|pwd|pw\b|token|key|login|contrase|clave|senha|kennwort|wachtwoord|has[łl]|şifre|парол|ключ|токен|密|令牌|パス|トークン|비밀|토큰|पास|टोकन|مرور|chiave|clé|schlüssel", re.I)

    def rate(self, kind, values, word=None):
        texts = [text.replace("{}", value) for half in ("seen", "held_back") for text in self.SENTENCES[half][kind]
                 if word is None or word.search(text) for value in values]
        missed = [text for text in texts if not holds_credential(text)]
        return 1 - len(missed) / len(texts), missed

    def test_a_password_is_found_wherever_it_stands_in_the_sentence(self):
        values = ("Kaffee2024!", "BlueTiger77", "Xk29fjLq81", "sunny-Dog-42", "garten5153#", "u2i5nh180hsrpy7k")
        found, missed = self.rate("secret", values, self.WORD)
        self.assertGreater(found, 0.90, missed[::20])
        self.assertGreater(self.rate("secret", values)[0], 0.75)

    def test_most_numbers_beside_a_word_for_a_code_are_found(self):
        found, missed = self.rate("code", ("4821", "280351"), re.compile(r"code|código|codice|\bpin|пин|код|暗証|密码|비밀번호|رمز", re.I))
        self.assertGreater(found, 0.75, missed)

    def test_talk_about_passwords_is_no_password(self):
        texts = [text for half in ("seen", "held_back") for text in self.SENTENCES[half]["ordinary"]]
        self.assertLessEqual(sum(map(holds_credential, texts)), len(texts) // 100, [text for text in texts if holds_credential(text)])

    def test_a_long_line_hides_nothing(self):
        for before in (0, 150, 390, 410, 5000):
            for after in (0, 300, 5000):
                text = "So we talked. " * (before // 14) + "The password for the guest network is Kaffee2024! " + "And so on. " * (after // 11)
                self.assertTrue(holds_credential(text), (before, after))

    def test_a_picture_in_a_note_is_no_password(self):
        rng, signs = random.Random(20261231), string.ascii_letters + string.digits + "+/"
        for size in (2_000, 40_000, 400_000):
            for number in range(12):
                picture = "".join(rng.choices(signs, k=size))
                for text in (f"![plan](data:image/png;base64,{picture}==)", f"Token list\n\n[image1]: <data:image/jpeg;base64,{picture}>\n"):
                    self.assertFalse(holds_credential(text), (size, number))
                    self.assertTrue(holds_credential(f"{text}\nThe password of the router is Kaffee2024!"))


class WhatIsSaved(TempVaultCase):
    def test_a_credential_is_refused_without_an_echo_or_a_trace(self):
        text = "The router password is hunter2!Rain"
        answer = dispatch(self.api(), "memory_capture", {"content": text})
        self.assertFalse(answer.get("ok"), answer)
        self.assertNotIn("hunter2", json.dumps(answer))
        self.assertFalse([path for path in self.vault.rglob("*") if path.is_file() and b"hunter2" in path.read_bytes()])


if __name__ == "__main__":
    unittest.main()
