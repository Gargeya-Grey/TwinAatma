"""The fast search for a sensitive phrase gives the answer of the plain one."""
from __future__ import annotations

import random
import re
import sys
import unittest

import support  # noqa: F401 - puts the checkout on the path
from knowledgeos import remembering

# The rule as it is meant, with the case switched off by the library.
_CREDENTIALS = re.compile(
    r"-----BEGIN (?:[A-Z ]+ )?PRIVATE KEY-----"
    r"|\b(?:sk-[A-Za-z0-9_-]{16,}|gh[pousr]_[A-Za-z0-9]{16,}|AKIA[A-Z0-9]{16})\b"
    r"|\bBearer\s+[A-Za-z0-9._~+/-]{12,}"
    r"|\beyJ[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}"
    r"|\b(?:api[ _-]?key|access[ _-]?token|client[ _-]?secret|password|passwd|credential)"
    r"\s*[:=]\s*[\"']?[^\s\"',;]{4,}", re.I,
)
_SENSITIVE_DETAIL = re.compile(
    r"\b(?:biops\w*|malignan\w*|tumou?rs?|patholog\w*|chemotherap\w*|"
    r"radiotherap\w*|prenatal|psychiatr\w*|insulin|HIV|diabetes|cancer|"
    r"depression|bipolar(?:\s+disorder)?|mental\s+health|hospitali[sz]ed|"
    r"(?:clinical|medical)\s+(?:findings?|histor(?:y|ies)|records?|results?|"
    r"conditions?|diagnos\w*|treatments?|tests?|samples?|reports?|specimens?|care|details?)|"
    r"(?:test|scan|specimen)\s+(?:results?|findings?|reports?)|care\s+plan|"
    r"undergoing\s+(?:treatment|surgery)|"
    r"salary|debt|bank\s+account|net\s+worth|take[ -]home\s+pay|"
    r"(?:loan|account)\s+balance|routing\s+number|financial\s+(?:records?|details?)|"
    r"(?:private|personal)\s+(?:phone|email|address|contact|mobile)|"
    r"home\s+address|mobile\s+number)\b", re.I,
)
SEARCHES = [(remembering._CREDENTIALS, _CREDENTIALS), (remembering._SENSITIVE_DETAIL, _SENSITIVE_DETAIL)]
# One phrase, or more, for each expression.
PHRASES = [
    "-----BEGIN RSA PRIVATE KEY-----", "-----BEGIN PRIVATE KEY-----", "sk-abcdefghijklmnop1234",
    *(f"gh{kind}_abcdefghijklmnop1234" for kind in "pousr"), "AKIAABCDEFGHIJKLMNOP", "Bearer abcdefghijkl.mnop",
    "eyJabcdefgh.abcdefgh.abcdefgh", "api key: abcd1234", "access_token=abcd1234", "client-secret: 'abcd1234",
    "password = abcd1234", "passwd:abcd1234", "credential: abcd1234",
    "biopsy", "malignant", "tumor", "tumours", "pathology", "chemotherapy", "radiotherapy", "prenatal", "psychiatric",
    "insulin", "HIV", "diabetes", "cancer", "depression", "bipolar disorder", "bipolar", "mental health", "hospitalised",
    "hospitalized", "clinical findings", "medical history", "medical histories", "medical diagnosis", "clinical care",
    "test results", "scan report", "specimen findings", "care plan", "undergoing surgery", "salary", "debt",
    "bank account", "net worth", "take-home pay", "take home pay", "loan balance", "account balance", "routing number",
    "financial records", "private phone", "personal mobile", "home address", "mobile number",
]
OTHER_FORMS = {"i": "iIİı", "s": "sSſ", "k": "kKK"}


def in_other_forms(rng: random.Random, text: str) -> str:
    return "".join(rng.choice(OTHER_FORMS.get(char.lower(), char + char.swapcase())) for char in text)


class FastSearchTests(unittest.TestCase):
    def test_no_character_of_another_alphabet_makes_a_difference(self):
        """Every character there is, in place of a letter, before a phrase and after it."""
        for char in map(chr, range(sys.maxunicode + 1)):
            if char.isascii() or not (char.isalnum() or char.isspace() or char.lower() != char):
                continue
            for text in (f"b{char}ops", f"care{char}plan", f"in{char}ulin", f"net worth{char}", f"{char}hiv"):
                self.assertEqual(bool(remembering._SENSITIVE_DETAIL.search(text)),
                                 bool(_SENSITIVE_DETAIL.search(text)), ascii(text))
            text = f"to{char}en ac{char}ess-to{char}en: abcd1234"
            self.assertEqual(bool(remembering._CREDENTIALS.search(text)), bool(_CREDENTIALS.search(text)), ascii(text))

    def test_every_phrase_is_found_in_any_case(self):
        rng = random.Random(20261225)
        for phrase in PHRASES:
            for _ in range(20):
                written = in_other_forms(rng, phrase)
                self.assertTrue(any(fast.search(f"so {written} is") for fast, _plain in SEARCHES), ascii(written))

    def test_random_texts_get_the_same_answer(self):
        rng = random.Random(7)
        words = [*PHRASES, *(word for phrase in PHRASES for word in phrase.split()), "her", "note", "İ", "ß", "ｋ", "語", "-"]
        answers = set()
        for _ in range(20000):
            text = rng.choice(["", " ", "\n", ".", "-"]).join(rng.choice(words) for _ in range(rng.randint(1, 4)))
            cut = rng.randrange(len(text))
            text = in_other_forms(rng, text[:cut] + text[cut + rng.randint(0, 1):])
            for number, (fast, plain) in enumerate(SEARCHES):
                expected = bool(plain.search(text))
                answers.add((number, expected))
                self.assertEqual(bool(fast.search(text)), expected, ascii(text))
        self.assertEqual(len(answers), 4, "the texts never gave one of the two answers")


if __name__ == "__main__":
    unittest.main()
