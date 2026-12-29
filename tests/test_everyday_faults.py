"""Faults that a person meets in ordinary use: odd titles, a second summary, a vault that is read-only."""
from __future__ import annotations

import contextlib
import io
import json
import os
import shutil
import subprocess
import time
import unittest
from pathlib import Path
from unittest import mock

from support import ROOT, TempVaultCase

from knowledgeos.memory import MemoryAPI, dispatch
from knowledgeos.parser import parse_frontmatter


class EverydayFaults(TempVaultCase):
    def call(self, tool, **arguments):
        return dispatch(MemoryAPI(self.vault), tool, arguments)

    def doctor(self):
        from knowledgeos.doctor import run_doctor

        screen = io.StringIO()
        with contextlib.redirect_stdout(screen):
            code = run_doctor(self.vault)
        return code, screen.getvalue()

    # titles

    def test_a_title_is_read_back_as_it_was_given(self):
        for title in ("Yes", "No", "false", "on", "[a, b]", 'Don\'t say "no"', "Note: 'alpha'", '"quoted"', "C # sharp",
                      "back\\slash", "it's", "1984", "2026-12-01", "3 birds", "{x}", "~", "null", "a: b", "'"):
            with self.subTest(title=title):
                saved = self.call("memory_capture", title=title, content="The heron stands in the pond.")
                note = (self.vault / saved["path"]).read_text(encoding="utf-8")
                self.assertEqual(parse_frontmatter(note)["title"], title)
        from knowledgeos.validator import validate_vault

        self.assertEqual(validate_vault(self.vault)["errors"], [])

    def test_a_list_keeps_a_comma_inside_quotes(self):
        read = parse_frontmatter('---\ntags: [a, "b, c", \'d\']\nyes: yes\nword: "yes" # said\n---\n')
        self.assertEqual((read["tags"], read["yes"], read["word"]), (["a", "b, c", "d"], True, "yes"))

    def test_a_title_does_not_stop_at_an_abbreviation(self):
        from knowledgeos.memory import title_from_text

        for text, title in (("Dr. Rao is my dentist. She is in Pune.", "Dr. Rao is my dentist"),
                            ("I pay for tools, e.g. Figma. It costs a lot.", "I pay for tools, e.g. Figma"),
                            ("J. S. Bach wrote it. I play it.", "J. S. Bach wrote it"),
                            ("It is late. I sleep.", "It is late"), ("Dr.", "Dr")):
            self.assertEqual(title_from_text(text), title)

    def test_a_text_that_begins_with_a_line_is_saved_without_a_title(self):
        """The title came from the first words, `--- Lunch ---`, and the text was refused for its own title."""
        for content in ("---\nLunch\n---\nBring the sandwiches.", "---\n\nBring the sandwiches.", "...\nBring the sandwiches.", "---\ntitle: Lunch\n---\nBring the sandwiches."):
            with self.subTest(content=content):
                saved = self.call("memory_capture", content=content)
                self.assertTrue(saved.get("ok"), saved)
                found = self.call("memory_search", query="sandwiches")["ranked"]
                self.assertIn(saved["path"], [row["path"] for row in found])
                (self.vault / saved["path"]).unlink()

    @unittest.skipUnless(shutil.which("git"), "needs git")
    def test_the_report_of_the_last_days_names_folders_in_every_script(self):
        folders = ("Büro", "कार्य", "会議", "My plans")
        for folder in folders:
            self.write(f"{folder}/n.md", "# N\n\nText.\n")
        for args in (("init", "-q"), ("add", "-A"), ("commit", "-qm", "x")):
            subprocess.run(["git", "-c", "user.name=x", "-c", "user.email=x@example.com", *args],
                           cwd=self.vault, capture_output=True, stdin=subprocess.DEVNULL, check=True)
        self.assertLessEqual(set(folders), set(self.call("memory_drift", days=30)["edits_by_folder"]))

    def test_the_name_of_the_person_stands_in_the_profile_as_given(self):
        from knowledgeos.init_vault import init_vault

        vault = Path(self._tmp.name) / "named"
        init_vault(vault, source_root=ROOT, owner_name='Alex "Ace" O\'Brien: CEO')
        self.assertIn('\n# Self (Alex "Ace" O\'Brien: CEO)\n', (vault / "People" / "Self.md").read_text(encoding="utf-8"))

    # chats

    def test_a_second_summary_of_one_chat_is_kept(self):
        start = self.call("memory_session_start")["session_id"]
        said = ["We chose the heron logo.", "Then we chose the blue paper."]
        paths = [self.call("memory_session_end", session_id=start, summary=text)["captured"]["path"] for text in said]
        self.assertEqual(len(set(paths)), 2)
        for path, text in zip(paths, said):
            self.assertIn(text, (self.vault / path).read_text(encoding="utf-8"))
        for text, path in zip(said, paths):  # a retry of either writes nothing new
            self.call("memory_session_end", session_id=start, summary=text)
        self.assertEqual(len(list((self.vault / "Inbox").glob("capture-*.md"))), 2)

    def test_a_state_file_of_another_shape_does_not_stop_the_chat(self):
        from knowledgeos.autopilot import STATE_FILE, state_dir

        self.call("memory_session_start")
        path = state_dir(self.vault) / STATE_FILE
        good = json.loads(path.read_text(encoding="utf-8"))
        for key in [*good, "last_drift_propose_ts", "soft_prompts_asked", "real_sessions", "sessions_completed"]:
            for odd in ("text", 5, [1], {"a": 1}, None, True, {"a": None}):
                with self.subTest(key=key, odd=odd):
                    path.write_text(json.dumps({**good, key: odd}), encoding="utf-8")
                    started = self.call("memory_session_start", task_hint="plan")
                    self.assertTrue(started.get("session_id"), started)
                    ended = self.call("memory_session_end", session_id=started["session_id"], summary="Planned.")
                    self.assertNotIn("error", ended)

    # notes

    def test_a_note_without_dates_is_in_the_timeline(self):
        note = self.vault / "Projects" / "boat.md"
        note.write_text("# Boat\n\nThe boat needs paint.\n", encoding="utf-8")
        self.assertIn("Projects/boat.md", [row["path"] for row in self.call("memory_timeline", days=7)["notes"]])
        old = time.time() - 90 * 86400
        os.utime(note, (old, old))
        self.assertNotIn("Projects/boat.md", [row["path"] for row in self.call("memory_timeline", days=7)["notes"]])

    def test_an_id_leaves_every_other_line_as_it_was(self):
        from knowledgeos.ids import assign_ids_for_vault

        note = self.vault / "Concepts" / "odd.md"
        before = "---\ntype: concept\ntitle: One Two\x0cThree\ntags: [t]\n---\n\n# One\n"
        note.write_text(before, encoding="utf-8")
        assign_ids_for_vault(self.vault, write=True)
        after = note.read_text(encoding="utf-8")
        self.assertEqual("".join(line for line in after.splitlines(True) if not line.startswith(("id: ", "schema: "))),
                         before)

    def test_a_note_with_many_links_is_checked_at_once(self):
        from knowledgeos.validator import validate_vault

        (self.vault / "Projects" / "links.md").write_text(
            "---\ntype: project\ntitle: Links\ndescription: d\ntags: [t]\n---\n\n"
            + "".join(f"- [n{n}](missing-{n}.md) and some words after it\n" for n in range(4000)), encoding="utf-8")
        began = time.monotonic()
        self.assertGreaterEqual(validate_vault(self.vault)["summary"]["errors"], 4000)
        self.assertLess(time.monotonic() - began, 8)

    def test_an_outcome_may_hold_both_quote_signs(self):
        note = self.vault / "Decisions" / "move.md"
        note.write_text("---\ntype: decision\ntitle: Move\ndescription: d\ntags: [t]\nstatus: active\n"
                        "outcome_status: pending\nupdated: 2026-01-01\n---\n\n# Move\n\nWe wait.\n", encoding="utf-8")
        said = 'The team said "don\'t migrate" and it held up'
        seen = self.call("memory_get_note", path_or_id="Decisions/move.md")
        done = self.call("memory_record_outcome", path="Decisions/move.md", expected_sha256=seen["sha256"],
                         outcome_status="confirmed", actual_outcome=said, lesson="Wait.")
        self.assertNotIn("error", done)
        self.assertEqual(parse_frontmatter(note.read_text(encoding="utf-8"))["actual_outcome"], said)

    # commands

    def test_breathe_says_when_it_failed(self):
        from knowledgeos.__main__ import main

        with mock.patch.object(MemoryAPI, "session_start", return_value={"ok": False, "error": "no"}), \
                contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(main(["breathe", "--vault", str(self.vault)]), 1)

    def test_the_hook_takes_both_spellings_of_the_vault(self):
        from knowledgeos.claude_hook import main

        event = json.dumps({"hook_event_name": "SessionStart", "source": "startup"})
        said = []
        for argv in (["--vault", str(self.vault)], [f"--vault={self.vault}"]):
            out = io.StringIO()
            main(argv, stdin=io.StringIO(event), stdout=out)
            said.append(out.getvalue())
        self.assertTrue(said[0])
        self.assertEqual(*said)

    def test_the_server_answers_no_message_without_an_id(self):
        from knowledgeos.mcp_server import MCPServer

        server = MCPServer(self.vault)
        for method in ("ping", "tools/list", "initialize", "tools/call", "other"):
            self.assertIsNone(server.handle({"jsonrpc": "2.0", "method": method, "params": {"name": "memory_self_get"}}))
            self.assertIsNotNone(server.handle({"jsonrpc": "2.0", "id": 0, "method": method, "params": {}}))

    # broken vaults

    @unittest.skipIf(os.name == "nt" or os.geteuid() == 0, "folder rights work in another way here")
    def test_a_vault_that_cannot_be_written_is_still_read(self):
        self.call("memory_capture", title="Staging", content="Staging is in Dublin.")
        state = Path(os.environ["KNOWLEDGEOS_STATE_DIR"])
        for folders in ([self.vault], [self.vault, state]):
            with self.subTest(folders=len(folders)):
                paths = [path for folder in folders for path in (folder, *folder.rglob("*"))]
                modes = {path: path.stat().st_mode for path in paths}
                for path in reversed(paths):
                    path.chmod(modes[path] & ~0o222)
                try:
                    found = self.call("memory_search", query="Dublin")
                    code, screen = self.doctor()
                    saved = self.call("memory_capture", content="Production is in Cork.")
                finally:
                    for path in paths:
                        path.chmod(modes[path])
                self.assertTrue(any("Staging" in row["path"] for row in found.get("ranked") or []), found)
                self.assertFalse(saved.get("ok"))
                self.assertEqual(code, 1)
                self.assertIn("cannot be written", screen)

    def test_doctor_fails_when_a_main_tool_cannot_work(self):
        self.assertEqual(self.doctor()[0], 0)
        profile, inbox = self.vault / "People" / "Self.md", self.vault / "Inbox"
        drafts, policy = self.vault / "People" / "Self-Proposals", self.vault / ".knowledgeos" / "remembering-policy.json"
        text = profile.read_text(encoding="utf-8")

        def as_file(folder):
            shutil.rmtree(folder, ignore_errors=True)
            folder.write_text("no folder", encoding="utf-8")

        def linked():
            other = Path(self._tmp.name) / "Self.md"
            other.write_text(text, encoding="utf-8")
            profile.unlink()
            profile.symlink_to(other)

        def broken_policy():
            policy.parent.mkdir(exist_ok=True)
            policy.write_text("{corrupt", encoding="utf-8")

        keep = Path(self._tmp.name) / "keep"
        shutil.copytree(self.vault, keep, symlinks=True)
        for name, spoil in (("private profile", lambda: profile.write_text(
                                text.replace("---\n", "---\nprivacy: private\n", 1), encoding="utf-8")),
                            ("linked profile", linked), ("inbox is a file", lambda: as_file(inbox)),
                            ("drafts is a file", lambda: as_file(drafts))):
            with self.subTest(name):
                spoil()
                code, screen = self.doctor()
                self.assertEqual(code, 1, screen)
                self.assertIn("[ERROR]", screen)
            shutil.rmtree(self.vault)
            shutil.copytree(keep, self.vault, symlinks=True)
        with self.subTest("the list of forgotten notes is broken"):
            broken_policy()
            (self.vault / "knowledge_index.db").unlink(missing_ok=True)
            search = self.call("memory_search", query="Self")
            self.assertEqual(self.doctor()[0], 1 if search.get("error") else 0)

    def test_a_chat_starts_with_memory_in_a_full_vault(self):
        from knowledgeos.autopilot import load_state, save_state
        from knowledgeos.memory import _context_bytes

        for unit in ("The otter swims in Goa on Tuesday. ", "हमारी बैठक हर मंगलवार को पुणे में होती है। ", "我们每周二在浦那开会讨论预算和计划。"):
            for number in range(40):
                (self.vault / f"Research/{number} {unit.strip()}.md").write_text(
                    f"---\ntitle: {number} {unit.strip()}\ntype: research\n---\n\n{unit * 300}{number}\n", encoding="utf-8")
            for limit in (5, 20):
                with self.subTest(unit=unit, limit=limit):
                    state = load_state(self.vault)  # a week of chats, so the report of the week is due
                    save_state(self.vault, {**state, "real_sessions": 9, "first_session_ts": time.time() - 9 * 86400})
                    start = self.call("memory_session_start", task_hint=unit * 30, limit=limit)
                    self.assertNotIn("error", start)
                    self.assertGreater(len(start["context"]["relevant"]["ranked"]), 2)
                    self.assertLessEqual(_context_bytes(start), 16 * 1024)
                    self.assertLess(len(json.dumps(start["drift_tick"])), 1000)

    def test_an_excerpt_uses_the_room_it_has_in_every_script(self):
        from knowledgeos.memory import _task_excerpt

        for text in ("これは日本語のテスト文章です。" * 100, "🚀" * 900, "The otter swims. " * 90, "हमारी बैठक पुणे में होती है। " * 60):
            for hint in ("nothing of it", text[:12]):
                with self.subTest(text=text[:10], hint=hint):
                    size = len(_task_excerpt(text, hint, 256)[0].encode("utf-8"))
                    self.assertLessEqual(size, 256)
                    self.assertGreater(size, 150)

    def test_the_lines_of_a_changed_profile_are_told_without_signs_that_nobody_sees(self):
        from knowledgeos.approved_profile import _cut

        self.assertEqual(_cut("- Never\x01\x02 ask.\x7f"), "- Never   ask. ")
        self.assertEqual(_cut("- नमस्ते 👩\u200d🚀"), "- नमस्ते 👩\u200d🚀")

    def test_a_chat_starts_with_memory_when_nothing_fits_in_a_few_bytes(self):
        """Signs of four bytes, a long profile that was changed by hand, one long note, a long question."""
        from knowledgeos.memory import _context_bytes

        profile = self.vault / "People/Self.md"
        text = profile.read_text(encoding="utf-8")
        for section in ("heuristics", "values", "mental_models", "anti_goals", "active_bets", "drift_log"):
            mark = f"<!-- kos:section={section} -->"
            text = text.replace(mark, mark + "\n" + "\n".join(f"- {n} {section} " + "🚀" * 195 for n in range(12)))
        profile.write_text(text, encoding="utf-8")
        (self.vault / "Inbox/JP.md").write_text("---\ntitle: " + "東" * 80 + "\n---\n東京サーバー " + "🚀" * 1300 + "\n", encoding="utf-8")
        start = self.call("memory_session_start", task_hint="東京サーバー " + "あ" * 200)
        self.assertNotIn("error", start["context"])
        self.assertIn("東京サーバー", start["context"]["relevant"]["ranked"][0]["excerpt"])
        self.assertTrue(start["context"]["self"]["changed_outside_approval"]["not_approved"])
        self.assertLessEqual(_context_bytes(start), 16 * 1024)

    @unittest.skipIf(os.name == "nt" or not hasattr(os, "geteuid") or os.geteuid() == 0, "needs a folder without the right to write")
    def test_a_chat_starts_with_memory_in_a_vault_that_is_read_only(self):
        saved = self.call("memory_capture", content="The heron stands in the pond.")["path"]
        everything = [self.vault, *self.vault.rglob("*")]
        for indexed, used in ((True, True), (False, True), (False, False)):
            if not indexed:
                (self.vault / "knowledge_index.db").unlink(missing_ok=True)
            if not used:  # a vault that came from a backup or by git, without the hidden folder
                shutil.rmtree(self.vault / ".knowledgeos")
            for path in everything:
                if path.exists():
                    path.chmod(0o555 if path.is_dir() else 0o444)
            try:
                with self.subTest(indexed=indexed, used=used):
                    start = self.call("memory_session_start", task_hint="Where is the heron?")
                    self.assertNotIn("error", start)
                    self.assertTrue(start["context"]["self"]["sections"])
                    self.assertIn("nothing", start["not_saved"])
                    if indexed:
                        self.assertEqual([row["path"] for row in start["context"]["relevant"]["ranked"]], [saved])
                    self.assertTrue(self.call("memory_session_end", session_id=start["session_id"], summary="We spoke.").get("error"))
            finally:
                for path in everything:
                    if path.exists():
                        path.chmod(0o755 if path.is_dir() else 0o644)

    def test_a_chat_starts_with_memory_on_a_full_disk(self):
        saved = self.call("memory_capture", content="The heron stands in the pond.")["path"]
        self.call("memory_search", query="heron")
        with mock.patch("knowledgeos.textio.atomic_write", side_effect=OSError(28, "No space left on device")):
            start = self.call("memory_session_start", task_hint="Where is the heron?")
        self.assertNotIn("error", start)
        self.assertEqual([row["path"] for row in start["context"]["relevant"]["ranked"]], [saved])
        self.assertIn("nothing", start["not_saved"])

    @unittest.skipIf(os.name == "nt", "needs a limit for the size of a file")
    def test_a_disk_that_takes_no_byte_leaves_the_index_and_the_answers(self):
        """The operating system refuses each write. A stand-in for one function of ours did not find this."""
        import resource

        saved = self.call("memory_capture", content="The heron stands in the pond.")["path"]
        index = self.vault / "knowledge_index.db"
        limits = resource.getrlimit(resource.RLIMIT_FSIZE)
        room = index.stat().st_size // 2
        for case, size in (("the same notes", 1), ("a new note", 1), ("a new note", room), ("no list of files", room), ("a broken index", 1),
                           ("no index", 1), ("no index", room)):
            self.call("memory_search", query="heron")
            crane = self.vault / "Inbox" / "crane.md"
            crane.unlink(missing_ok=True)
            for aside in self.vault.glob("knowledge_index.db.corrupt-*"):  # the broken one, when the disk had room again
                aside.unlink()
            if case == "a new note":
                crane.write_text("The crane is new.\n", encoding="utf-8")
            elif case == "no list of files":  # the whole index would be built again
                (self.vault / ".knowledgeos" / "index-manifest.json").unlink()
            elif case == "no index":
                index.unlink()
            elif case == "a broken index":
                for side in ("-wal", "-shm"):
                    Path(str(index) + side).unlink(missing_ok=True)
                index.write_bytes(b"broken")
            before = index.read_bytes() if index.exists() else None
            resource.setrlimit(resource.RLIMIT_FSIZE, (size, limits[1]))
            try:
                start = self.call("memory_session_start", task_hint="Where is the heron?")
                found = self.call("memory_search", query="heron")
                new = self.call("memory_search", query="crane")
                kept = self.call("memory_capture", content="One more line. " * 9000)
                code, told = self.doctor()
            finally:
                resource.setrlimit(resource.RLIMIT_FSIZE, limits)
            with self.subTest(case=case, size=size):
                self.assertNotIn("error", start)
                self.assertTrue(start["context"]["self"]["sections"])
                if size == 1:
                    self.assertIn("nothing", start["not_saved"])
                self.assertFalse(kept.get("ok"), kept)
                self.assertEqual(list(self.vault.glob("knowledge_index.db.corrupt-*")), [])
                self.assertEqual(index.read_bytes() if index.exists() else None, before)
                self.assertEqual([row["path"] for row in start["context"]["relevant"]["ranked"]], [saved])
                self.assertEqual([row["path"] for row in found["ranked"]], [saved])
                self.assertEqual([row["path"] for row in new["ranked"]], ["Inbox/crane.md"] if case == "a new note" else [])
                self.assertNotIn("incomplete", new.get("index_frozen_note", ""))
                self.assertNotIn("quarantined", told)
                self.assertNotIn("will rebuild", told)
                self.assertNotIn("move it aside", told)
        # The disk has room again. A save answers from the disk at once, and not from what was held in memory.
        crane.write_text("The crane is new.\n", encoding="utf-8")
        resource.setrlimit(resource.RLIMIT_FSIZE, (1, limits[1]))
        try:
            self.call("memory_search", query="crane")
        finally:
            resource.setrlimit(resource.RLIMIT_FSIZE, limits)
        first = self.call("memory_capture", title="Port of the lab server", content="The lab server listens on port 8080.")
        second = self.call("memory_capture", title="Lab server port", content="The lab server listens on port 9090.")
        self.assertIn(first["path"], json.dumps(second.get("same_topic")), second)
        self.assertEqual([row["path"] for row in self.call("memory_search", query="crane")["ranked"]], ["Inbox/crane.md"])
        self.assertEqual(self.api()._check_index().get("blocked"), None)

    @unittest.skipIf(os.name == "nt" or not hasattr(os, "geteuid") or os.geteuid() == 0, "needs a folder without the right to write")
    def test_what_a_program_that_crashed_left_beside_the_index_is_still_found(self):
        """The newest rows stand in a second file until the last program closes the index."""
        import sys

        self.call("memory_capture", content="The heron stands in the pond.")
        self.call("memory_search", query="heron")
        write = ("import os, sqlite3, sys; from pathlib import Path; from knowledgeos.memory import MemoryAPI, dispatch\n"
                 "vault = Path(sys.argv[1]); held = sqlite3.connect(vault / 'knowledge_index.db'); held.execute('SELECT count(*) FROM notes').fetchone()\n"
                 "(vault / 'Inbox' / 'crane.md').write_text('The crane is new.\\n'); dispatch(MemoryAPI(vault), 'memory_search', {'query': 'crane'}); os._exit(0)")
        subprocess.run([sys.executable, "-c", write, str(self.vault)], cwd=ROOT, check=True, timeout=60)
        self.assertGreater((self.vault / "knowledge_index.db-wal").stat().st_size, 0)
        self.vault.chmod(0o555)
        try:
            found = self.call("memory_search", query="crane")
        finally:
            self.vault.chmod(0o755)
        self.assertEqual([row["path"] for row in found["ranked"]], ["Inbox/crane.md"])

    def test_an_import_says_that_the_index_could_not_be_written_and_the_fact_is_found(self):
        from knowledgeos.__main__ import main

        source = self.vault.parent / "facts.md"
        source.write_text("- My favourite fruit is tangerine.\n", encoding="utf-8")
        lock = self.vault / ".knowledgeos" / "index-rebuild.lock"
        lock.unlink(missing_ok=True)
        lock.mkdir()
        told, problems = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(told), contextlib.redirect_stderr(problems):
            self.assertEqual(main(["import", str(source), "--vault", str(self.vault)]), 0)
        self.assertIn("Imported 1", told.getvalue())
        self.assertIn("the search index could not be written", problems.getvalue())
        self.assertEqual(len(self.call("memory_search", query="tangerine")["ranked"]), 1)

    def test_the_command_line_shows_examples_that_can_be_copied(self):
        import shlex

        from knowledgeos.__main__ import main

        told = io.StringIO()
        with contextlib.redirect_stdout(told):
            main(["memory", "list"])
        examples = [shlex.split(line) for line in told.getvalue().splitlines() if line.startswith("  twinaatma memory")]
        self.assertEqual(len(examples), 3)
        for words in examples:
            self.assertIsInstance(json.loads(words[words.index("--args") + 1] if "--args" in words else "{}"), dict)

    def test_the_side_files_of_a_mac_are_no_notes(self):
        # On a USB stick macOS keeps the attributes of `x.md` in `._x.md`. That is no text of the person.
        from knowledgeos.importer import import_path

        self.assertTrue(self.call("memory_propose_self_update", section="heuristics", proposed_markdown="* Be brief",
                                  summary="s", rationale="r", mode="append")["ok"])
        files = [*self.vault.rglob("*.md"), self.vault / "gone.md"]
        for path in files:
            path.with_name(f"._{path.name}").write_bytes(b"\0\5\x16\7\0\2\0\0Mac OS X        \0\2\xff\xfe")
        _, screen = self.doctor()
        self.assertNotIn("._", screen)
        self.assertIn("No note is left out of memory", screen)
        self.assertNotIn("._", json.dumps(self.call("memory_ops_status")) + json.dumps(self.call("memory_list_self_proposals")))
        folder = self.vault.parent / "stick"
        folder.mkdir()
        (folder / "facts.md").write_text("- The heron stands in Pune.\n", encoding="utf-8")
        shutil.copy(self.vault / "._gone.md", folder / "._facts.md")
        self.assertNotIn("._facts", str(import_path(MemoryAPI(self.vault), folder, dry_run=True)))
        # A text that somebody gave such a name is a note like any other.
        (self.vault / "Inbox/._otter.md").write_text("# Otter\n\nThe otter swims in Goa.\n", encoding="utf-8")
        shutil.copy(self.vault / "People/Self.md", self.vault / "People/Self 2.md")  # what iCloud makes of a conflict
        self.assertRegex(self.doctor()[1], r"People/Self 2\.md")
        self.assertIn("Inbox/._otter.md", [row["path"] for row in self.call("memory_search", query="otter Goa")["ranked"]])

    def test_doctor_names_a_linked_folder(self):
        other = Path(self._tmp.name) / "elsewhere"
        other.mkdir()
        (other / "note.md").write_text("# N\n\nThe crane is grey.\n", encoding="utf-8")
        with self.directory_link(self.vault / "Projects" / "linked", other):
            self.assertIn("Projects/linked", self.doctor()[1])


if __name__ == "__main__":
    unittest.main()
