"""One pasted log or page must not stop the memory: no pattern and no reader may take
time that grows with the square of a text. A Markdown link without its closing bracket
once froze every search for good."""
from __future__ import annotations

import ast
import importlib
import itertools
import os
import pkgutil
import re
import signal
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

import knowledgeos

SIZE = 40_000  # large enough that the square of it is far over the limit on a fast machine too
GROWN = 4  # times SIZE: here a slow reader shows on a fast machine too, where SIZE alone stays below LIMIT
LIMIT = 0.5  # processor seconds; a pattern that reads the text once needs a few milliseconds
ALWAYS = ["a", "0", " ", "\n", "é"]
BLOCKS = ["<!--", "<div ", "<a\n", "%%", "```\n", "`` ", "[[", "](", "[a](", "[a](b(", "---\n", "a: ", "- a\n",
          "https://", "-----BEGIN ", "password: ", "tags: [", "tags:\n - ", "#a ", "2026-12-28 ", "a.b@", "\\`", "'\"", "|a", "{[", "<b>`", "1. "]


def written_in(path: Path):
    """Each pattern that a call of ``re`` holds as plain text, with its line."""
    for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
        if not (isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) and node.args
                and isinstance(node.func.value, ast.Name) and node.func.value.id == "re"
                and node.func.attr in {"compile", "match", "search", "fullmatch", "sub", "split", "findall", "finditer"}):
            continue
        try:
            pattern = ast.literal_eval(node.args[0])
        except ValueError:
            continue  # built from parts: the module holds it as an object, or it is one name
        flags = [part.attr for part in ast.walk(node)
                 if isinstance(part, ast.Attribute) and isinstance(part.value, ast.Name) and part.value.id == "re"]
        value = 0
        for name in flags:
            flag = getattr(re, name)
            value |= flag if isinstance(flag, re.RegexFlag) else 0
        yield f"{path.name}:{node.lineno}", re.compile(pattern, value), node.func.attr


def patterns():
    """``(where, pattern, only at the start)``. A pattern that is searched for anywhere starts anew
    at every sign, one that is only asked at the start does not."""
    folder = Path(knowledgeos.__file__).parent
    found, at_start = {}, {}
    sources = "\n".join(path.read_text(encoding="utf-8") for path in folder.glob("*.py"))
    for path in sorted(folder.glob("*.py")):
        for where, pattern, call in written_in(path):
            key = (pattern.pattern, pattern.flags)
            found.setdefault(key, where)
            if call != "compile":
                at_start[key] = at_start.get(key, True) and call in {"match", "fullmatch"}
    for info in pkgutil.iter_modules([str(folder)]):
        if info.name in {"__main__", "binary_entry"}:
            continue
        module = importlib.import_module("knowledgeos." + info.name)
        for name, value in vars(module).items():
            for item in value if isinstance(value, (list, tuple)) else [value]:
                for part in item if isinstance(item, tuple) else [item]:
                    if isinstance(part, re.Pattern):
                        key = (part.pattern, part.flags)
                        found[key] = f"{info.name}.{name}"
                        calls = set(re.findall(rf"\b{name}\.(\w+)", sources))
                        at_start[key] = at_start.get(key, True) and bool(calls) and calls <= {"match", "fullmatch"}
    return [(where, re.compile(*key), at_start.get(key, False)) for key, where in found.items()]


def hostile(signs):
    yield from ((sign * SIZE)[:SIZE] for sign in signs)
    yield from ((a + b) * (SIZE // len(a + b)) for a, b in itertools.permutations(signs, 2))


class TooSlow(Exception):
    pass


def stop(*_):
    raise TooSlow


def is_slow(work, text) -> bool:
    """Stopped after ``LIMIT`` where the system can do that, for some texts would take hours."""
    began = time.process_time()
    if not hasattr(signal, "setitimer"):
        work(text)
        return time.process_time() - began > LIMIT
    previous = signal.signal(signal.SIGVTALRM, stop)
    signal.setitimer(signal.ITIMER_VIRTUAL, LIMIT)
    try:
        work(text)
        return False
    except TooSlow:
        return True
    finally:
        signal.setitimer(signal.ITIMER_VIRTUAL, 0)
        signal.signal(signal.SIGVTALRM, previous)


def seconds(work, text) -> float:
    # Processor time, or a busy machine makes a reader look slow. That of Windows goes in steps of 16 ms.
    clock = time.perf_counter if os.name == "nt" else time.process_time
    began = clock()
    work(text)
    return clock() - began


def grows_with_the_square(work, block) -> bool:
    """Whether a text of four times the length takes far more than four times as long.

    The square takes sixteen times, a reader that goes through once takes four. The shortest of
    five runs counts, because another program on the machine only makes a run longer.
    """
    small, large = ((block * size)[:size] for size in (SIZE, GROWN * SIZE))
    if seconds(work, large) < 0.03:
        return False
    return min(seconds(work, large) for _ in range(5)) > 2 * GROWN * min(seconds(work, small) for _ in range(5))


class EveryPattern(unittest.TestCase):
    maxDiff = None

    def test_no_pattern_takes_the_square_of_a_text(self):
        slow = []
        every = patterns()
        self.assertGreater(len(every), 60)
        for where, pattern, at_start in every:
            work = pattern.match if at_start else lambda value: sum(1 for _ in pattern.finditer(value))
            source = pattern.pattern
            as_text = source if isinstance(source, str) else source.decode("latin-1")
            signs = list(dict.fromkeys(ALWAYS + [ch for ch in as_text if ch in "[(<`*-#!%:={|_./'\">)]~&;,"]))[:14]
            for text in itertools.chain(hostile(signs), ((block * SIZE)[:SIZE] for block in BLOCKS)):
                if isinstance(source, bytes):
                    text = text.encode("utf-8")
                if is_slow(work, text):
                    slow.append((where, text[:8], as_text[:80]))
                    break
        self.assertEqual(slow, [])


class EveryReader(unittest.TestCase):
    """The functions that read a text of a note or of a draft, whole."""

    def test_no_reader_takes_the_square_of_a_text(self):
        from knowledgeos import answers, gate, importer, links, memory, parser, remembering, words

        with tempfile.TemporaryDirectory() as folder, mock.patch.dict(
                os.environ, {"KNOWLEDGEOS_STATE_DIR": folder + "/state"}):
            vault = Path(folder).resolve() / "vault"
            vault.mkdir()
            policy = remembering.RememberingPolicy(vault)
            matcher = memory._FtsMatcher("a b password", context=True)
            self.addCleanup(matcher.close)
            readers = {
                "extract_raw_links": links.extract_raw_links,
                "split_frontmatter": parser.split_frontmatter,
                "metadata_reason": remembering.metadata_reason,
                "holds_marked_block": remembering.holds_marked_block,
                "holds_marked_block of blocks": lambda text: remembering.holds_marked_block("---\nwords\n\n".join(text[:len(text) // 4].split("\n"))),
                "holds_marked_block of words": lambda text: remembering.holds_marked_block("---\nwords\n" * (len(text) // 10)),
                "holds_marked_block of rules and long lines": lambda text: remembering.holds_marked_block(
                    "---\n" * int(len(text) ** 0.5) + text.replace("\n", " ") + "\n---\n" + "\n" * (len(text) // 60)),
                "content_reason": policy.content_reason,
                "release": policy.release,
                "excerpt": lambda text: matcher.excerpt(text, 180),
                "validate_patch": gate.validate_patch,
                "append_unique": lambda text: gate.append_unique("- a rule\n", text),
                "append_unique to itself": lambda text: gate.append_unique(text, text),
                "split_items": importer.split_items,
                "pieces": words.pieces,
                "said": answers.said,
                "metadata_reason of a list": lambda text: remembering.metadata_reason(f"---\ntags: [{text}]\n---\n"),
                "outside_code_spans": gate._outside_code_spans,
                "rendered_text": gate.rendered_text,
                "document_shape": gate.document_shape,
                "fingerprints": remembering._fingerprints,
                "fingerprints of metadata": lambda text: remembering._fingerprints(f"---\nsummary: {text}\n---\n"),
                "below an empty block": lambda text: remembering.metadata_reason(f"---\n---\n\n{{x\n{text}\n---\n"),
            }
            slow = []
            texts = [(block * SIZE)[:SIZE] for block in BLOCKS + ALWAYS]
            texts += [(a + b) * (SIZE // len(a + b)) for a, b in itertools.permutations(BLOCKS, 2)]
            for name, reader in readers.items():
                for text in texts:
                    if is_slow(reader, text):
                        slow.append((name, text[:16]))
                        break
                else:
                    slow += [(name, block, "grows") for block in BLOCKS + ALWAYS if grows_with_the_square(reader, block)]
        self.assertEqual(slow, [])


if __name__ == "__main__":
    unittest.main()
