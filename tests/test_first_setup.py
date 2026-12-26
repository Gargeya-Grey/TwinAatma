"""What a person reads and does on the first day: make a vault, connect it, undo it."""
from __future__ import annotations

import contextlib
import io
import json
import re
import subprocess
import unittest
from pathlib import Path
from unittest import mock

from support import TempVaultCase
from test_import_command import CommandCase

from knowledgeos import host_setup, importer

INSTALLED = ("/tools/twinaatma", [], {})


class Screen(io.StringIO):
    def isatty(self) -> bool:
        return True


class MakeAVault(CommandCase):
    def init(self, *argv: str) -> tuple[int, str, str]:
        """The command as a person runs it in a terminal."""
        from knowledgeos.__main__ import main

        screen, err = Screen(), io.StringIO()
        with contextlib.redirect_stdout(screen), contextlib.redirect_stderr(err):
            code = main(["init", *argv])
        return code, screen.getvalue(), err.getvalue()

    def test_a_person_reads_where_the_vault_is_and_the_next_command(self):
        new = self.root / "brain"
        code, screen, err = self.init(str(new), "--name", "Asha")
        self.assertEqual(code, 0, err)
        self.assertLess(len(screen.splitlines()), 20, screen)
        self.assertIn(str(new), screen)
        self.assertNotIn('"created_files"', screen)
        for words in ("--host claude-code --global", "--host codex --global", "Cursor"):
            self.assertIn(words, screen)
        self.assertIn("twinaatma import", screen)

    def test_with_two_vaults_the_next_command_names_the_new_one(self):
        first = self.root / "one"
        self.init(str(first))
        _code, screen, _err = self.init(str(self.root / "two words"))
        command = next(line for line in screen.splitlines() if "--host claude-code" in line)
        self.assertIn("two words", command)
        self.assertRegex(command, r"""--vault ['"]""")

    def test_a_program_still_gets_json(self):
        code, out, _err, _ = self.run_cli("init", str(self.root / "piped"))
        self.assertEqual(code, 0)
        self.assertTrue(json.loads(out)["ok"])
        code, screen, _err = self.init(str(self.root / "asked"), "--json")
        self.assertEqual(code, 0)
        self.assertTrue(json.loads(screen)["ok"])

    def test_a_dry_run_says_that_nothing_was_written(self):
        code, screen, _err = self.init(str(self.root / "later"), "--dry-run")
        self.assertEqual(code, 0)
        self.assertIn("Nothing was written", screen)
        self.assertFalse((self.root / "later").exists())

    def test_a_folder_with_notes_is_explained_and_then_kept_as_it_was(self):
        notes = self.root / "obsidian"
        (notes / "Trips").mkdir(parents=True)
        mine = {"README.md": "# My notes\n", "Trips/Lyon.md": "# Lyon\n\nThe hotel was by the river.\n"}
        for name, text in mine.items():
            (notes / name).write_text(text, encoding="utf-8")
        code, _screen, err = self.init(str(notes))
        self.assertEqual(code, 1)
        self.assertIn("--force", err)
        self.assertIn("--dry-run", err)
        self.assertIn("never changed", err)
        code, screen, err = self.init(str(notes), "--force")
        self.assertEqual(code, 0, err)
        self.assertEqual({name: (notes / name).read_text(encoding="utf-8") for name in mine}, mine)
        self.assertIn("\n  README.md", screen, "the person is not told about the second README")
        self.assertTrue((notes / "README.new.md").is_file())
        found = self.run_cli("memory", "memory_search", "--vault", str(notes), "--query", "hotel in Lyon")[1]
        self.assertIn("Trips/Lyon.md", found)

    def test_a_new_vault_holds_no_file_of_the_toolkit_itself(self):
        self.assertFalse((self.vault / "LICENSE").exists(), "the notes of a person are not under a software licence")
        self.assertFalse((self.vault / "mcp.cursor.json").exists())

    def test_the_metadata_of_every_starter_note_is_plain_yaml(self):
        """`key: words: more words` is a mapping inside a mapping, and Obsidian shows an error."""
        for path in self.vault.rglob("*.md"):
            text = path.read_text(encoding="utf-8")
            for line in text.split("\n---\n")[0].splitlines() if text.startswith("---\n") else ():
                value = re.match(r"^[\w-]+:\s+([^'\"\[{#].*)$", line)
                if value:
                    self.assertNotIn(": ", value[1], f"{path.relative_to(self.vault)}: {line}")


class Host:
    """Stands in for `claude` or `codex`. It holds one registration, as the real one does."""

    def __init__(self, registered: bool = False, accepts: bool = True) -> None:
        self.registered, self.accepts, self.calls = registered, accepts, []

    def __call__(self, argv, **_kwargs):
        verb = argv[2]
        self.calls.append(verb)
        if verb == "add" and self.registered:
            return subprocess.CompletedProcess(argv, 1, "", "MCP server knowledgeos already exists in user config")
        if verb == "add" and not self.accepts:
            return subprocess.CompletedProcess(argv, 1, "", "no space left")
        if verb == "remove" and not self.registered:
            return subprocess.CompletedProcess(argv, 1, "", 'No MCP server named "knowledgeos" in user scope')
        self.registered = verb == "add"
        return subprocess.CompletedProcess(argv, 0, "done", "")


class ConnectAndUndo(TempVaultCase):
    def setUp(self) -> None:
        super().setUp()
        self.settings = self.root / "claude-home" / "settings.json"
        for patch in (mock.patch.object(host_setup, "_binary_command", return_value=INSTALLED),
                      mock.patch.dict("os.environ", {"CLAUDE_CONFIG_DIR": str(self.settings.parent)}),
                      # On Windows only an .exe is started; a script wrapper gets a line to run by hand.
                      mock.patch("knowledgeos.safe_exec.resolve_executable", return_value="/hosts/program.exe")):
            patch.start()
            self.addCleanup(patch.stop)

    def setup_host(self, host: Host, *argv: str) -> tuple[int, str]:
        said = io.StringIO()
        with mock.patch("subprocess.run", host), contextlib.redirect_stdout(said), contextlib.redirect_stderr(said):
            code = host_setup.main(["--global", *argv])
        return code, said.getvalue()

    def test_a_second_run_takes_the_place_of_the_first(self):
        """After the vault moved, the person runs the same command again."""
        host = Host(registered=True)
        code, said = self.setup_host(host, "--host", "claude-code", "--vault", str(self.vault))
        self.assertEqual(code, 0, said)
        self.assertEqual(host.calls, ["add", "remove", "add"])
        self.assertIn("in place of", said)
        hooks = json.loads(self.settings.read_text(encoding="utf-8"))["hooks"]
        for event in ("SessionStart", "UserPromptSubmit"):
            self.assertIn(str(self.vault), hooks[event][0]["hooks"][0]["args"])

    def test_when_the_new_registration_fails_the_person_gets_the_line(self):
        host = Host(registered=True, accepts=False)
        code, said = self.setup_host(host, "--host", "claude-code", "--vault", str(self.vault))
        self.assertEqual(code, 1)
        self.assertIn("no space left", said)
        self.assertIn("claude mcp add", said)

    def test_one_line_undoes_the_setup_and_keeps_everything_else(self):
        self.settings.parent.mkdir(parents=True)
        theirs = {"type": "command", "command": "my-linter"}
        before = {"model": "opus", "hooks": {"PreToolUse": [{"hooks": [theirs]}], "SessionStart": [{"hooks": [theirs]}]}}
        self.settings.write_text(json.dumps(before), encoding="utf-8")
        host = Host()
        self.assertEqual(self.setup_host(host, "--host", "claude-code", "--vault", str(self.vault))[0], 0)
        self.assertNotEqual(json.loads(self.settings.read_text(encoding="utf-8")), before)
        code, said = self.setup_host(host, "--host", "claude-code", "--remove")
        self.assertEqual(code, 0, said)
        self.assertFalse(host.registered)
        self.assertEqual(json.loads(self.settings.read_text(encoding="utf-8")), before)
        self.assertIn("Your notes are unchanged", said)

    def test_undo_leaves_no_empty_hooks_behind(self):
        host = Host()
        self.setup_host(host, "--host", "claude-code", "--vault", str(self.vault))
        self.setup_host(host, "--host", "claude-code", "--remove")
        self.assertEqual(json.loads(self.settings.read_text(encoding="utf-8")), {})

    def test_undo_works_when_the_vault_is_gone_and_when_nothing_is_connected(self):
        import os

        host = Host()
        with mock.patch.dict(os.environ, {"KNOWLEDGEOS_VAULT": str(self.root / "gone")}):
            code, said = self.setup_host(host, "--host", "codex", "--remove")
            self.assertEqual(code, 0, said)
            self.assertIn("No MCP server named", said)
            self.assertEqual(self.setup_host(host, "--host", "claude-code", "--remove")[0], 0)
        self.assertFalse(self.settings.exists())

    def test_undo_can_be_shown_first(self):
        host = Host(registered=True)
        code, said = self.setup_host(host, "--host", "claude-code", "--remove", "--print")
        self.assertEqual((code, host.calls), (0, []))
        self.assertIn("claude mcp remove knowledgeos --scope user", said)
        self.assertIn(str(self.settings), said)


class WhichLinesAreRules(unittest.TestCase):
    RULES = ("Prefers short answers with one example.", "Always wants code in Python.", "Never deploys on a Friday.",
             "User prefers Postgres over MongoDB.", "The user dislikes long introductions.", "I hate emojis in commit messages.",
             "Asha Rao prefers tea over coffee.", "Don't use semicolons in TypeScript.", "Do not summarise what I said.",
             "Use metric units in recipes.", "Keep replies under ten lines.", "No bullet lists in emails.",
             "I always want the short version first.", "They never schedule calls before ten.")
    FACTS = ("Works as an engineer who should finish the ledger in March.", "The wifi password is in no shared document.",
             "Moved to Pune to write a book about trains.", "Daughter Mira likes dinosaurs and must take the bus.",
             "The team wants to use Kafka next year.", "Billing runs on Postgres rather than on MySQL.",
             "Flight to Lyon leaves at nine, never found a hotel.", "I use a Mac with an external keyboard.")

    def test_a_rule_says_so_at_its_start(self):
        for expected, lines in ((True, self.RULES), (False, self.FACTS)):
            for line in lines:
                with self.subTest(line=line):
                    (item,) = importer.split_items(f"- {line}\n")
                    self.assertEqual(bool(importer._rule_line(item)), expected)


if __name__ == "__main__":
    unittest.main()
