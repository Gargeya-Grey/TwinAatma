"""Scripts that put no space between words.

The index, and `\\w+`, cut text at spaces and punctuation. Japanese, Chinese, Thai, Lao,
Khmer and Myanmar are written without spaces, so a whole sentence is one word there, and
neither a question nor a copy repeats that word exactly.

`spaced` puts a space around each letter of these scripts. The text index receives every
text in this form, so it holds each letter as a word of its own, and a phrase of letters
finds any part of a sentence. Korean goes into the index the same way: it has spaces, but
a particle or an ending is written onto the word. Text in other scripts is not changed.

One letter can also be written in two ways: as one sign, or in parts. A keyboard gives one
sign. A Mac app that names a file writes the parts, so "회" and "ガ" are two signs each there.
`composed` gives the one sign. Every text, name and question goes through it before it is
compared with another.
"""
from __future__ import annotations

import re
import unicodedata

_HAN = "々-〇㐀-䶿一-鿿豈-﫿\U00020000-\U0003ffff"
_KATAKANA = "ァ-ヺー-ヿ"
_HIRAGANA = "ぁ-ゟ"
_SOUTHEAST_ASIAN = "฀-໿က-႟ក-៿"
_HANGUL = "가-힣"
BY_LETTER = re.compile(f"[{_HAN}{_KATAKANA}{_HIRAGANA}{_SOUTHEAST_ASIAN}{_HANGUL}]")
_SPACED = re.compile(f" ?({BY_LETTER.pattern}) ?")
# How many letters say something on their own. Two for Chinese characters, three for
# katakana, four for scripts with a letter for each sound. Hiragana mostly carries
# grammar, so it counts only in a text that holds nothing else. A Korean word says it at
# its start: "회의는", "회의를" and "회의실에서" all begin with "회의".
_RUNS = [*((re.compile(f"[{letters}]+"), width) for letters, width in
           ((_HAN, 2), (_KATAKANA, 3), (_SOUTHEAST_ASIAN, 4))),
         (re.compile(f"(?<![{_HANGUL}])[{_HANGUL}]{{1,2}}"), 2)]
_HIRAGANA_RUN = re.compile(f"[{_HIRAGANA}]+")
# Where a sentence ends, with the quotation marks and brackets that close there. `.`, `!`
# and `?` also stand inside a word or a number, so a space must follow. The other signs
# end a sentence wherever they stand: Chinese and Japanese put no space after one, and
# neither do Khmer, Burmese and Tibetan always. They are the marks that Unicode calls
# sentence terminals, in the scripts of living languages, and the Tibetan shad.
SENTENCE_END = re.compile(
    r"(?:[.!?…](?=[\"'’”»)\]]*(?:\s|$))"
    "|[。！？｡．।॥؟۔؝؞։።፧፨។៕၊။༎།᠃᠉᱾᱿꓿꘎꘏꛳꛷꯫‼‽⁇⁈⁉])"
    r"[\"'’”»)\]」』）】]*\s*")


def composed(text: str) -> str:
    return unicodedata.normalize("NFC", text)


def spaced(text: str) -> str:
    return BY_LETTER.sub(r" \g<0> ", text)


def unspaced(text: str) -> str:
    """The text that `spaced` was given."""
    return _SPACED.sub(r"\1", text)


def other_words(text: str) -> str:
    """The text without the letters that `pieces` takes."""
    return BY_LETTER.sub(" ", text)


def word_count(text: str) -> int:
    """Words, where two letters of these scripts count as one."""
    return len(other_words(text).split()) + len(BY_LETTER.findall(text)) // 2


def pieces(text: str) -> list[str]:
    """What a question in these scripts asks about: short pieces of its sentences."""
    def cut(run: str, width: int) -> list[str]:
        letters = "".join(ch for ch in run if unicodedata.category(ch)[0] == "L")
        return [letters[i:i + width] for i in range(max(1, len(letters) - width + 1))] if letters else []

    found = [(match.start(), piece) for run, width in _RUNS for match in run.finditer(text)
             for piece in cut(match.group(), width)]
    if not found:
        found = [(match.start(), piece) for match in _HIRAGANA_RUN.finditer(text)
                 for piece in cut(match.group(), 3)]
    return list(dict.fromkeys(piece for _start, piece in sorted(found, key=lambda item: item[0])))
