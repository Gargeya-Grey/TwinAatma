"""Which texts hold a credential: the lists of the life simulator, one text at a time.

`tests/life/data.json` was written by somebody who had not seen the recogniser. There are two answers.
A credential beside its word is refused, and a note that holds one is given to nobody (`holds_credential`).
A value further away is only not shown, and the note stays (`hide`). What an assistant is given counts.
"""
from __future__ import annotations

import json
import random
import re
import string
import time
import unittest
from pathlib import Path
from typing import NamedTuple

from support import TempVaultCase
from knowledgeos import importer
from knowledgeos.credentials import HIDDEN, hide, holds_credential, is_not_saved
from knowledgeos.memory import MemoryAPI, dispatch
from test_every_script import FACTS

# The invented secrets are stored in pieces, or a secret scanner takes them for real ones.
DATA = json.loads((Path(__file__).parent / "life/data.json").read_text(encoding="utf-8").replace("¦", ""))


def text_of(entry) -> str:
    return entry if isinstance(entry, str) else entry["text"]


def as_given(text: str, name: str = "") -> str:
    """What an assistant gets of a note with this text."""
    return "" if holds_credential(text) else hide(text, name)


def as_file_name(text: str) -> str:
    return "Inbox/2026-12-28-" + "-".join(re.findall(r"\w+", text))[:60] + ".md"


ORDINARY = [*map(text_of, DATA["not_credentials"]), *map(text_of, DATA["facts"]), *map(text_of, DATA["requests"]),
            *(sentence for pair in FACTS.values() for sentence in pair)]


class WhatIsACredential(unittest.TestCase):
    def test_each_credential_is_recognised(self):
        """An entry with a `value` may be saved. Then the value is not shown."""
        for entry in DATA["credentials"]:
            with self.subTest(text=entry["text"]):
                self.assertTrue(is_not_saved(entry["text"]) or "value" in entry)
                self.assertNotIn(entry.get("value", "a value"), as_given(entry["text"]))

    def test_a_letter_in_another_form_or_a_hidden_sign_does_not_hide_it(self):
        for text in ("pass​word: hunter2!Rain", "ｐａｓｓｗｏｒｄ: hunter2!Rain", "PASSWORD = hunter2!Rain"):
            with self.subTest(text=ascii(text)):
                self.assertTrue(holds_credential(text))

    def test_no_word_beside_it_hides_it_and_none_makes_one(self):
        """`İ` is the one letter whose small form is longer, so places in the two texts could differ."""
        for word in ("İstanbul", "Straße", "ﬁne", "ΑΣ", "नमस्ते"):
            for entry in DATA["credentials"]:
                text = f"{word}.{' ' if entry['text'][0] not in '#|' else chr(10) * 2}{entry['text']}"
                with self.subTest(text=text):
                    self.assertTrue(is_not_saved(text) or "value" in entry)
                    self.assertNotIn(entry.get("value", "a value"), as_given(text))
            for text in ORDINARY:
                with self.subTest(word=word, text=text):
                    self.assertFalse(is_not_saved(f"{word}. {text}"))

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
                self.assertEqual(as_given(shape % name), shape % name)

    def test_no_ordinary_text_is_taken_for_one(self):
        for text in ORDINARY:
            with self.subTest(text=text):
                self.assertFalse(is_not_saved(text))
                self.assertEqual(hide(text), text)

    def test_no_ordinary_text_is_taken_for_one_in_the_note_that_holds_it(self):
        """A note says its first words in its title, its description and its text, one line above the other."""
        for text in ORDINARY:
            with self.subTest(text=text):
                note = f"---\ntitle: {text}\ndescription: Inbox capture — {text}\n---\n\n# {text}\n\n{text}\n"
                self.assertEqual(as_given(note), note)

    def test_no_ordinary_text_is_taken_for_one_when_it_is_the_name_of_a_file(self):
        """The name of a note is its first words with `-` between them, and it is judged too."""
        for text in ORDINARY:
            with self.subTest(name=as_file_name(text)):
                self.assertFalse(holds_credential(as_file_name(text)))


class SentencesOfPeople(unittest.TestCase):
    """The value stands where people write it: `the password for the guest network is ...`, `... (tax site password)`.

    Until 0.6.2 the rule looked directly behind the word and found one value of six here. A rule that looked
    everywhere and refused the whole note took ordinary notes away. So the note stays, and the value is not shown.
    """
    SENTENCES = json.loads((Path(__file__).parent / "life/sentences.json").read_text(encoding="utf-8"))
    WORD = re.compile(r"passw|passc|passp|passk|pwd|pw\b|\bpass\b|contrase|clave|senha|palavra|kennwort|wachtwoord|has[łl]|şifre|parol|парол|密码|密碼|口令|パス|비밀|비번"
                      r"|암호|पास|مرور|السر|mot de passe", re.I)
    KINDS = {
        "Kaffee2024!": lambda rng, word: f"{word()}{rng.randint(1970, 2027)}!",
        "BlueTiger77": lambda rng, word: f"{word()}{word()}{rng.randint(10, 999)}",
        "sunny-Dog-42": lambda rng, word: f"{word().lower()}-{word()}-{rng.randint(10, 99)}",
        "garten5153#": lambda rng, word: f"{word().lower()}{rng.randint(1000, 9999)}#",
        "Sunshine1!": lambda rng, word: f"{word()}{rng.randint(1, 9)}!",
        "HERON2024": lambda rng, word: f"{word().upper()}{rng.randint(1970, 2027)}",
        "hunter22": lambda rng, word: f"{word().lower()}{rng.randint(10, 99)}",
        "Xk29fjLq81": lambda rng, word: "".join(rng.choices(string.ascii_letters + string.digits, k=8)) + "7k",
        "k9)Zx[2mQ;7Lp": lambda rng, word: "".join(rng.choices(string.ascii_letters + string.digits + "!#$%&*+-.;?@^_~()[]", k=10)) + "a7",
        "kuxgiv-Zabvix-4evxuv": lambda rng, word: "-".join(["".join(rng.choices(string.ascii_lowercase, k=6)), "Z" + "".join(rng.choices(string.ascii_lowercase, k=5)),
                                                            "4" + "".join(rng.choices(string.ascii_lowercase, k=5))]),
    }
    WORDS = "Kaffee Sommer Tiger Biscuit London Mango Regen Falke Paloma Zorro Winter Garten Luna Pizza Forest Sunshine Heron Mallorca".split()

    def given(self, half, kind, values, with_word):
        """``(how many, the texts whose value an assistant gets)``"""
        texts = [(text.replace("{}", value), value.rstrip("!")) for text in self.SENTENCES[half][kind]
                 if with_word is None or bool(self.WORD.search(text)) == with_word for value in values()]
        return len(texts), [text for text, value in texts if value in as_given(text)]

    def test_a_password_is_not_given_wherever_it_stands_in_the_sentence(self):
        """Each kind of value has its own bar: 0.6.3 was first built for one kind only, and an average did not show it."""
        for half, least in (("seen", 0.97), ("held_back", 0.90)):
            for kind, make in self.KINDS.items():
                rng = random.Random(f"{half} {kind}")
                with self.subTest(half=half, kind=kind):
                    count, given = self.given(half, "secret", lambda: [make(rng, lambda: rng.choice(self.WORDS)) for _ in range(3)], True)
                    self.assertGreater(count, 200)
                    self.assertGreater(1 - len(given) / count, least, given[::5])

    def test_without_a_word_for_a_password_only_a_random_one_is_known(self):
        """`docs/reference.md` says so. The bar is low, and it holds what is there."""
        rng = random.Random(20261231)
        for half in ("seen", "held_back"):
            count, given = self.given(half, "secret", lambda: [self.KINDS["Kaffee2024!"](rng, lambda: rng.choice(self.WORDS)), self.KINDS["Xk29fjLq81"](rng, None)], False)
            self.assertGreater(1 - len(given) / count, 0.55, half)

    def test_a_number_that_opens_something_is_not_given(self):
        for half, least in (("seen", 0.45), ("held_back", 0.34)):
            count, given = self.given(half, "code", lambda: ("4821", "280351"), None)
            self.assertGreater(1 - len(given) / count, least, given[::3])

    def test_talk_about_passwords_is_saved_and_nearly_never_changed(self):
        for half, most in (("seen", 2), ("held_back", 3)):
            texts = self.SENTENCES[half]["ordinary"]
            self.assertEqual(len(texts), 200)
            self.assertLessEqual(sum(map(is_not_saved, texts)), 1, half)
            self.assertLessEqual(sum(hide(text) != text for text in texts), most, half)


class AValueThatIsHidden(unittest.TestCase):
    """`HIDDEN` stands where the value stood, and nothing else of the text changes."""

    def hidden(self, text, *values):
        shown = text
        for value in values:
            self.assertEqual(shown.count(value), 1, text)
            shown = shown.replace(value, HIDDEN)
        self.assertEqual(hide(text), shown)

    PLACES = (  # one line for each branch of the rule
        ("Changed the password for the photo site last week, it is now HERON2024.", "HERON2024"),
        ("Kaffee2024! (tax site password)", "Kaffee2024!"),
        ("hunter22 <- that is the password of the printer", "hunter22"),
        ("Router admin password:\n\nBlueTiger77\n\nThe router stands in the hall.", "BlueTiger77"),
        ("## Passwords\n\n- Netflix: Kaffee1987\n- Library: Heron-Lake-42\n\n## Rooms\n\n- Kitchen: Plan-B-42\n", "Kaffee1987", "Heron-Lake-42"),
        ("## Passwords (for the family)\n\n1. Printer page: Mango2002!\n", "Mango2002!"),
        ("Passwords:\n- Netflix: Kaffee1987\n- Library: Lake42\n", "Kaffee1987", "Lake42"),
        ("| Site | User | Password |\n| --- | --- | --- |\n| Tax portal | maria87 | WinterMango58 |\n| Forum | maria87 | 48213377 |\n", "WinterMango58", "48213377"),
        ("Router login changed. The old password is dead.\nNew: BiscuitOtter77", "BiscuitOtter77"),
        ("I changed the password of the router after the update. The old one is dead. New: garten85", "garten85"),
        ("J'ai changé le mot de passe ce matin.\nAncien : supprimé de mes notes.\nNouveau : heron-Garten-91\n", "heron-Garten-91"),
        ("Cambio de la contraseña del agua\n- antes: la de siempre\n- ahora: london58\n", "london58"),
        ("Tax portal: maria@post.example / Kaffee1987", "Kaffee1987"),
        ("password=Kaffee1987;user=maria", "Kaffee1987;user=maria"),
        ("別荘のWiFiのパスワードはMallorca7です。", "Mallorca7"),
        ("办公室的WiFi密码是HERON2024，打印机在三楼。", "HERON2024"),
        ("पोर्टल का पासवर्ड बदल दिया, अब HERON2024 है", "HERON2024"),
        ("Код от сейфа в офисе: 7305", "7305"),
        ("The code of the garage door is 4821, the light is on the left.", "4821"),
        ("La clave del portal, desde enero, es Forest4!", "Forest4!"),
        ("The password for the phone is **kuxgiv-Zabvix-4evxuv**.", "kuxgiv-Zabvix-4evxuv"),
        ("The WiFi is Otter-Net and its password is “Lake42Heron”.", "Lake42Heron"),
        ("Ich habe das WLAN-Passwort geändert. Bis Mai war es Mango2002, seit Juni gilt Lake42Heron.", "Mango2002", "Lake42Heron"),
        ("clé wifi : 7K2M9QX4T1", "7K2M9QX4T1"),
        ("The network key of the router is 58213377402918465531.", "58213377402918465531"),
        ("The API key of the weather page is k3j9x2m4q8w7", "k3j9x2m4q8w7"),
        ("router pass: Lake42Heron", "Lake42Heron"),
        ("La clave del wifi es Lake42Heron", "Lake42Heron"),
        ("The pin of the card was changed in May to 7305.", "7305"),
    )

    def test_each_place_where_a_value_stands(self):
        for text, *values in self.PLACES:
            with self.subTest(text=text):
                self.hidden(text, *values)

    def test_a_number_further_away_from_the_word_pin_takes_no_note_away(self):
        for text in ("Pin this list, it is for all 4821 boats.", "The pin of the card was changed in May to 7305.", "Pin the note to the wall in room B: 4821 is the bus.",
                     "The PIN of the blue bike lock: 4471", "The door code of the hut 4471 is new.", "Das PIN Pad im Raum: 4471"):
            self.assertFalse(is_not_saved(text), text)
        self.assertTrue(is_not_saved("PIN: 7305"))

    def test_a_thing_beside_such_a_word_stays(self):
        """Each was hidden or refused by a version of the rule. One line for each guard."""
        for text in (
            "Login to web-prod-01 needs a key.",
            "The password reset happened on web-prod-01 yesterday evening.",
            "The staging server is srv-stage-02.\nLogin goes through the SSO of the office.",
            "We use claude-haiku-4-5-20251001 for the summaries, it saves tokens.",
            "Access tokens are encrypted with AES-256-GCM.",
            "My login for the tax portal is maria1987, the password is in 1Password.",
            "The user name is maria1987 and the password is in the safe.",
            "Finished the code review for PR 10482, two small remarks.",
            "Confirmation code 482913 for the museum, entrance at 11:30.",
            "The password reset takes 4500 ms on the old server.",
            "The door code changes every 1200 days.",
            "The password of room 2041 is with Ana.",
            "The alarm code changes when bus 4711 arrives.",
            "The commit is 9f3c2a7b1d and the password is in the vault.",
            "The password must be changed until 2027.",
            "The safe is from 1987, the code is with Ana.",
            "पिन कोड 560001 बेंगलुरु का है, दरवाज़ा नीला है",
            "The password hash is sha256-Kx9fLq2mT7.",
            "The password is stored in ${DB_PASSWORD_2024}.",
            "password: {{ vault.router_password_2024 }}",
            "The password policy is in docs/password-policy-2026.md.",
            "My public SSH key for the login: ssh-ed25519 " + "AAAAC3NzaC1lZDI1NTE5AAAAIJk2mN5pQ8rS1tV4wX7yZ0aB3cD6eF9gH2iJ5kL8mN1o maria@laptop",
            "The password manager is KeePass2 on Windows11.",
            "The password must have 12-16 signs.",
            "The meeting about passwords is on 2027-01-14 at 10:30.",
            "Boarding pass: LH2054, gate B42, seat 23A.",
            "The ski pass is ZM4471 and costs 49 euro.",
            "We pass user42 to the function getUser2.",
            "Exam: 50 of 100 points are needed to pass, room H2032.",
            "La palabra clave del anuncio es verano2026.",
            "pw 38 is the week of the fair.",
            "My bank asks for `[A-Za-z0-9]{12,64}` as password.",
            "The key store holds the password in the form PKCS#12.",
            "The script reads $PWD/build2026 and stops.",
            "The colour code of the garage door is 7016.",
            "The code for the phone app has 4821 lines.",
            "我用1Password家庭版，账单号是INV-20261231-07。",
        ):
            with self.subTest(text=text):
                self.assertFalse(is_not_saved(text))
                self.assertEqual(hide(text), text)

    def test_the_same_value_a_second_time(self):
        """Where no word tells what it is. A short one and a number can be another thing there."""
        self.assertEqual(hide("The router password is now Lake42Heron.\n\nMilo typed Lake42Heron twice, and `Lake42Heron` works."),
                         f"The router password is now {HIDDEN}.\n\nMilo typed {HIDDEN} twice, and `{HIDDEN}` works.")
        self.assertIn("4821 boats", hide("The code of the garage door is 4821.\n\nThe port has 4821 boats."))

    def test_what_is_hidden_once_stays_as_it_is(self):
        """The sign speaks of a password itself, so a text that holds it must not lose another word at the next reading."""
        for text, *_values in self.PLACES:
            self.assertEqual(hide(hide(text)), hide(text), text)

    def test_a_note_called_passwords_is_a_list_of_them(self):
        text = "Netflix: Lake42Heron\nBank: Mango2002!\n"
        self.assertEqual(hide(text, "Passwords"), f"Netflix: {HIDDEN}\nBank: {HIDDEN}!\n".replace(f"{HIDDEN}!", HIDDEN))
        for name in ("Mots de passe 2026", "Family passwords", "Zugangsdaten"):
            self.assertNotIn("Lake42Heron", hide(text, name), name)
        for name in ("Password policy", "Netflix", "Password reset flow"):
            self.assertIn("Lake42Heron", hide(text, name), name)

    def test_a_line_that_an_import_took_out_of_such_a_list(self):
        note = '---\ntitle: x\nsource: "memories.md ({})"\n---\n\nNetflix: Lake42Heron\n'
        self.assertNotIn("Lake42Heron", hide(note.format("Passwords")))
        self.assertIn("Lake42Heron", hide(note.format("Films")))

    def test_a_long_line_hides_nothing_from_the_rule(self):
        for before in (0, 150, 390, 410, 5000):
            for after in (0, 300, 5000):
                text = "So we talked. " * (before // 14) + "The password for the guest network is Kaffee2024! " + "And so on. " * (after // 11)
                self.assertNotIn("Kaffee2024", hide(text), (before, after))

    def test_the_time_grows_with_the_length(self):
        """Every request reads every note. The first form of this rule took a square of the length."""
        for unit in ("My password. A ", "x / y1. A password ", "a@b.example / Kaffee2024 ", "password:\n\n", "- a1 / b22222\n", "new: a1b2c3\npassword\n", "is ", "# passwords\n",
                     "|", "password | a1b2c3 |\n", "password a1b2c3 ", "密码", "пароль 7305 "):
            took = []
            for size in (50_000, 200_000):
                began = time.process_time()
                hide(unit * (size // len(unit)))
                took.append(time.process_time() - began)
            self.assertLess(took[1], max(0.3, took[0] * 10), unit)

    def test_any_text_can_be_read(self):
        rng = random.Random(20261231)
        parts = ("password", "Kaffee2024!", " ", "\n", "|", ":", "(", ")", "`", "密码", "は", "code", "4821", "new:", "- ", "# ", "/", "İ", "\u200b", "ｐａｓｓ", "${", "}", "is", "=", "…", "é", "\r\n", "\t")
        for _ in range(20000):
            text = "".join(rng.choices(parts, k=rng.randint(1, 14)))
            self.assertEqual(hide(text).count("\n"), text.count("\n"), ascii(text))
            is_not_saved(text)

    def test_a_picture_in_a_note_is_no_password(self):
        rng, signs = random.Random(20261231), string.ascii_letters + string.digits + "+/"
        for size in (2_000, 40_000, 400_000):
            for number in range(12):
                picture = "".join(rng.choices(signs, k=size))
                for text in (f"![plan](data:image/png;base64,{picture}==)", f"Token list\n\n[image1]: <data:image/jpeg;base64,{picture}>\n"):
                    self.assertFalse(is_not_saved(text), (size, number))
                    self.assertTrue(is_not_saved(f"{text}\nThe password of the router is Kaffee2024!"))


class AListOfPasswords(unittest.TestCase):
    """The reference says that a list below such a heading is kept back. So each form that people write is in here."""
    VALUES = {"Netflix": "Popcorn_ham7", "Router": "Quokka!2834", "Tax office": "Birch-Lane-79", "Photo site": "tulip1957rosa", "Forum": "HERON2025",
              "Bank": "Mango2002!", "School": "Zebra$Pasy7", "Bike shop": "x7Kq9vTz4m", "Library": "BlauerFalke83"}
    ROWS = {
        "- a: v": "- {}: {}", "* a: v": "* {}: {}", "1. a: v": "1. {}: {}", "a: v": "{}: {}", "- a - v": "- {} - {}", "- a v": "- {} {}", "- **a**: v": "- **{}**: {}",
        "- **a:** v": "- **{}:** {}", "- a: `v`": "- {}: `{}`", "- a: user / v": "- {}: milo / {}", "- a: user, v": "- {}: milo, {}", "- a: v (remark)": "- {}: {} (since May)",
        "- [ ] a: v": "- [ ] {}: {}", "### a, v": "### {}\n\n{}\n", "> - a: v": "> - {}: {}",
    }
    HEADS = ("## Passwords\n\n", "# Family passwords\n\n", "## 3. Passwords 2026\n\n", "Passwords\n=========\n\n", "Passwords\n---------\n\n", "**Passwords**\n\n", "**Passwords:**\n",
             "Passwords:\n", "Here are my passwords:\n\n", "# Logins and passwords\n\n", "- Passwords\n", "- **Passwords:**\n", "> [!info] Passwords\n")
    WORDS = """Passwords|Passcodes|PWs|Passwörter|Kennwörter|Zugangsdaten|Mots de passe|Codes d'accès|Identifiants|Contraseñas|Claves|Senhas|Palavras-passe|Password|Credenziali
        |Wachtwoorden|Inloggegevens|Hasła|Şifreler|Пароли|Доступы|パスワード|密码|密碼|口令|비밀번호|पासवर्ड|كلمات المرور|كلمات السر""".split("|")

    def text(self, head, row, values=None):
        rows = [row.format(*pair) for pair in (values or self.VALUES).items()]
        inside = "  " if head.startswith("- ") else ""
        if head.startswith(">") and not row.startswith(">"):
            inside = "> "
        return head + "\n".join(inside + line for text in rows for line in text.split("\n"))

    def given(self, text):
        shown = as_given(text)
        return [value for value in self.VALUES.values() if value.rstrip("!") in shown]

    def test_each_heading_with_each_kind_of_row(self):
        for head in self.HEADS:
            for name, row in self.ROWS.items():
                if row.startswith("#") and not head.startswith("#") or "{}: {}" == row and head[:1] in "->":
                    continue  # a heading below a line is no list of that line
                with self.subTest(head=head, row=name):
                    self.assertEqual(self.given(self.text(head, row)), [])

    def test_each_word_for_it(self):
        for word in map(str.strip, self.WORDS):
            for head in (f"## {word}\n\n", f"{word}:\n"):
                with self.subTest(head=head):
                    self.assertEqual(self.given(self.text(head, "- {}: {}")), [])

    def test_a_table_and_a_code_block(self):
        rows = "\n".join(f"| {name} | milo | {value} |" for name, value in self.VALUES.items())
        lines = "\n".join(f"{name}: {value}" for name, value in self.VALUES.items())
        for text in (f"| Site | User | Password |\n|---|---|---|\n{rows}", f"| Seite | Name | Kennwort |\n|---|---|---|\n{rows}", f"## Passwords\n\n| Site | User | Value |\n|---|---|---|\n{rows}",
                     f"## Passwords\n\n```\n{lines}\n```", f"Passwords:\n```\n{lines}\n```"):
            with self.subTest(text=text[:60]):
                self.assertEqual(self.given(text), [])

    def test_the_list_ends(self):
        """At the next heading, or at the first line that belongs to no list when only a line announced it."""
        after = "Plan: LISBON2024 with Milo."
        self.assertIn(after, hide(self.text("## Passwords\n\n", "- {}: {}") + f"\n\n## Travel\n\n{after}\n"))
        self.assertIn(after, hide(self.text("Passwords:\n", "- {}: {}") + f"\n\nThe rest is dull.\n\n{after}\n"))


ENTRIES = "- Wifi: {}", "* Wifi - {}", "1. Wifi {}", "2) Wifi = {}", "Wifi: {}", "- Wifi → {}", "- [ ] Wifi: {}", "- {}", "- {} (Wifi)", "- **Wifi** {}"
HEADINGS = "# Passwords\n", "# Passwords\n\n", "### Mots de passe\n\n", "Passwords\n===\n\n", "**Passwords**\n\n", "**Passwörter**\n", "Contraseñas:\n\n", "Here are my passwords:\n", "パスワード\n\n"


class Imported(NamedTuple):
    """An example that comes in as a file, by `twinaatma import`."""
    file: str
    text: str


class PlacesInTheReference(TempVaultCase):
    """Three reviews found the same fault: the reference named a kind of text ("a list below Passwords"), and the rule knew some forms of it.

    So the reference names forms and no kinds. Each entry of its two lists stands here word for word with examples, and an entry
    without examples fails. `{}` is the value. An example with a name is a note that is called so.
    """
    VALUES = ("Otter2031", "maple-ridge-42", "BlueWhale77", "sunflower88", "Pq7xT2mLw9", "GranitMond55", "tango_81x", "Harbor#Nine2")
    KEPT_BACK = {
        "in the sentence with the word for a password": ["The password for the guest network is now {}.", "Das Passwort vom Gastnetz ist jetzt {}.", "{} (wifi password)", "I changed the wifi password to {} on Monday."],
        "in the line just below that sentence, when the line holds only the value. It can stand behind a bullet when the sentence ends with a colon": [
            "The wifi password of the cabin is below.\n{}\n", "Wifi password at the cabin\n\n{}\n", "Wifi password at the cabin\n`{}`\n", "- Wifi password at the cabin:\n  - {}\n", "The wifi password is this one:\n- {}\n"],
        'in a table, in the column that is called "Password"': ["| Site | User | Password |\n|---|---|---|\n| Wifi | milo | {} |\n", "| Passwort | Seite |\n|---|---|\n| {} | Wifi |\n"],
        'in a list below a heading or a line that only says so ("# Passwords", "**Passwords**", "Here are my passwords:"), when each entry has a bullet, a number or a colon': [
            f"{head}{'- Bike: ask Milo' if row.startswith('- ') else '1. Bike: ask Milo'}\n{row}\n" for head in HEADINGS for row in ENTRIES],
        "in an entry that an import took out of such a list, when the heading stands in the imported file": [
            Imported("list.md", f"{head}{row}\n") for head in ("# Passwords\n\n", "My passwords:\n") for row in ("- Wifi: {}", "- Wifi - {}", "* Wifi {}")],
        'in a note with a name of at most three words that says so ("Passwords", "My passwords", "Family passwords 2026")': [
            (name, f"{row}\n") for name in ("Passwords", "My passwords", "Family passwords 2026", "Mots de passe", "my-old-passwords", "Meine Passwörter") for row in (*ENTRIES, "Wifi - {}", "Wifi {}", "Wifi = {}")],
    }
    CODES = ("4821", "73051", "904418", "20264817")
    CODE_KEPT_BACK = {"a door code or a PIN of four to eight numbers, in a sentence that names a code and what it opens": [
        "The code of the garage door is {}.", "Der Code für die Haustür ist {}.", "My phone unlocks with the PIN {}."]}
    GIVEN = {
        'a password of ordinary words ("my password is sunshine"), and one with fewer than six signs': ["my password is sunshine", "The password of the shed is ab12."],
        'most passwords in a text without a word for one ("Netflix: hunter22", "login: hunter22"), also below "Logins" or "PINs"': ["Netflix: hunter22", "login: hunter22", "# Logins\n\n- Netflix: hunter22", ("PINs", "- Netflix: hunter22")],
        'a list of another form: below a line that is no heading, entries without a bullet, a number or a colon ("Wifi - Otter2031")': ["**Passwords**\n\nWifi - Otter2031\nBank - BlueWhale77\n", "Passwords\n\nWifi - Otter2031\n"],
        'a list in a note with a longer name ("Online accounts and passwords") or with a number that is no year ("Passwords v2")': [("Online accounts and passwords", "- Wifi: Otter2031"), ("Passwords v2", "- Wifi: Otter2031")],
        'a list in an imported file that says only in its file name what it holds. Write "# Passwords" above the list first': [Imported("Passwords.md", "- Wifi: Otter2031\n- Bank: BlueWhale77\n")],
        'the key of a program that you bought ("Key: 7H2K-99PL-QQ31"), and a door code with a letter in it': ["Key: 7H2K-99PL-QQ31", "The code of the garage door is 48B1."],
        "a bank account number, and the number of a passport": ["My bank account has the number 4479120833.", "My passport number is C01X00T47."],
    }

    @staticmethod
    def entries(opening):
        text = (Path(__file__).parents[1] / "docs/reference.md").read_text(encoding="utf-8").partition("## Passwords and keys")[2].partition("\n## ")[0]
        listed = text.partition(opening)[2].partition("\n\n")[2].partition("\n\n")[0]
        return [" ".join(entry.split()) for entry in re.split(r"(?m)^- ", listed)[1:]]

    def given(self, example, value=""):
        """What an assistant gets of the example, and what it holds."""
        if isinstance(example, Imported):
            source = self.root / example.file
            source.write_text(example.text.replace("{}", value), encoding="utf-8")
            api = MemoryAPI(self.vault)
            report = importer.import_path(api, source)
            self.assertTrue(report["paths"] or report["withheld_by_policy"], report)
            return "\n".join(api.get_note(path)["body"] for path in report["paths"])
        name, text = example if isinstance(example, tuple) else ("", example)
        return as_given(text.replace("{}", value), name)

    def test_each_entry_of_the_reference_has_its_examples_here(self):
        self.assertEqual(self.entries("The value is looked for in these places."), [*self.KEPT_BACK, *self.CODE_KEPT_BACK])
        self.assertEqual(self.entries("These are not recognised"), list(self.GIVEN))

    def test_what_it_says_is_kept_back_is(self):
        for table, values in ((self.KEPT_BACK, self.VALUES), (self.CODE_KEPT_BACK, self.CODES)):
            for entry, examples in table.items():
                for example in examples:
                    with self.subTest(entry=entry[:40], example=example):
                        self.assertEqual([value for value in values if value in self.given(example, value)], [])

    def test_what_it_says_is_given_is(self):
        """When the rule learns one of these, the reference has to say so too."""
        for entry, examples in self.GIVEN.items():
            for example in examples:
                with self.subTest(entry=entry[:40], example=example):
                    self.assertNotIn(HIDDEN, self.given(example))
                    self.assertTrue(self.given(example))


class NamesOfThings(unittest.TestCase):
    """`FritzBox7590` is built as a password is. Beside such a word one word can be hidden, and nothing else is lost.

    0.6.3 was first built so that a note whose name read like a password was given to nobody, and 180 of 532 such facts
    were saved with `ok` and never found. A new text is refused only for a clear one.
    """
    NAMES = """iPhone15 Galaxy24 PS5 Windows11 Office365 macOS15 Ubuntu24 PostgreSQL16 Python313 Auth0 OAuth2 SHA256 HTTP403 ISO27001 web01 db01 srv02 prod01 staging01 node03 nas02 pi4 ESP8266
        FritzBox7590 Livebox6 DS920 TV55 Room101 Raum204 Klasse10a Sprint24 Terminal2 Haus12 YubiKey5 Nokia3310 Thinkpad480 MacBook14 Golf7 HERON-4711 JIRA-231 gitlab01 backup03 drucker01 shop24
        user42 milo77 admin01 win2019 server2022 booking24 LH2054 CS50x MATH204""".split()
    # A word that goes on behind the letters of one for a key or a password, and capital letters further on.
    LONGER_WORDS = ("Ключи от квартиры на Садовой отдал соседке.", "Дача: ключи от сарая у Николая.", "Ключица у Марии срослась, снимок в Больнице на Лесной.",
                    "Паролями на Складе занимается Иво.", "Парольная защита на Принтере в Офисе включена.", "Ключевая встреча с Анной Петровной в Музее.",
                    "Schlüsselblumen aus Oberbayern stehen bei Tante Greta.", "كلمة السرية عند Anna Schmidt.", "密钥由Anna Schmidt保管。", "पासवर्डों की सूची Anna के पास है।")
    SAID = ("The password reset on {} needs a restart.", "Password for {}: ask Milo.", "The password for {} is with Jonas.", "Reset the {} password in spring.", "The {} admin forgot the password again.",
            "The door code of {} hangs in the hall.", "Das Passwort für {} hat Jonas.", "Le mot de passe de {} est chez Jonas.", "{}的密码在Jonas那里。")

    def test_no_such_fact_is_refused_and_most_say_the_name(self):
        hidden = []
        for said in self.SAID:
            for name in self.NAMES:
                text = said.format(name)
                with self.subTest(text=text):
                    self.assertFalse(is_not_saved(text))
                    self.assertFalse(holds_credential(as_file_name(text)))
                    self.assertEqual(hide(text).replace(HIDDEN, name), text)
                hidden += [text] * (hide(text) != text)
        self.assertLess(len(hidden), len(self.SAID) * len(self.NAMES) // 8, hidden[:9])

    def test_a_longer_word_is_no_label_of_what_follows_it(self):
        for text in self.LONGER_WORDS:
            with self.subTest(text=text):
                self.assertFalse(is_not_saved(text))
                self.assertFalse(holds_credential(as_file_name(text)))
        for text in ("парольKaffee2024!", "пароль: Kaffee2024!", "ключ: hT5kPq9wXz2m", "密码Kaffee2024!"):
            with self.subTest(text=text):
                self.assertTrue(holds_credential(text))

    def test_a_setting_is_no_password_of_the_word_before_it(self):
        for text in ("密码哈希从 SHA256 换成 bcrypt,cost=12,单次约 250ms", "Password hashes moved from SHA256 to bcrypt,cost=12 in May.",
                     "The password check runs with argon2id,memory=64,threads=4 since May.", "Our password rule is scrypt,n=16384,r=8."):
            with self.subTest(text=text):
                self.assertFalse(is_not_saved(text))


class WhatIsSaved(TempVaultCase):
    def test_a_credential_is_refused_without_an_echo_or_a_trace(self):
        text = "The router password is hunter2!Rain"
        answer = dispatch(self.api(), "memory_capture", {"content": text})
        self.assertFalse(answer.get("ok"), answer)
        self.assertNotIn("hunter2", json.dumps(answer))
        self.assertFalse([path for path in self.vault.rglob("*") if path.is_file() and b"hunter2" in path.read_bytes()])


if __name__ == "__main__":
    unittest.main()
