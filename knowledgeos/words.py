"""Scripts that put no space between words.

The index, and `\\w+`, cut text at spaces and punctuation. Japanese, Chinese, Thai, Lao,
Khmer and Myanmar are written without spaces, so a whole sentence is one word there, and
neither a question nor a copy repeats that word exactly.

`spaced` puts a space around each letter of these scripts. The text index receives every
text in this form, so it holds each letter as a word of its own, and a phrase of letters
finds any part of a sentence. Text in other scripts is not changed.
"""
from __future__ import annotations

import re
import unicodedata

_HAN = "々-〇㐀-䶿一-鿿豈-﫿\U00020000-\U0003ffff"
_KATAKANA = "ァ-ヺー-ヿ"
_HIRAGANA = "ぁ-ゟ"
_SOUTHEAST_ASIAN = "฀-໿က-႟ក-៿"
UNSPACED = re.compile(f"[{_HAN}{_KATAKANA}{_HIRAGANA}{_SOUTHEAST_ASIAN}]")
_SPACED = re.compile(f" ?({UNSPACED.pattern}) ?")
# How many letters say something on their own. Two for Chinese characters, three for
# katakana, four for scripts with a letter for each sound. Hiragana mostly carries
# grammar, so it counts only in a text that holds nothing else.
_RUNS = [(re.compile(f"[{letters}]+"), width) for letters, width in
         ((_HAN, 2), (_KATAKANA, 3), (_SOUTHEAST_ASIAN, 4))]
_HIRAGANA_RUN = re.compile(f"[{_HIRAGANA}]+")


def spaced(text: str) -> str:
    return UNSPACED.sub(r" \g<0> ", text)


def unspaced(text: str) -> str:
    """The text that `spaced` was given."""
    return _SPACED.sub(r"\1", text)


def word_count(text: str) -> int:
    """Words, where two letters of a script without spaces count as one."""
    return len(UNSPACED.sub(" ", text).split()) + len(UNSPACED.findall(text)) // 2


def pieces(text: str) -> list[str]:
    """Short overlapping pieces of the runs in `text` that hold no space between words."""
    def cut(run: str, width: int) -> list[str]:
        letters = "".join(ch for ch in run if unicodedata.category(ch)[0] == "L")
        return [letters[i:i + width] for i in range(max(1, len(letters) - width + 1))] if letters else []

    found = [(match.start(), piece) for run, width in _RUNS for match in run.finditer(text)
             for piece in cut(match.group(), width)]
    if not found:
        found = [(match.start(), piece) for match in _HIRAGANA_RUN.finditer(text)
                 for piece in cut(match.group(), 3)]
    return list(dict.fromkeys(piece for _start, piece in sorted(found, key=lambda item: item[0])))
