"""Put each repaired fault of December 2026 back, and see that a check finds it.

    python tests/seeded_faults.py                 every fault, judged by the checks of the suite
    python tests/seeded_faults.py link year       only the faults whose name holds one of these words
    python tests/seeded_faults.py --life          judged by random lives (`tests/life/`), about 10 minutes

`tests/mutation_check.py` does the same for the claims of the scorecard. The faults here were
found by use, so they are judged in the two ways that use finds them again. Without
`--life`, the named test modules must fail. With it, the simulator lives the named steps on
the broken copy and must report a broken promise. On the repaired code it reports none, so
each report is caused by the fault that was put back.

Nothing is written to the working copy.
"""
from __future__ import annotations

import argparse
import concurrent.futures as futures
import json
import os
import re
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import NamedTuple

from mutation_check import ROOT, make_copy

K = "knowledgeos/"
RELEASE_WHOLE = (K + "remembering.py", '''        refused whole, with `require`.
        """
''', '''        refused whole, with `require`.
        """
        if self.scrub(value) != value:
            raise PolicyError(EXCLUDED)
''')
WORD_RULE = (K + "remembering.py", '''        return "credential_pattern" if holds_credential(str(text or "")) else None
''', '''        text = str(text or "")
        if (re.search(r"(?i)\\b(?:client|patient|customer|colleague|friend|mother|father|child|he|she|they|their)s?\\b", text)
                and re.search(r"(?i)\\b(?:test results?|salary|debt|bank account|diabetes|insulin|home address|medical \\w+)\\b", text)):
            return "third_party_pattern"
        return "credential_pattern" if holds_credential(text) else None
''')


class Fault(NamedTuple):
    name: str
    """What a person met."""
    checks: str
    """The test modules that must fail."""
    steps: str
    """The steps of a life that lead to it, or `-` and why no life does."""
    edits: tuple[tuple[str, str, str], ...]
    """`(file, text of the repaired code, text that brings the fault back)`"""


FAULTS = [
    # ---------------------------------------------------------------- memory stops
    Fault("a long row of signs takes the square of its length", "test_patterns_are_fast", "- a matter of time alone", (
        (K + "remembering.py", "        words = words[first:]\n", "        for _ in range(first):\n            del words[0]\n"),)),
    Fault("a line of list signs takes the square of its length", "test_patterns_are_fast", "- a matter of time alone", (
        (K + "gate.py", "        at = stripped.end()\n", "        line, at = line[stripped.end():], 0\n"),)),
    Fault("a note of a Windows editor costs more words than another", "test_todays_value", "- the simulator does not count signs", (
        (K + "answers.py", '.replace("\\r\\n", "\\n").strip() if whole', ".strip() if whole"),)),
    Fault("a link that is not closed stops memory for good", "test_patterns_are_fast", "save_a_piece_of_a_page save_long_dull_text", (
        (K + "links.py", r'''r"\[[^\[\]]+\]\(((?:[^()\n]|\([^()\n]*\))+)\)"''', r'''r"\[[^\]]+\]\(((?:[^()]+|\([^()]*\))+)\)"'''),)),
    Fault("one note that cannot be read stops all others", "test_left_out", "drop_an_ugly_file save", (
        (K + "indexer.py", "            sources.left_out[path.relative_to(vault).as_posix()] = observed.reason\n",
         "            raise OSError(f'Source could not be read: {path}')\n"),)),
    Fault("a stopped save leaves a lock file that blocks every later save", "test_lock_repairs", "be_stopped", (
        (K + "locking.py", '''            if _plain(path):
                path.unlink()
            yield
        finally:
            held.discard(key)
''', '''            if _plain(path):
                raise TimeoutError(message)
            path.touch()
            yield
            path.unlink()
        finally:
            held.discard(key)
'''),)),
    Fault("a vault put back from an older copy refuses all memory", "test_left_out", "save forget make_a_backup restore_the_backup", (
        (K + "remembering.py", "        if self.trouble and not (own or copy or unverified):\n",
         "        if own and copy and own != copy or self.trouble and not (own or copy or unverified):\n"),)),
    Fault("one long log makes each search slow", "test_left_out", "keep_a_long_log", (
        (K + "memory.py", "            parts = dict(_parts(body))\n", "            parts = {0: body}\n"),)),
    Fault("one assistant that forgets takes the answer of another one", "test_left_out", "two_at_a_time", (
        RELEASE_WHOLE, (K + "data_ops.py", "info.st_nlink > 1", "info.st_nlink != 1"))),
    # ---------------------------------------------------------------- memory is hidden or refused
    Fault("forgetting one imported fact hides the whole import", "test_left_out", "- since 0.6.2 only a note of an older version holds the line about the source", (
        (K + "remembering.py", '''    own = [_OWN_LINE, _ORIGIN] if "imported" in str(frontmatter.get("tags")) else [_OWN_LINE]''', "    own = [_OWN_LINE]"),)),
    Fault("words such as client and salary switch memory off", "test_privacy_sensitive_relations", "save save_a_piece_of_a_page save_with_title", (WORD_RULE,)),
    Fault("two harmless rules hide the whole profile", "test_left_out", "learn_rules_about_people learn_a_rule", (WORD_RULE, RELEASE_WHOLE)),
    Fault("one excerpt refuses a whole search", "test_left_out", "write_a_list_of_things save forget", (WORD_RULE, RELEASE_WHOLE)),
    Fault("a placeholder counts as a key, and nobody is told", "test_credentials", "save_what_looks_like_a_secret", (
        (K + "credentials.py", '''    if _RATE.fullmatch(value) or value[0] in "@#" or _is_a_placeholder(written) or not re''', '''    if value[0] in "@#" or not re'''),
        (K + "credentials.py", '''    if any(not _is_a_placeholder(found[0]) for found in _ISSUED.finditer(text)):''', '''    if any(_ISSUED.finditer(text)):'''),
        (K + "credentials.py", '''any(not _is_a_placeholder(found[1]) and any(c.isdigit() for c in found[1])
''', '''any(True
'''))),
    Fault("a new vault at the place of a deleted one keeps the old list", "test_left_out", "save forget begin_again_in_the_same_place", (
        (K + "gate.py", '''    if resolved in _read_bindings():
        _remember_binding(resolved''', '''    if False:
        _remember_binding(resolved'''),)),
    Fault("a forgotten fact is refused without the reason", "test_forgetting", "save forget say_a_forgotten_thing_again", (
        (K + "remembering.py", """raise PolicyError(WHY_REFUSED["forgotten"] + which)""", "raise PolicyError(EXCLUDED)"),)),
    # ---------------------------------------------------------------- the profile
    Fault("a profile edited as a file counts as approved", "test_profile_changes", "learn_a_rule assistant_edits_the_profile decide_about_an_edited_profile", (
        (K + "approved_profile.py", "    approved = approved_text(vault, current)\n    if approved is not None and _lines",
         "    approved = current\n    if approved is not None and _lines"),)),
    Fault("the import takes signs out of a rule", "test_import_memory", "import_own_words", (
        (K + "importer.py", '    rule = "\\n".join(lines)\n', '    rule = re.sub(r"[<>#|\\[\\]{}`]", "", "\\n".join(lines))\n'),)),
    Fault("approving one draft closes the other additions", "test_profile_changes", "learn_two_rules_at_once", (
        (K + "gate.py", '''                    and str(other.get("mode") or "replace") == "replace"\n''', ""),)),
    Fault("an approval damages signs that are no UTF-8", "test_profile_changes", "keep_old_signs_in_the_profile learn_a_rule", (
        (K + "textio.py", '''decode("utf-8", errors="surrogateescape")
    return text.replace''', '''decode("utf-8", errors="replace")
    return text.replace'''),)),
    Fault("an approval drops a line that stands elsewhere too", "test_profile_changes", "learn_grouped_rules learn_a_rule_in_markdown", (
        (K + "gate.py", '''    said = [line for line in old_body.splitlines() if line.strip()]
''', '''    said = [line for line in old_body.splitlines() if line.strip()]
    if not (len(said) == 1 and said[0].startswith(UNSET_SECTION)):
        fresh = [line for line in dict.fromkeys(new_body.splitlines()) if line.strip() and line not in said]
        return "\\n".join([*said, *fresh]) + "\\n", bool(fresh)
'''),)),
    Fault("invisible signs are approved", "test_profile_changes", "draft_with_a_hidden_text", (
        (K + "gate.py", '''unicodedata.category(ch) == "Cf" or _IGNORABLE_RE.match(ch))''', '''unicodedata.category(ch) == "Cf")'''),)),
    Fault("Claude Code gets a rule cut in the middle", "test_profile_changes", "learn_many_rules", (
        (K + "claude_hook.py", '''    given: dict[str, str] = {}
''', '''    if room:
        return [f"[{_SECTION_NAMES.get(key, key)}]\\n{body[:700]}" for key, body in sections.items()]
    given: dict[str, str] = {}
'''),)),
    Fault("a stopped approval records a yes that the profile never gets", "test_profile_changes", "be_stopped", (
        (K + "gate.py", '''                if not stands:
                    write_profile(self_path, new_text)
                _write_ledger(vault, rows)
''', '''                _write_ledger(vault, rows)
                if not stands:
                    write_profile(self_path, new_text)
'''),)),
    Fault("the approval screen hides a removed line that starts with dashes", "test_profile_changes", "write_a_section_again", (
        (K + "__main__.py", '''    diff = list(difflib.unified_diff(
        before_rendered.splitlines(), after_rendered.splitlines(), lineterm="", n=2
    ))[2:]
''', '''    diff = [line for line in difflib.unified_diff(
        before_rendered.splitlines(), after_rendered.splitlines(), lineterm="", n=2
    ) if not line.startswith(("---", "+++"))]
'''),)),
    # ---------------------------------------------------------------- privacy
    Fault("usual privacy marks are not known", "test_privacy_marks", "write_a_private_note", (
        (K + "marks.py", '''    name = plain(key)
    odd =''', '''    name = plain(key)
    if name not in {"privacy", "memory_privacy", "sensitivity", "do_not_remember", "third_party_sensitive"}:
        return False
    odd ='''),)),
    Fault("usual passwords and keys are saved", "test_credentials", "save_a_secret", (
        (K + "credentials.py", '''    if any(not _is_a_placeholder(found[0]) for found in _ISSUED.finditer(text)):''',
         '''    if any(found[0].startswith("sk-") for found in _ISSUED.finditer(text)):'''),
        (K + "credentials.py", "    if _PIN_WORD.search(small) and any(beside for _start, _end, beside in _pins(text)) or _NUMBERS.search(text) and _cards(text):\n", "    if False:\n"))),
    Fault("the name of a note that just became private is given once", "test_left_out", "- the start of a chat gives an assistant no such reason any more", (
        (K + "indexer.py", "            return True, reason\n", "            return True, f'{reason}:{sorted(paths)[0]}'\n"),)),
    Fault("a private block behind two rule lines is given", "test_privacy_metadata_comments", "hide_a_note_in_an_odd_block", (
        (K + "remembering.py", '''    if plain and all(map(_no_content, lines)) and not _ODD''', '''    if plain and not any(line.strip() for line in lines):
        return None
    if plain and all(map(_no_content, lines)) and not _ODD'''),)),
    Fault("nobody hears that another note says the title of the forgotten one", "test_left_out", "forget_a_title_and_its_copies", (
        (K + "remembering.py", "            heads.update(_sentence_prints(words))\n", "            pass\n"),)),
    Fault("validate names a private note", "test_left_out", "check_and_give_ids", (
        (K + "validator.py", '''        return rel if look(rel) else "[Excluded source]"''', "        return rel"),)),
    # ---------------------------------------------------------------- setup, import, arguments
    Fault("the import cuts a long item", "test_import_memory", "import_own_words", (
        (K + "importer.py", "            items.append(Item(body, heading, source, excluded))\n", "            items.append(Item(body[:2000], heading, source, excluded))\n"),)),
    Fault("setup on a later day writes copies of its own files", "test_setup_again", "set_up_again a_day_passes", (
        (K + "init_vault.py", "            if starter and self.keep_starters or same(path.read_bytes()):\n", "            if path.read_bytes() == payload:\n"),)),
    Fault("no vault on a USB stick", "test_setup_again", "- a life has no disk without links and stable file numbers", (
        (K + "textio.py", '''            # with its first bytes.
            info = os.fstat(handle.fileno())
''', '''            # with its first bytes.
'''),)),
    Fault("a list of tags in one text becomes letters", "test_odd_arguments", "save_with_wrong_arguments", (
        (K + "arguments.py", 'else value.split(",")', "else list(value)"),)),
    Fault("the word false allows a draft to delete rules", "test_odd_arguments", "wipe_with_a_word_for_no", (
        (K + "arguments.py", "        return word in _YES\n", "        return bool(value)\n"),)),
    Fault("the report leaves out folders with other letters", "test_everyday_faults", "keep_the_folder_in_git", (
        (K + "memory.py", '''                    "-z",  # names as they are; without it git writes "B\\\\303\\\\274ro" for "Büro"
''', ""),)),
    Fault("programs that start together sign with two keys", "test_setup_again", "- a life starts one program at a time for the first key", (
        (K + "gate.py", '''            atomic_create_bytes(path, payload, mode=0o600)
        except FileExistsError:''', '''            atomic_write_bytes(path, payload)
        except FileExistsError:'''),)),
    # ---------------------------------------------------------------- found by the simulator itself
    Fault("a new vault that moves takes the list of a deleted one", "test_setup_again", "save forget begin_again_in_the_same_place", (
        (K + "gate.py", "        if replace:\n", "        if False:\n"),)),
    Fault("a planted list of forgotten notes is signed", "test_left_out", "plant_a_list_of_forgotten_notes save", (
        (K + "remembering.py", "        self._sign({**self.signed, part: {**self.signed[part], path: record}})\n",
         "        self._sign({**self.state, part: {**self.state[part], path: record}})\n"),)),
    Fault("the words of the toolkit before a title hide other notes", "test_privacy_policy", "forget end_the_chat save_with_title", (
        (K + "remembering.py", r'''r"\A(?:(?:Inbox capture — )?(?:Session \d{4}-\d\d-\d\d\Z)?|(?:Note proposal — |Proposed update for ).*)"''', r'''r"\A\Z"'''),)),
    Fault("forgetting a list of links hides the linked notes", "test_left_out", "forget_a_list_of_links save", (
        (K + "remembering.py", '''        if names and not re.search(r"\\w", _LINK.sub("", line)):
            continue''', '''        if False:
            continue'''),
        (K + "remembering.py", "set(_sentence_prints(words)) - named", "set(_sentence_prints(words))"))),
    Fault("one unreadable note ends validate with a Python error", "test_left_out", "drop_an_ugly_file check_and_give_ids set_up_again", (
        (K + "validator.py", '''        except OSError:
            errors.append({"path": rel, "issue": "unreadable"})
            continue
''', '''        except ZeroDivisionError:
            continue
'''),)),
    Fault("the title of a forgotten note can never be used again", "test_left_out", "forget save_with_title", (
        (K + "memory.py", "        while not request_id and (path.exists() or self._rel(path) in taken):\n",
         '''        if self._rel(path) in taken:
            raise PolicyError(EXCLUDED)
        while not request_id and path.exists():
'''),)),
    Fault("a line that leads to a new block is dropped", "test_profile_changes", "learn_a_rule_in_markdown learn_grouped_rules", (
        (K + "gate.py", "        if stands_there(block) and not leads:\n", "        if stands_there(block):\n"),)),
    Fault("an approval that is given again leaves another text on record", "test_profile_changes", "be_stopped decide_about_an_edited_profile", (
        (K + "gate.py", "        if not changed:\n            return text, True\n", ""),)),
    Fault("words between two rule lines are dropped by the import", "test_import_memory", "import_what_looks_like_metadata import_an_export", (
        (K + "remembering.py", '''    content = [line.strip(" \\t") for line in lines if not _no_content(line)]
    if not content:
        return False
''', '''    content = [line.strip(" \\t") for line in lines if not _no_content(line)]
    if content or not content:
        return False
'''),)),
    Fault("a title is read back as another one", "test_everyday_faults", "give_an_odd_title", (
        (K + "parser.py", '''    if quoted is not None:
        return quoted
''', '''    if quoted is not None:
        val = quoted
'''),)),
    Fault("a table gets the head of the drift log", "test_profile_changes", "learn_a_rule_in_markdown", (
        (K + "gate.py", '''    elif not _is_headed(table) and section_key == "drift_log":''', '''    elif True:'''),)),
    Fault("a heading of bold words over a line is approved", "test_profile_changes", "draft_with_a_heading", (
        (K + "gate.py", '''            previous = _strip_container_prefix(lines[index - 1]).strip()
            if previous:
                return (''', '''            previous = _strip_container_prefix(lines[index - 1]).strip()
            if previous and previous[0].isalnum():
                return ('''),
        (K + "gate.py", '''            if previous:
                headings.append''', '''            if previous and previous[0].isalnum():
                headings.append'''))),
    Fault("a read-only vault answers with nothing", "test_everyday_faults", "save read_without_a_right_to_write", (
        (K + "database.py", "    if not there or os.access(path, os.W_OK)", "    if True or os.access(path, os.W_OK)"),
        (K + "database.py", "            if is_busy(error):\n", "            if True:\n"),
        (K + "indexer.py", """            _build_in_memory(vault, sources)
""", """            pass
"""))),
    Fault("forgetting the newer note takes the older one away", "test_left_out", "correct_and_forget_the_new_one", (
        (K + "remembering.py", '''            replaced = {} if self.read(self.vault / record["replacement"]) is None else {''', '''            replaced = {} if False else {'''),)),
    Fault("doctor passes a vault in which nothing can be saved", "test_everyday_faults", "break_the_folder", (
        (K + "doctor.py", '''    fine = True
    for name in ("Inbox"''', '''    return True
    for name in ("Inbox"'''),)),
    Fault("a limit of minus one hides the last note", "test_odd_arguments", "save ask_with_an_odd_count", (
        (K + "arguments.py", "not math.isfinite(number) or number < 1:", "not math.isfinite(number):"),)),
    Fault("a chat starts without memory when the notes are long", "test_everyday_faults", "start_among_long_notes", (
        (K + "memory.py", "while len(ranked) > 1 and _context_bytes", "while False and _context_bytes"),
        (K + "memory.py", "        while ranked and _context_bytes(ctx) > max_bytes:", "        while False:"))),
    Fault("the report of the week takes the room of the memory", "test_everyday_faults", "- since the notes are cut to the room that is left, it costs notes and breaks no promise", (
        (K + "autopilot.py", 'if k not in {"result", "activity"}}', 'if k != "result"}'),)),
    # ---------------------------------------------------------------- found by the review of 0.5.2
    Fault("a Turkish letter in the text hides a password", "test_credentials", "save_a_secret", (
        (K + "credentials.py", '''    small = text.replace("İ", "i").lower()''', '''    small = text.lower()
    text = text if len(small) == len(text) else small'''),)),
    Fault("the name of a number is taken for a password", "test_credentials", "save_what_looks_like_a_secret", (
        (K + "credentials.py", "    if last in _ABOUT:", "    if False:"),)),
    Fault("words below the links of a forgotten note come back", "test_privacy_policy", "forget_a_note_with_words_in_every_corner", (
        (K + "remembering.py", '''    lines = _COMMENT.sub("", body).splitlines()''', '''    lines = _COMMENT.sub("", body.split("\\n## Links", 1)[0]).splitlines()'''),)),
    Fault("a chat in a read-only vault starts without memory", "test_everyday_faults", "save read_without_a_right_to_write", (
        (K + "autopilot.py", '''    except TimeoutError:
        raise
    except OSError as error:''', '''    except OSError as error:
        raise'''),)),
    Fault("the profile is given by its name without a word about the planted line", "test_profile_changes", "learn_a_rule assistant_edits_the_profile", (
        (K + "memory.py", "**(self._told_change(text) if self._is_profile(path) else {}),", ""),)),
    Fault("a chat starts without memory when each sign has four bytes", "test_everyday_faults", "start_among_long_notes", (
        (K + "memory.py", "        while ranked and _context_bytes(ctx) > max_bytes:", "        while False:"),
        (K + "approved_profile.py", '''    return line.encode("utf-8", "replace")[:NAMED_BYTES].decode("utf-8", "ignore")''', "    return line[:NAMED_BYTES]"))),
    Fault("on a USB stick the files of macOS are told as notes", "test_everyday_faults", "carry_it_on_a_stick", (
        (K + "data_ops.py", '    if not path.name.startswith("._"):', "    if True:"),)),
    # ---------------------------------------------------------------- found by its second round
    Fault("no line of a template can be saved after a note with it was forgotten", "test_privacy_policy", "- a life saves no line of a template", (
        (K + "remembering.py", "    found = heads - common | (telling - common or short - common)", "    found = heads | (telling or short)"),)),
    Fault("a short sentence of the metadata or of a comment comes back", "test_privacy_policy", "forget_a_note_with_words_in_every_corner", (
        (K + "remembering.py", "fewest = 5 if _plain_words(words) == title else 3", "fewest = 5"),
        (K + "remembering.py", "yield from ((said, 3) for said in (sentence,", "yield from ((said, 5) for said in (sentence,"))),
    Fault("words in a metadata text of several lines come back", "test_privacy_policy", "forget_a_note_with_words_in_every_corner", (
        (K + "remembering.py", "        if line.strip() and not line[0].isspace() and not _DASH.match(line):", """        if line[:1].isspace():
            continue
        if line.strip() and not _DASH.match(line):"""),)),
    Fault("a mark below an empty block counts only in a form that is read", "test_privacy_marks", "write_a_private_note", (
        (K + "remembering.py", """    return "marked" if _says_private(inside) else None""", "    return None"),)),
    Fault("an ordinary text below a title between two rule lines is withheld", "test_privacy_marks", "write_below_a_framed_title", (
        (K + "remembering.py", "together and (opened or whole):", "together:"),)),
    Fault("a secret under a name in the plural is saved", "test_credentials", "save_a_secret", (
        (K + "credentials.py", "    return _is_secret(value, sure=True) and (last in", '    return _is_secret(value, sure=last != "s") and (last in'),)),
    Fault("a password with a stroke is taken for a rate", "test_credentials", "save_a_secret", (
        (K + "credentials.py", "|key|seat|person)", "|key|seat|person|[a-z]{1,10})"),)),
    Fault("the name of a header or of a model is taken for a password", "test_credentials", "save_what_looks_like_a_secret", (
        (K + "credentials.py", "last.isdigit() or not _is_a_name(value))", "last.isdigit() or True)"),)),
    Fault("a chat in a read-only vault without the hidden folder starts without memory", "test_everyday_faults", "save read_without_a_right_to_write", (
        (K + "autopilot.py", "    state_dir(vault, create=False)  #", "    state_dir(vault)  #"),)),
    Fault("the profile by another path is told without the planted line", "test_profile_changes", "- the simulator asks for the summary by its usual path", (
        (K + "__main__.py", 'path.samefile(vault / "People/Self.md")', 'path == vault / "People/Self.md"'),)),
    Fault("no settings file is made on a disk without links", "test_claude_hook", "- a life changes no settings of a host", (
        (K + "host_setup.py", "            textio._create_from(staged, path)", "            os.link(staged, path)"),)),
    Fault("a short sentence behind a date, a name or a tick box comes back", "test_privacy_policy", "forget_a_note_with_words_in_every_corner", (
        (K + "remembering.py", "for words in (sentence, *_parts(sentence)))", "for words in (sentence,))"),)),
    Fault("a name that Windows refuses is claimed in another way", "test_atomic_create", "- a life has no such disk", (
        (K + "textio.py", "in {5, 32, 33}:", "in ():"),)),
    # ---------------------------------------------------------------- found by an update from 0.5.2
    Fault("an update puts a file named corrupt into the vault", "test_index_update", "- a life lives one version", (
        (K + "indexer.py", """        if state == "corrupt" and is_of_an_older_version(db_path):""", "        if False:"),)),
    Fault("an import reads the whole vault again for each fact", "test_import_memory", "- it is slow, and says nothing wrong", (
        (K + "memory.py", "        if self._waiting is not None:", "        if False:"),)),
    # ---------------------------------------------------------------- the value of today (0.6.0)
    Fault("a value that was replaced is given as true", "test_todays_value", "correct change_a_value_three_times", (
        (K + "memory.py", "                    current = answers.current_of(policy.superseded, relative) if needle else relative\n",
         "                    current = relative\n"),
        (K + "memory.py", "text = policy.read(path, historical=current != relative)", "text = policy.read(path)"))),
    Fault("a question in the words of an old value finds nothing", "test_todays_value", "correct change_a_value_three_times", (
        (K + "memory.py", "text = policy.read(path, historical=current != relative)", "text = policy.read(path, historical=False)"),)),
    Fault("of many old values another one is told than the one that was asked for", "test_todays_value", "change_a_value_three_times", (
        (K + "answers.py", "sorted(order, key=lambda old: old != met)", "order[:1]"),)),
    Fault("a note stands twice in one answer", "test_todays_value", "- an answer with one note twice costs words and breaks no promise", (
        (K + "search.py", "[row for row in by_words if row[\"path\"] not in first]", "by_words"),)),
    Fault("saving a third value does not name the present one", "test_todays_value", "change_a_value_three_times", (
        (K + "memory.py", "            others = same_topic(self, saved, f\"{title}\\n{content}\", questions)\n",
         """            others = [row for row in same_topic(self, saved, f"{title}\\n{content}", questions)
                      if row["path"] not in {old["replacement"] for old in RememberingPolicy(self.vault).state["superseded"].values()}]
"""),)),
    Fault("the words of somebody else are given as the person's", "test_todays_value", "save_words_of_somebody_else", (
        (K + "answers.py", "    if source:\n", "    if False:\n"),)),
    Fault("a question that an assistant wrote is shown as part of a note", "test_todays_value", "save_with_questions", (
        (K + "memory.py", """{key: value for key, value in fm.items() if key != "questions"}""", "fm"),)),
    Fault("a note is not found by a question that it answers", "test_todays_value", "save_with_questions", (
        (K + "indexer.py", """            "\\n".join(questions_of(fm)))""", """            "")"""),)),
    Fault("the words behind the comma of a forgotten sentence can never be saved again", "test_privacy_policy", "share_a_clause_with_a_forgotten_text", (
        (K + "remembering.py", "for part in {words, *_COMMENT_SIGN.split(words)}:", "for part in {words, *_COMMENT_SIGN.split(words), *words.split(',')}:"),)),
    Fault("a forgotten thing in a list under a key such as app.items can be said again", "test_privacy_policy", "- a life writes no such key", (
        (K + "remembering.py", "        values = [_ANY_KEY.sub(", "        values = [_KEY_BEFORE.sub("),)),
    Fault("the end of a wrapped line is taken from every other note", "test_privacy_policy", "- a life breaks no line", (
        (K + "remembering.py", "    return (len(before.strip()) >= 40 and", "    return (False and"),)),
    Fault("a profile draft is given as what replaced a note", "test_draft_is_not_memory", "- a life corrects no note with a draft", (
        (K + "remembering.py", " or _no_note(relative) or _no_note(current)\n", "\n"),
        (K + "remembering.py", "        if _no_note(path) or _no_note(record[\"replacement\"]):\n", "        if False:\n"),
        (K + "memory.py", " or new_text is None or is_undecided_draft(current):", " or new_text is None:"))),
    Fault("a list in the vault takes the profile away", "test_draft_is_not_memory", "- a life has no program that writes such a list", (
        (K + "remembering.py", "        if path.casefold() == _PROFILE:\n            continue\n", ""),)),
    Fault("a newer note that became a link stops every search", "test_todays_value", "- a life makes no link out of a replaced note", (
        (K + "memory.py", "today = path if current == relative else self._resolve(current)\n", "today = path\n"),
        (K + "memory.py", "                        path, text = today, composed(new_text)\n", "                        path, text = self._resolve(current), composed(new_text)\n"),
        (K + "memory.py", "new_text = text if current == relative else policy.read(today, historical=False)", "new_text = text"))),
    Fault("a new note passes for the one that replaced another", "test_todays_value", "- a life deletes the older note only", (
        (K + "remembering.py", ", *(record[\"replacement\"] for record in listed.values())}", "}"),)),
    Fault("doctor passes a broken index as one of an older version", "test_index_update", "- a life breaks the file, not its columns", (
        (K + "indexer.py", " and _missing_columns(conn, _ADDED_LATER) is None\n", "\n"),)),
    Fault("a list of notes does not say which words are somebody else's", "test_todays_value", "save_words_of_somebody_else ask_with_an_odd_count", (
        (K + "memory.py", "                answers.mark(updated, frontmatter)\n", "                if needle:\n                    answers.mark(updated, frontmatter)\n"),)),
    Fault("an old value that somebody else wrote is given as the person's", "test_todays_value", "save_words_of_somebody_else", (
        (K + "answers.py", """"text": quote(said(body), EARLIER_CHARS)}, frontmatter)""", """"text": quote(said(body), EARLIER_CHARS)}, {})"""),)),
    Fault("an old value names the newer note that is private", "test_todays_value", "correct_and_hide_the_new_one", (
        (K + "remembering.py", """{} if self.read(self.vault / record["replacement"]) is None else {""",
         """{} if record["replacement"] in self.state["forgotten"] else {"""),)),
    Fault("on another computer the older values of a chain are true again", "test_todays_value", "change_a_value_three_times", (
        (K + "remembering.py", """        if current_of(both["superseded"], record["replacement"]) != path:""",
         """        if record["replacement"] not in both["superseded"]:"""),)),
    Fault("a list in the vault can turn a correction around", "test_todays_value", "- a life has no program that writes such a list", (
        (K + "remembering.py", """        if current_of(both["superseded"], record["replacement"]) != path:""", "        if True:"),)),
    Fault("a note under the name of a replaced one is hidden from its first minute", "test_todays_value", "save_again_where_a_replaced_note_was", (
        (K + "remembering.py", "return {*self.state[\"forgotten\"], *listed, ", "return {*self.state[\"forgotten\"], "),)),
    Fault("doctor calls the index broken after an update", "test_index_update", "save use_the_index_of_an_older_version", (
        (K + "doctor.py", "    elif db.exists() and is_of_an_older_version(db):", "    elif False:"),)),
    Fault("many old values take the places of other notes", "test_todays_value", "- it needs more old values than a life has", (
        (K + "search.py", "        if note not in ways and len(ways) == limit:", "        if len(kept) == limit:"),
        (K + "search.py", """        if (note == row["path"]) not in ways.setdefault(note, set()):""", "        if ways.setdefault(note, set()) is not None:"))),
    Fault("the old value that was asked for is lost beside the new one", "test_todays_value", "- the answer is true and says less", (
        (K + "memory.py", """                            answered[current].setdefault("met", relative)""", "                            pass"),
        (K + "search.py", """                kept["met"] = row["met"]""", "                pass"))),
    Fault("a note stands on its own topic when it is saved twice", "test_todays_value", "- a life saves with no request id", (
        (K + "search.py", """context=True) if row["path"] != saved]""", """context=True)]"""),)),
    Fault("questions that are not kept still name a neighbour", "test_todays_value", "- a wrong neighbour breaks no promise", (
        (K + "search.py", "if question.strip()][:MOST_QUESTIONS]", "if question.strip()]"),)),
    Fault("the links that a person wrote are left out of an answer", "test_todays_value", "- a life looks for words of the text only", (
        (K + "answers.py", r"""\r?\n- \[Inbox Index\]\([^()\n]*_Index\.md\)\r?\n- \[Self\]\([^()\n]*People/Self\.md\)\s*\Z""", r"""(?:\n- \[[^\n]*)*\s*\Z"""),)),
    Fault("the start of a chat leaves out the name and an error", "test_todays_value", "- a life reads no name and has no such error", (
        (K + "answers.py", """**({"title": title} if title else {})""", "**{}"),
        (K + "answers.py", """    if not set(short.get("drift_tick") or {}) - {"proposed", "skipped"}:""", """    if not (short.get("drift_tick") or {}).get("proposed"):"""))),
    Fault("forgetting a note hides another that answers the same question", "test_todays_value", "forget_one_of_two_with_the_same_question", (
        (K + "remembering.py", "phase proposal_target questions\"\"\".split())", "phase proposal_target\"\"\".split())"),)),
    Fault("a mark below a framed title is not seen", "test_privacy_metadata_comments test_privacy_yaml_oracle", "hide_a_note_in_an_odd_block", (
        (K + "remembering.py", " else _paragraphs(lines, 2)) else _reason_below(below)", " else _paragraphs(lines, 2)) else None"),)),
    Fault("a mark in braces beside words is not seen", "test_privacy_metadata_comments", "hide_a_note_in_an_odd_block", (
        (K + "remembering.py", """    return "marked" if _says_private(lines if below""", """    return "marked" if False and _says_private(lines if below"""),)),
    Fault("a value on the next line of a mark is not seen", "test_privacy_yaml_oracle", "hide_a_note_in_an_odd_block", (
        (K + "remembering.py", "closing if goes_on else frozenset()", "frozenset()"),)),
    Fault("a comment before the value hides a mark", "test_privacy_yaml_oracle", "hide_a_note_in_an_odd_block", (
        (K + "remembering.py", "    return any(\"#\" in line for line in given) and any(map(", "    return False and any(map("),)),
    Fault("a comment sign in a text block hides a mark", "test_privacy_yaml_oracle", "hide_a_note_in_an_odd_block", (
        (K + "remembering.py", "    if _names_a_closed_value(given):\n", "    if not any(\"#\" in line for line in given) and _names_a_closed_value(given):\n"),
        (K + "remembering.py", "for tags in (False, True))", "for tags in (False,))"))),
    Fault("an empty line in a value ends the metadata", "test_privacy_yaml_oracle", "hide_a_note_in_an_odd_block", (
        (K + "remembering.py", "not (depth or waits or indented and key or listed and holds_list or text[0] in \":}]\")", "True"),)),
    Fault("a name beside a key counts as its value", "test_privacy_metadata_comments test_privacy_yaml_oracle", "write_below_a_framed_title", (
        (K + "remembering.py", "        if closing and not beside and not _NO_VALUE", "        if closing and not _NO_VALUE"),)),
    Fault("a text that begins with a rule line is refused for its own title", "test_everyday_faults", "write_below_a_framed_title", (
        (K + "memory.py", """ if not re.fullmatch(r"\\s*(?:-{3,}|\\.{3,})\\s*", line)).split())""", ").split())"),)),
    Fault("the index in memory answers after the disk took a newer one", "test_everyday_faults", "ask_on_a_full_disk save", (
        (K + "indexer.py", "    keep_in_memory(vault / DB_NAME, None, None)  # the index on the disk", "    pass  # the index on the disk"),)),
    Fault("a sign that no name has does not count in a key with a chance word", "test_credentials", "save_a_secret", (
        (K + "credentials.py", "    if _STRONG.search(rest):", "    if False:"),
        (K + "credentials.py", "(?-i:\\$[A-Z_][A-Z0-9_]*|\\$[a-z_][a-z0-9_]*)", "\\$\\w+"))),
    Fault("a variable with a number in its name is taken for a secret", "test_credentials", "save_what_looks_like_a_secret", (
        (K + "credentials.py", "_is_a_placeholder(written)", "_is_a_placeholder(value)"),)),
    Fault("a text block under a tag hides a mark", "test_privacy_yaml_oracle", "hide_a_note_in_an_odd_block", (
        (K + "remembering.py", " or _holds_an_unread_mark(entries) and _says_private(lines) else None", " else None"),)),
    Fault("a pasted block that is not read is saved", "test_privacy_metadata_comments", "hide_a_note_in_an_odd_block", (
        (K + "remembering.py", """        if reason == "marked" or reason and _says_private(""", """        if reason == "marked" or False and _says_private("""),)),
    Fault("a password is looked for directly behind its word only", "test_credentials", "save_a_secret", (
        (K + "credentials.py", "    places = sorted({(first, last) for first, last, _sure in _hidden_places(text, name)})\n", "    places = []\n"),)),
    Fault("a number is taken for a code without a look at what it is", "test_credentials", "save_what_looks_like_a_secret", (
        (K + "credentials.py", """        elif _DIGITS.fullmatch(value) and not _UNIT.match(line, last) and not _NUMBER_NAME.search(before):""",
         """        elif _DIGITS.fullmatch(value):"""),
        (K + "credentials.py", """    code = code and not _ANOTHER_CODE.search(small, start, end)\n""", ""),
        (K + "credentials.py", "told or not _YEAR.match(value) and", "told or"))),
    Fault("the name of a thing is taken for a password", "test_credentials", "save_what_looks_like_a_secret", (
        (K + "credentials.py", "behind and not _is_like_a_name(value) or", "behind or"),)),
    Fault("the name of a person beside the word for one is taken for a password", "test_credentials", "- the lists hold few such lines", (
        (K + "credentials.py", "(password or near or listed) and not _NAME_OF.search(before)", "(password or near or listed)"),
        (K + "credentials.py", " or _NEXT_PART.search(small, last, password.start())", ""))),
    Fault("a number with a unit behind a door is refused as a PIN", "test_credentials", "save_what_looks_like_a_secret", (
        (K + "credentials.py", "        if _UNIT.match(text, pin.end(3)) or _NUMBER_NAME.search(", "        if False and _NUMBER_NAME.search("),)),
    # ---------------------------------------------------------------- found by the review of 0.6.3
    Fault("a password that is only hidden stands in the index", "test_hidden_value", "save_a_secret", (
        (K + "indexer.py", "        text = composed(observed.shown)", "        text = composed(observed.text)"),)),
    Fault("a password that is only hidden is read with the note", "test_hidden_value", "save_a_secret", (
        (K + "memory.py", "        text = source.shown\n", "        text = source.text\n"),)),
    Fault("a password that is only hidden is quoted", "test_hidden_value", "save_a_secret", (
        (K + "remembering.py", "        return found.shown if found else None", "        return found.text if found else None"),)),
    Fault("a password that is only hidden names the file", "test_hidden_value", "save_a_secret", (
        (K + "memory.py", """        title = hide(title).replace(HIDDEN, "…")\n""", ""),
        (K + "memory.py", """hide(str(text or "")).replace(HIDDEN, "…").splitlines()""", """str(text or "").splitlines()"""))),
    Fault("a password in the profile is given", "test_hidden_value", "- the profile of a life holds no password", (
        (K + "remembering.py", "(None, 0) if text is None else (hide(text), ", "(None, 0) if text is None else (text, "),)),
    Fault("a password in the goal of a chat is kept", "test_hidden_value", "- no goal of a life holds a password", (
        (K + "autopilot.py", "        return hide(RememberingPolicy(vault).admit(hint))", "        return RememberingPolicy(vault).admit(hint)"),)),
    Fault("a new text with a password that is sure is saved", "test_credentials test_hidden_value", "- the simulator does not know which password is sure", (
        (K + "remembering.py", "        if any(isinstance(text, str) and is_not_saved(text) for text in texts):", "        if False:"),)),
    Fault("the outcome of a decision writes the shown text over the file", "test_hidden_value", "- the decisions of a life hold no password", (
        (K + "outcomes.py", "        text = source.text\n", "        text = source.shown\n"),)),
    Fault("an id writes the shown text over the file", "test_hidden_value", "- the simulator gives no id to a note with a password", (
        (K + "ids.py", "        text = source.text\n", "        text = source.shown\n"),)),
    Fault("a name that looks like it says a password takes its note away", "test_hidden_value", "save_talk_about_a_thing", (
        (K + "remembering.py", " or self.content_reason(relative)\n",
         """ or self.content_reason(relative) or ("credential_pattern" if hide(Path(relative).stem) != Path(relative).stem else None)\n"""),)),
    Fault("a save says ok for a note that nobody can read", "test_hidden_value", "- no text of a life is refused for its name", (
        (K + "memory.py", "        reason = policy.withheld_for(text, self._rel(path))\n", "        reason = None\n"),)),
    Fault("a fact is refused for the name that is made of it", "test_hidden_value", "- the simulator finds such a name only by chance", (
        (K + "memory.py", """                safe = "capture"  # the name is made here""", """                pass  # the name is made here"""),)),
    Fault("a longer word is taken for a password", "test_credentials", "- a save then takes a plain name", (
        (K + "credentials.py", """ or beside[1][0] > "\\u0370" and beside[1][0].isalpha())""", ")"),)),
    Fault("a setting behind a comma is taken for a password", "test_credentials", "save_what_looks_like_a_secret", (
        (K + "credentials.py", r"|[a-z_][\w,-]*=.*|", r"|[a-z_][\w-]*=.*|"),)),
    Fault("the words that stand for a password are saved in its place", "test_hidden_value", "- a life writes no note again from what it read", (
        (K + "remembering.py", "        if any(HIDDEN in str(text) for text in texts):", "        if False:"),)),
    Fault("the goal of an open chat of an earlier version is given with its password", "test_hidden_value", "- a life has no state of an earlier version", (
        (K + "autopilot.py", """hide(value) if name in ("task_hint", "capture_title") and isinstance(value, str) else value""", "value"),
        (K + "autopilot.py", """    kept.update({key: hide(kept[key]) for key in ("last_task_hint",) if key in kept})\n""", ""))),
    Fault("a word that left the memory stays in the free pages of the index", "test_hidden_value test_index_update", "- the simulator changes no word of a note into a password", (
        (K + "database.py", """            conn.execute("PRAGMA secure_delete=ON")""", """            pass"""),)),
    Fault("a word that left the memory stays in the word lists of the index", "test_index_update", "- the simulator changes no word of a note into a password", (
        (K + "indexer.py", "    if text_rows:\n", "    if False:\n"),)),
    Fault("doctor does not tell that the name of a note says a password", "test_hidden_value", "- the simulator does not read this line of doctor", (
        (K + "doctor.py", "            if shown != rel:\n", "            if False:\n"),)),
    Fault("a password that an import takes out of its list is given", "test_import_memory test_credentials", "import_a_list_of_passwords", (
        (K + "credentials.py", "origin and announces(origin[1]) else 0", "False else 0"),)),
    Fault("a list below a line that announces it is imported without that line", "test_import_memory", "import_a_list_of_passwords", (
        (K + "importer.py", "            if announces(above):", "            if False:"),)),
    Fault("the second place of a password in a note is given", "test_credentials", "- the texts of a life hold each password once", (
        (K + "credentials.py", "    if values:\n        places = sorted({*places,", "    if False:\n        places = sorted({*places,"),)),
    Fault("the reference promises every list of passwords", "test_credentials", "- a sentence of a document is in no life", (
        ("docs/reference.md", """- in a list below a heading or a line that only says so ("# Passwords", "**Passwords**", "Here are my passwords:"), when each entry
  has a bullet, a number or a colon
""", """- in a list below "Passwords"
"""),)),
    Fault("a number sign in a question takes the notes with the same question away", "test_todays_value", "forget_one_of_two_with_the_same_question", (
        (K + "remembering.py", "found[0] for found in _QUOTED_OR_COMMENT.finditer(line) if not found[1]", "_YAML_COMMENT.findall(line)"),)),
    Fault("a list of passwords is known in one form only", "test_credentials", "import_a_list_of_passwords", (
        (K + "credentials.py", "    most = 9 if colon or titled and said.start() == first else 4 if titled else 3\n", "    most = 0 if colon else 4 if titled else 0\n"),)),
    Fault("a ticket, a road and a verb are taken for a password", "test_credentials", "save_what_looks_like_a_secret save_talk_about_a_thing", (
        (K + "credentials.py", '_PASS = ("(?=pass)" + "".join(f"(?<!{word}[ -])" for word in _TICKETS) + r"(?<![a-zà-ÿ])pass(?=[*_\\"`]{0,2}\\s?[:=|])"',
         '_PASS = (r"(?<![a-zà-ÿ])pass(?![a-z])"'),)),
    Fault("a rule for passwords and the name of a format are refused", "test_credentials", "save_what_looks_like_a_secret", (
        (K + "credentials.py", " or _SIGNS_ALLOWED.search(value) or", " or"),)),
    Fault("a number far from the word PIN is refused with its note", "test_credentials", "- the lists hold few such lines", (
        (K + "credentials.py", "pin.start(3), pin.end(3), beside", "pin.start(3), pin.end(3), True"),)),
    Fault("validate says the words of a link that a note does not show", "test_hidden_value", "- the texts of a life hold no such link", (
        (K + "validator.py", "                if source and source.shown != source.text:\n", "                if False:\n"),)),
    Fault("a wide space before a comment hides a mark", "test_privacy_yaml_oracle", "- the texts of a life hold no such sign", (
        (K + "remembering.py", """    stripped = line.strip(" \\t")\n""", """    stripped = line.strip()\n"""),)),
    Fault("three points and a word end the metadata", "test_privacy_yaml_oracle", "- the texts of a life hold no such line", (
        (K + "remembering.py", r"""|\.\.\.(?:[ \t]+(?:#.*)?)?)\Z")""", r"""|\.\.\.[ \t]*(?:#.*)?)\Z")"""),)),
    Fault("a passage that reads like a credential takes its note away in silence", "test_hidden_value", "- the texts of a life hold no such passage", (
        (K + "remembering.py", """return isinstance(row, str) and row in self.state["forgotten"]""", "return isinstance(row, str) and self.scrub(row) != row"),)),
    Fault("nobody is told that a word is hidden", "test_hidden_value", "- the simulator does not run doctor on such a note", (
        (K + "doctor.py", "            if source.shown != source.text:\n", "            if False:\n"),)),
    Fault("a profile with a hidden word waits for approval for ever", "test_hidden_value", "- the profile of a life holds no password", (
        (K + "approved_profile.py", """Counter(_lines(hide(self.approved or "")))""", """Counter(_lines(self.approved or ""))"""),)),
    Fault("a summary that is sent again on another day is refused", "test_session_repairs", "- a life sends no summary twice", (
        (K + "memory.py", "answers.origin(existing) != answers.origin(split_frontmatter(text)[0])", "answers.came_from(existing) != answers.came_from(split_frontmatter(text)[0])"),)),
    Fault("instructions in the folder of a project are given as a note", "test_left_out test_recall_repairs", "- a life has no such file", (
        (K + "indexer.py", "            if name in _INSTRUCTIONS or current == vault", "            if current == vault"),)),
    Fault("a postal code below a line with a door is taken for a PIN", "test_credentials", "save_what_looks_like_a_secret", (
        (K + "credentials.py", 'max(text.rfind("\\n", 0, pin.start()) + 1, pin.start() - 40)', "max(0, pin.start() - 40)"),)),
    Fault("a picture in a note is taken for a key", "test_credentials", "- the simulator writes no note of that size", (
        (K + "credentials.py", '        text = _PICTURE.sub(" ", text)\n', "        pass\n"),)),
    Fault("a note named like a file for assistants is left out in every folder", "test_left_out", "write_a_note", (
        (K + "indexer.py", "            if name in _INSTRUCTIONS or current == vault", """            if name.lower() in PRODUCT_FILES and current != vault:
                continue
            if name in _INSTRUCTIONS or current == vault"""),)),
    Fault("a template in a folder of its own is left out, and nobody is told", "test_left_out", "write_a_note", (
        (K + "doctor.py", 'for item in folder.rglob("*")', 'for item in folder.glob("*")'),)),
    Fault("a replaced note whose newer one is gone is given nowhere, and nobody is told", "test_left_out", "correct_and_forget_the_new_one", (
        (K + "doctor.py", """            found.setdefault("replaced_by_nothing", []).append((rel, ""))""", "            pass"),)),
    Fault("each older value of a chain is told as one whose newer note is gone", "test_left_out", "- the simulator does not read what doctor says about a chain", (
        (K + "doctor.py", "policy.source(vault / current_of(replaced, rel))", "policy.source(vault / replaced[rel]['replacement'])"),)),
    Fault("the summary of a chat is given like a fact of the person", "test_todays_value", "end_the_chat", (
        (K + "answers.py", """{"session", "episodic"} <= set(""", """{"session", "nothing"} <= set("""),)),
    Fault("forgetting a fact does not name the summary that tells it too", "test_todays_value", "- the simulator does not judge whether two notes tell the same", (
        (K + "memory.py", """**({"same_topic": near} if near else {}),""", ""),)),
    Fault("a chance word in a key excuses it", "test_credentials", "save_a_secret", (
        (K + "credentials.py", """    return odd <= max(1, len(value) * 0.15)""", """    return True"""),)),
    Fault("a full disk takes the index away", "test_everyday_faults", "save ask_on_a_full_disk", (
        (K + "indexer.py", """        if (unusable or state == "missing") and not takes_new_data(""", """        if False and not takes_new_data("""),
        (K + "indexer.py", """                _take_back(db_path, backup)""", """                pass"""))),
    Fault("the newest note is missing while the disk is full", "test_everyday_faults", "save ask_on_a_full_disk", (
        (K + "indexer.py", """            _build_in_memory(vault, sources)
""", """            pass
"""),)),
    # ---------------------------------------------------------------- found by the verdict on 0.6.3
    Fault("a note that shares a sentence with a forgotten one is gone", "test_forgetting", "forget_one_of_a_series forget_a_note_that_others_name", (
        (K + "remembering.py", "self._forgotten_notes().has(relative, sha256, text)", "(self._forgotten_notes().has(relative, sha256, text) or bool(self.forgotten_sentences.said_in(text)))"),)),
    Fault("a note that says nothing but sentences of a forgotten one is gone", "test_forgetting", "forget_a_note_that_others_name", (
        (K + "remembering.py", "self._forgotten_notes().has(relative, sha256, text)", "(self._forgotten_notes().has(relative, sha256, text) or _says_only(text, self.forgotten_sentences))"),)),
    Fault("a copy of a forgotten note is given", "test_forgetting", "forget_a_title_and_its_copies", (
        (K + "remembering.py", "if sha256 in self.files or self.texts and _of_this_text(text_key, sha256, text) in self.texts:", "if sha256 in self.files:"),)),
    Fault("the same words under another title are taken for a copy", "test_forgetting", "- the notes of a life have titles of their own", (
        (K + "remembering.py", "        words = [*title, *words]\n", "        pass\n"),)),
    Fault("nobody hears that a copy went with the forgotten note", "test_forgetting", "forget_a_title_and_its_copies", (
        (K + "remembering.py", """("also_forgotten", copies), """, ""),)),
    Fault("nobody hears that another note still says it", "test_forgetting", "forget_one_of_a_series", (
        (K + "remembering.py", """("still_says", rows[:_NAMED_LINES]),""", ""),)),
    Fault("the people who were present stand before the secret that two notes tell", "test_forgetting", "- the simulator does not judge which sentence tells more", (
        (K + "remembering.py", "min(said, key=lambda words: (many[words], -len(words)), default=\"\")", "said[0]"),)),
    Fault("an assistant saves every forgotten text again", "test_forgetting", "save forget say_a_forgotten_thing_again", (
        (K + "remembering.py", "        elif isinstance(value, str) and (said := self._said_nowhere_else(value)):", "        elif False and (said := self._said_nowhere_else(value)):"),)),
    Fault("what another note says can never be saved again", "test_forgetting", "save forget say_a_forgotten_thing_again", (
        (K + "remembering.py", "for path in iter_notes(self.vault) if found else ():", "for path in ():"),)),
    Fault("a text that another note says is refused for the title that is cut from it", "test_forgetting", "save forget say_a_forgotten_thing_again", (
        (K + "remembering.py", "found -= _Sentences(found).said_in(note, anywhere=True)", "found -= _Sentences(found).said_in(note)"),)),
    Fault("nobody hears of a note that says a short forgotten sentence inside a longer one", "test_forgetting", "- few facts of a life are so short", (
        (K + "remembering.py", "asked.said_in(note.text, anywhere=True)", "asked.said_in(note.text)"),)),
    Fault("nobody hears which sentence of a text is refused", "test_forgetting", "- the simulator reads only whether a refusal speaks of forgetting", (
        (K + "remembering.py", """raise PolicyError(WHY_REFUSED["forgotten"] + which)""", """raise PolicyError(WHY_REFUSED["forgotten"])"""),)),
    Fault("nobody is told later that another note still says it", "test_forgetting", "- the simulator does not run doctor on such a note", (
        (K + "doctor.py", """            found.setdefault("still_says" if any(many[sentence] <= 3 for sentence in said) else "shares_a_line", []).append((rel, ""))\n""", "            pass\n"),)),
    Fault("a copy that a person wrote later is gone, and nobody is told where it lies", "test_forgetting", "- the simulator does not run doctor on such a note", (
        (K + "doctor.py", """            reason = "forgotten_too"\n""", "            pass\n"),)),
    Fault("after an update a copy of a note that was forgotten before is given", "test_forgetting", "- a life has no list of an older version", (
        (K + "remembering.py", "*_print_of_text(key)]} if key and not _texts_of(record) else {})}", "]} if False else {})}"),)),
    Fault("a word with vowel signs is four words", "test_forgetting", "- two texts of a life share no long word with vowel signs", (
        (K + "remembering.py", "(_OLD_WORD if text.isascii() else cut or _word())", "_OLD_WORD"),)),
    Fault("a related note is named with a word that looks like a password", "test_hidden_value", "- a life links few notes", (
        (K + "memory.py", """composed(RememberingPolicy(self.vault).read(path) or "")""", """composed(path.read_text(encoding="utf-8", errors="replace"))"""),)),
    Fault("an id is made of a word that looks like a password", "test_hidden_value", "- a life gives no id to such a note", (
        (K + "ids.py", "parse_frontmatter(source.shown)", "parse_frontmatter(source.text)"),)),
    Fault("a mark in the word of another language does nothing", "test_privacy_marks", "write_a_private_note", (
        (K + "marks.py", "    statut état estado estatus situação stato статус состояние الحالة حالة الوضع स्थिति स्टेटस สถานะ 状态 狀態 ステータス 状態 상태", "    "),)),
    Fault("a word such as personnel closes an ordinary note", "test_privacy_marks", "write_an_open_note", (
        (K + "marks.py", "    if name in YES_FLAGS:\n", "    if name in YES_FLAGS and any(not _opens(label, level=False) for label in labels):\n        return True\n    if name in YES_FLAGS:\n"),)),
    # ---------------------------------------------------------------- found by the review of its repair
    Fault("a note with the text of the profile takes the profile out of memory", "test_forgetting", "- no life copies the profile", (
        (K + "remembering.py", " and relative.casefold() != _PROFILE and self._forgotten_notes()", " and self._forgotten_notes()"),
        (K + "remembering.py", "if same and other.casefold() != _PROFILE and", "if same and"))),
    Fault("nobody hears that the profile tells the forgotten fact too", "test_forgetting", "- the simulator does not judge what an assistant is told to do", (
        (K + "memory.py", "draft that section without the line with `memory_propose_self_update`.", "say so."),)),
    Fault("nobody hears that the value before the forgotten one is given to nobody", "test_forgetting", "- the simulator knows that a replaced value is not given", (
        (K + "remembering.py", """("was_replaced_by_it", replaced[:_NAMED_NOTES]), """, ""),)),
    Fault("notes with the same people crowd out the one that tells the forgotten fact in other words", "test_forgetting", "- the simulator cannot tell which note says the same in other words", (
        (K + "remembering.py", "for words in body if words not in many) or text", "for words in sentences if words not in many) or text"),)),
    Fault("the notes nearest to a forgotten one are looked for in an old index", "test_forgetting", "- a life asks before it forgets", (
        (K + "memory.py", "            self._ensure_index()\n        named =", "            pass\n        named ="),)),
    Fault("nobody is told that what was written into a forgotten file later is not in memory", "test_forgetting", "- the simulator does not run doctor on such a note", (
        (K + "doctor.py", """                    reason = "forgotten_changed"\n""", "                    pass\n"),)),
    Fault("doctor ends at a forgotten file that cannot be read", "test_forgetting", "- the simulator does not run doctor on such a note", (
        (K + "doctor.py", "with contextlib.suppress(OSError):  # a file that cannot be read is forgotten", "with contextlib.suppress():  # a file that cannot be read is forgotten"),)),
    Fault("a title that differs in one sign makes a copy", "test_forgetting", "- the titles of a life differ in words", (
        (K + "remembering.py", "    title, words = (_FORM.sub(\"\", unicodedata.normalize(\"NFKC\", part)).split() for", "    title, words = (re.findall(r\"\\w+\", unicodedata.normalize(\"NFKC\", part)) for"),)),
    Fault("a long forgotten note slows every question", "test_forgetting", "- the notes of a life are short", (
        (K + "remembering.py", "if tuple(sorted(fp.items())) not in have]", "if fp not in mine[\"fingerprints\"]]"),)),
    Fault("`sharing: no` gives the note to everybody", "test_privacy_marks", "write_a_private_note", (
        (K + "marks.py", "_WHO_SEES = _SEEN | {\"sharing\"}", "_WHO_SEES = frozenset()"),)),
    Fault("a note for everybody is private in some languages", "test_privacy_marks", "write_an_open_note", (
        (K + "marks.py", " tutti все الجميع सभी ทุกคน 所有人 任何人 全員 모두", ""),)),
    Fault("a sum is taken for a year, and the forgotten sentence with it is saved again", "test_forgetting", "- few facts of a life are so short", (
        (K + "remembering.py", "(?:1[89]|20)\\d\\d|", "\\d{4}|"),)),
    # ---------------------------------------------------------------- found by the random lives on its repair
    Fault("a short sentence behind a comment comes back with new words beside it", "test_forgetting", "forget_a_note_with_words_in_every_corner", (
        (K + "remembering.py", "    for words, prints in itertools.chain(places, heads):\n", "    for words, prints in ():\n"),)),
    Fault("a forgotten sentence over two lines can be said again", "test_privacy_policy test_forgetting", "- the texts of a life are not broken over lines", (
        (K + "remembering.py", "        if goes_on:\n            first = sentences[0]", "        if False:\n            first = sentences[0]"),)),
    # ---------------------------------------------------------------- found by the verdict on 0.6.1
    Fault("a sentence of three words behind a name can be said again", "test_privacy_policy", "forget_a_note_with_words_in_every_corner", (
        (K + "remembering.py", "for part, length in lengths.items() if length > 2]", "for part, length in lengths.items() if length > 3]"),)),
    Fault("three words behind a colon hide every sentence that holds them", "test_privacy_policy", "- the texts of a life hold few such lines", (
        (K + "remembering.py", "[_Alone(part) if length <= _MOST_ALONE else part for", "[part for"),)),
    Fault("forgetting a note hides every note with the name of the same client", "test_privacy_policy", "- the texts of a life hold few long names", (
        (K + "remembering.py", "_Alone(part) if length <= _MOST_ALONE else", "_Alone(part) if length == 3 else"),)),
    Fault("forgetting a budget hides every note with the same sum", "test_privacy_policy", "- few lives forget one of two notes with the same sum", (
        (K + "remembering.py", '_length(_NUMBER.sub("0", part))', "_length(part)"),)),
    Fault("a word in bold cuts a forgotten sentence in two", "test_privacy_policy", "- the texts of a life hold no such line", (
        (K + "remembering.py", 'for part in (*said, " ".join(said)) if', "for part in said if"),)),
    Fault("a forgotten note of one word comes back when it is moved", "test_moved_and_odd_notes", "- each fact of a life has more words", (
        (K + "remembering.py", """return "forgotten" if self._is_forgotten(""", """return "forgotten" if False and self._is_forgotten("""),)),
    Fault("another note at the place of the new value is given as that value", "test_moved_and_odd_notes", "- no life gives a used name to another note", (
        (K + "remembering.py", "        if not known or not known[\"moment\"]:\n", "        if True:\n"),)),
    Fault("importing the same file again doubles each fact that was moved", "test_import_memory", "- no life imports a file again after it moved the notes", (
        (K + "importer.py", "            if lies_at:", "            if False:"),)),
    Fault("a sentence that looks like a name can be said again", "test_privacy_policy", "- the texts of a life hold no such sentence", (
        (K + "remembering.py", "for part, length in lengths.items() if length > 2]", "for part, length in lengths.items() if length > 2 and not _is_a_name(part)]"),)),
    Fault("a person in a forgotten diary takes each list of persons away", "test_privacy_policy", "- the texts of a life hold few lists of names", (
        (K + "remembering.py", "    said = [sentence for sentence in said if len(said) == 1 or", "    said = [sentence for sentence in said if True or"),)),
    Fault("a client in a forgotten diary takes the page of that client away", "test_privacy_policy", "- the texts of a life hold few pages of clients", (
        (K + "remembering.py", "for line in heads if not _is_a_name(line) for sentence", "for line in heads for sentence"),)),
    Fault("a tick box before a forgotten sentence lets it back in", "test_privacy_policy", "- a life says a forgotten sentence in few forms", (
        (K + "remembering.py", '_MARKS.sub(" ", sentence)', "sentence"),)),
    Fault("the notes of one day are one note", "test_moved_and_odd_notes", "- a life has no notes of an older version", (
        (K + "remembering.py", ' if found and found[2].partition(".")[2].strip("0") else ""', ' if found else ""'),)),
    Fault("three words in bold inside a sentence hide the sentence", "test_privacy_policy", "- the texts of a life hold no such sentence", (
        (K + "remembering.py", "(words for words in clauses if len(clauses) == 1 or len(words.split()) > 3 and not _are_names(words))",
         "(part for said in _clauses(sentence) for part in said)"),)),
    Fault("a note is another one after a program put quotes around its time", "test_moved_and_odd_notes", "- a life has no program that edits metadata", (
        (K + "remembering.py", """^timestamp:[ \\t]*[\\"']?(""", "^timestamp: *("),)),
    Fault("a decision of an older version stays with the path", "test_moved_and_odd_notes", "- a life has no list of an older version", (
        (K + "indexer.py", "    policy.learn()\n", ""),)),
    Fault("a corrected copy of the new value leaves the old question without an answer", "test_moved_and_odd_notes", "- it says less, and nothing untrue", (
        (K + "remembering.py", "        waiting = list(placed.values())\n", "        waiting = []\n"),)),
    Fault("a changed fact is taken for the one that was imported", "test_import_memory", "- no life imports a file again after it moved the notes", (
        (K + "importer.py", '    return " ".join(text.split())\n', '    return " ".join(re.findall(r"\\w+", text))\n'),)),
    Fault("an old value is true again when its note is moved", "test_moved_and_odd_notes", "save correct tidy_up", (
        (K + "remembering.py", "        return self._by_text.get(sha256) or self._found_in(self._listed_notes(), relative, sha256, text)\n", "        return self._by_text.get(sha256)\n"),)),
    Fault("a copy of an old value is given as true", "test_moved_and_odd_notes", "save correct tidy_up", (
        (K + "remembering.py", "        return self._by_text.get(sha256) or ", "        return "),
        (K + "remembering.py", "            if known[\"words\"]:\n", "            if False:\n"))),
    Fault("the new value does not answer an old question after it was moved", "test_moved_and_odd_notes", "- it says less, and nothing untrue", (
        (K + "remembering.py", "        placed = {name: {**record, \"replacement\": self._moved.get(record[\"replacement\"], record[\"replacement\"])}\n", "        placed = {name: record\n"),)),
    Fault("a note that a person wrote is true again when it is moved and written on", "test_moved_and_odd_notes", "- a life writes on no old note", (
        (K + "remembering.py", "            if gone and not known[\"moment\"] and known[\"says\"]:\n", "            if False:\n"),)),
    Fault("a note that was made from an old one is hidden", "test_moved_and_odd_notes", "- a life makes no note from another", (
        (K + "remembering.py", "                if gone and moment:\n", "                if moment:\n"),)),
    Fault("a value that is true again is hidden as the old one", "test_moved_and_odd_notes", "- a life says each fact once", (
        (K + "memory.py", """timestamp: {datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%fZ")}""", "timestamp: {today}T00:00:00Z"),)),
    Fault("a note with a colon or capitals in its name cannot be forgotten", "test_moved_and_odd_notes", "decide_about_a_note_with_an_odd_name", (
        (K + "remembering.py", "            and value.lower().endswith(\".md\"))", "            and \":\" not in value and value.endswith(\".md\"))"),)),
    Fault("a quotation of an import does not say where it came from", "test_todays_value", "- the simulator marks what is saved, not what is imported", (
        (K + "importer.py", "\"import:\" + key, source=origin + context)", "\"import:\" + key)"),
        (K + "answers.py", "\"imported\" in frontmatter[\"tags\"]:", "False:"))),
    Fault("a copy stays when a program wrote the day into it under another name", "test_forgetting", "- no step has such a program", (
        (K + "remembering.py", '"|(?:date_?|last_?)*(?:created|updated|modified|edited)(?:_?(?:at|on|date|time))?"', '"|created|updated|modified"'),)),
    Fault("`private: maybe` keeps a note private, and nobody is told", "test_left_out", "- what doctor says breaks no promise", (
        (K + "marks.py", "if plain(key) not in LEVELS | CLOSED_FLAGS:", "if plain(key) not in LEVELS:"),)),
    Fault("a short or a long rule is not drafted, and nobody is told", "test_import_memory", "- the count of a report breaks no promise", (
        (K + "importer.py", "    if len(rule.split()) < 2:\n", "    if not 3 <= len(rule.split()) <= 40 or len(rule) > 200:\n"),)),
]


def put_back(copy: Path, fault: Fault) -> str | None:
    """Break the copy. What is wrong with the entry itself, or None."""
    for relative, repaired, broken in fault.edits:
        text = (copy / relative).read_text(encoding="utf-8")
        if text.count(repaired) != 1:
            return f"{relative} holds the text {text.count(repaired)} times: {repaired.strip().splitlines()[0][:70]}"
        (copy / relative).write_bytes(text.replace(repaired, broken).encode("utf-8"))
    return None


def _run(copy: Path, *argv: str) -> str:
    done = subprocess.run([sys.executable, "-B", *argv], cwd=copy, capture_output=True, text=True, encoding="utf-8",
                          errors="replace", stdin=subprocess.DEVNULL, timeout=1800,
                          env={**os.environ, "PYTHONPATH": os.pathsep.join((str(copy), str(copy / "tests"))), "PYTHONUTF8": "1"})
    return done.stdout + done.stderr


def _failed(copy: Path, modules: str) -> tuple[list[str], str]:
    said = _run(copy, "-m", "unittest", *modules.split())
    ran = "Ran " in said and "_FailedTest" not in said
    return list(dict.fromkeys(re.findall(r"^(?:FAIL|ERROR): (\w+)", said, re.M))), "" if ran else said[-300:]


def by_checks(copy: Path, fault: Fault) -> tuple[bool, str]:
    failed, trouble = _failed(copy, fault.checks)
    if trouble:
        return False, "the checks did not run: " + trouble
    if failed:  # the same checks must hold on the repaired code, in the same kind of copy
        for relative, _repaired, _broken in fault.edits:
            (copy / relative).write_bytes((ROOT / relative).read_bytes())
        before, _ = _failed(copy, fault.checks)
        failed = [name for name in failed if name not in before]
    return bool(failed), ", ".join(failed)[:150]


WHOLE_LIST = {"save_a_secret": "credentials", "save_what_looks_like_a_secret": "not_credentials", "write_a_private_note": "private_notes"}
"""Steps that take one entry of a list. One entry may be the only one that shows a fault, so a life goes through all of them."""


def by_life(copy: Path, fault: Fault, lives: int, steps: int) -> tuple[bool, str]:
    if fault.steps in WHOLE_LIST:
        lives, steps = 4, len(json.loads((copy / "tests/life/data.json").read_text(encoding="utf-8"))[WHOLE_LIST[fault.steps]])
    said = _run(copy, "tests/life/life.py", "--jobs", "4", "--lives", str(lives), "--steps", str(steps), "--only", *fault.steps.split())
    found = re.search(r"^promise .*\n +(.*)", said, re.M)
    return bool(found), found[1][:150] if found else said.strip().splitlines()[-1]


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("words", nargs="*", help="only faults whose name holds one of these words")
    parser.add_argument("--life", action="store_true", help="judge by random lives")
    parser.add_argument("--lives", type=int, default=12)
    parser.add_argument("--steps", type=int, default=16)
    parser.add_argument("--jobs", type=int, default=max(1, (os.cpu_count() or 2) // 4))
    args = parser.parse_args(argv)
    chosen = [fault for fault in FAULTS if not args.words or any(word in fault.name for word in args.words)]

    def judge(fault: Fault) -> tuple[str, str]:
        if args.life and fault.steps.startswith("-"):
            return "no life", fault.steps[2:]
        with tempfile.TemporaryDirectory(prefix="ta-seed-", ignore_cleanup_errors=True) as folder:
            copy = Path(folder) / "tree"
            make_copy(copy)
            problem = put_back(copy, fault)
            if problem:
                return "MOVED", problem
            found, what = by_life(copy, fault, args.lives, args.steps) if args.life else by_checks(copy, fault)
            return "found" if found else "MISSED", what

    missed = 0
    with futures.ThreadPoolExecutor(args.jobs) as pool:
        for fault, (verdict, what) in zip(chosen, pool.map(judge, chosen)):
            missed += verdict in {"MOVED", "MISSED"}
            print(f"{verdict:8} {fault.name}\n         {what}", flush=True)
    print(f"\n{len(chosen) - missed} of {len(chosen)} faults found" if chosen else "no fault has such a name")
    return 1 if missed or not chosen else 0


if __name__ == "__main__":
    sys.exit(main())
