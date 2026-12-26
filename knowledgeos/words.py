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
# Where a sentence ends. `.`, `!` and `?` also stand inside a word, a number or a path, so a
# space or a letter of the scripts above must follow, with nothing but signs between. Any sign
# can stand there: a quotation mark of any language, a bracket, the `**` of Markdown. A list
# of them missed 8,000. The other marks end a sentence wherever they stand, since many
# scripts put no space after one: the Unicode property Sentence_Terminal (16.0) and the
# Tibetan shad.
_TERMINALS = (
    "\u0589\u061d-\u061f\u06d4\u0700-\u0702\u07f9\u0837\u0839\u083d\u083e\u0964\u0965\u0f0d\u0f0e\u104a\u104b"
    "\u1362\u1367\u1368\u166e\u1735\u1736\u17d4\u17d5\u1803\u1809\u1944\u1945\u1aa8-\u1aab\u1b4e\u1b4f"
    "\u1b5a\u1b5b\u1b5e\u1b5f\u1b7d-\u1b7f\u1c3b\u1c3c\u1c7e\u1c7f\u203c\u203d\u2047-\u2049\u2cf9-\u2cfb"
    "\u2e2e\u2e3c\u2e53\u2e54\u3002\ua4ff\ua60e\ua60f\ua6f3\ua6f7\ua876\ua877\ua8ce\ua8cf\ua92f\ua9c8\ua9c9"
    "\uaa5d-\uaa5f\uaaf0\uaaf1\uabeb\ufe12\ufe15\ufe16\ufe52\ufe56\ufe57\uff01\uff0e\uff1f\uff61"
    "\U00010a56\U00010a57\U00010f55-\U00010f59\U00010f86-\U00010f89\U00011047\U00011048\U000110be-\U000110c1"
    "\U00011141-\U00011143\U000111c5\U000111c6\U000111cd\U000111de\U000111df\U00011238\U00011239"
    "\U0001123b\U0001123c\U000112a9\U000113d4\U000113d5\U0001144b\U0001144c\U000115c2\U000115c3"
    "\U000115c9-\U000115d7\U00011641\U00011642\U0001173c-\U0001173e\U00011944\U00011946\U00011a42\U00011a43"
    "\U00011a9b\U00011a9c\U00011c41\U00011c42\U00011ef7\U00011ef8\U00011f43\U00011f44\U00016a6e\U00016a6f"
    "\U00016af5\U00016b37\U00016b38\U00016b44\U00016d6e\U00016d6f\U00016e98\U0001bc9f\U0001da88"
)
_SIGNS = r"(?:[^\w\s]|_){0,16}"
SENTENCE_END = re.compile(
    rf"(?:[.!?\u2026](?={_SIGNS}(?:\s|$|{BY_LETTER.pattern}))|[{_TERMINALS}])"
    # The signs that close go with the sentence, and those that open with the next one.
    r"(?:[^\w\s(\[{<\u00a1\u00bf\u3008\u300a\u300c\u300e\u3010\u3014\uff08]|_)*\s*")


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
    """Words between spaces, or more where two letters of these scripts count as one."""
    return max(len(text.split()), len(other_words(text).split()) + len(BY_LETTER.findall(text)) // 2)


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
