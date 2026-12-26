"""The commands a person is told to run work from any folder, as a new terminal opens one."""
from __future__ import annotations

import json
import os
import subprocess
import sys
import unittest
from pathlib import Path
from unittest import mock

from support import ROOT, TempVaultCase
from test_import_command import CommandCase

from knowledgeos.init_vault import init_vault


class ANewTerminal(CommandCase):
    def setUp(self) -> None:
        super().setUp()
        self.elsewhere = self.root / "home"
        self.elsewhere.mkdir()
        here = os.getcwd()
        os.chdir(self.elsewhere)
        self.addCleanup(os.chdir, here)
        environment = dict(os.environ)
        self.addCleanup(lambda: (os.environ.clear(), os.environ.update(environment)))
        os.environ.pop("KNOWLEDGEOS_VAULT", None)

    def draft(self) -> str:
        return self.api().propose_self_update(
            "Short answers", "heuristics", "* Keep answers short.", "Said so.", "append")["proposal_path"]

    def test_a_waiting_change_is_shown_from_the_home_folder(self):
        draft = self.draft()
        code, out, _err, _ = self.run_cli("self", "pending")
        self.assertEqual(code, 0)
        self.assertIn(draft, out)
        code, out, err, prompts = self.run_cli("self", "review", answers=["y"])
        self.assertEqual(code, 0, out)
        self.assertEqual(len(prompts), 1, out)
        self.assertIn("Keep answers short.", self.self_text())
        self.assertIn(str(self.vault), err, "the person is not told which vault was used")

    def test_no_command_turns_a_folder_into_a_vault(self):
        os.environ["KNOWLEDGEOS_STATE_DIR"] = str(self.root / "another-computer")
        for argv in (["self", "pending"], ["self", "review"], ["self", "summary"], ["self", "approve", "x.md"],
                     ["breathe"], ["ids", "assign"], ["validate"], ["setup-host", "--host", "codex", "--print"],
                     ["setup-host", "--host", "codex", "--global", "--print"]):
            with self.subTest(argv=argv):
                code, out, err, _ = self.run_cli(*argv)
                self.assertNotEqual(code, 0, out)
                self.assertIn("not a TwinAatma vault", err)
                self.assertEqual(list(self.elsewhere.iterdir()), [])

    def test_two_vaults_are_named_and_neither_is_chosen(self):
        second = self.root / "second"
        init_vault(second)
        self.draft()
        code, _out, err, _ = self.run_cli("self", "pending")
        self.assertNotEqual(code, 0)
        for path in (self.vault, second):
            self.assertIn(str(path), err)
        self.assertIn("--vault", err)
        code, out, _err, _ = self.run_cli("self", "pending", "--vault", str(self.vault))
        self.assertEqual(code, 0)
        self.assertIn("People/Self-Proposals/", out)

    def test_a_vault_that_was_named_is_never_replaced_by_another(self):
        self.draft()
        missing = str(self.root / "unplugged-disk")
        for folder in (self.elsewhere, self.vault):
            os.chdir(folder)
            for how in ("option", "environment"):
                with self.subTest(folder=folder.name, how=how):
                    os.environ["KNOWLEDGEOS_VAULT"] = missing if how == "environment" else ""
                    code, _out, err, _ = self.run_cli(
                        "self", "pending", *(["--vault", missing] if how == "option" else []))
                    self.assertNotEqual(code, 0)
                    self.assertIn("unplugged-disk", err)


    def test_doctor_does_not_check_another_vault_in_its_place(self):
        missing = str(self.root / "unplugged-disk")
        os.chdir(self.vault)
        for how in ("option", "environment"):
            with self.subTest(how=how):
                os.environ["KNOWLEDGEOS_VAULT"] = missing if how == "environment" else ""
                code, out, err, _ = self.run_cli("doctor", *(["--vault", missing] if how == "option" else []))
                self.assertEqual(code, 1, out)
                self.assertIn("unplugged-disk", err)
                self.assertNotIn(str(self.vault), out)

    def test_doctor_names_the_vaults_when_there_are_several(self):
        second = self.root / "second"
        init_vault(second)
        self.draft()
        code, _out, err, _ = self.run_cli("doctor")
        self.assertEqual(code, 1)
        for path in (self.vault, second):
            self.assertIn(f"--vault {path}", err)

    def test_after_a_move_the_same_setup_command_is_enough(self):
        """The person ran it as the reference says, and the next command still named the old place."""
        self.draft()
        moved = self.root / "moved"
        self.vault.rename(moved)
        self.vault = moved
        state = os.environ["KNOWLEDGEOS_STATE_DIR"]
        for argv in (["--host", "codex", "--global"], ["--host", "cursor", "--write"]):
            with self.subTest(argv=argv):
                bindings = Path(state) / "vault-bindings.json"
                before = bindings.read_bytes()
                with mock.patch("knowledgeos.host_setup.install_user", return_value=(True, "Registered.")):
                    code, out, err, _ = self.run_cli("setup-host", "--vault", str(moved), *argv)
                self.assertEqual(code, 0, err)
                code, out, err, _ = self.run_cli("self", "pending")
                self.assertEqual(code, 0, err)
                self.assertIn("People/Self-Proposals/", out)
                bindings.write_bytes(before)


class BelowALinkedFolder(CommandCase):
    """`/tmp` and `/var` are links on a Mac, `~/Dropbox` is one, and some home folders are."""

    def test_setup_and_memory_work_when_a_folder_above_is_a_link(self):
        (self.root / "disk").mkdir()
        linked = self.root / "linked"
        with self.directory_link(linked, self.root / "disk"):
            os.environ["KNOWLEDGEOS_STATE_DIR"] = str(linked / "state")
            vault = str(linked / "vault")
            for argv in (["init", vault, "--name", "New Person"],
                         ["setup-host", "--host", "cursor", "--vault", vault, "--write"],
                         ["setup-host", "--host", "codex", "--vault", vault, "--global", "--print"],
                         ["setup-host", "--host", "codex", "--vault", vault, "--out", str(linked / "codex.toml")],
                         ["memory", "memory_capture", "--content", "Billing runs on Postgres.", "--vault", vault],
                         ["self", "pending", "--vault", vault]):
                with self.subTest(argv=argv):
                    code, out, err, _ = self.run_cli(*argv)
                    self.assertEqual(code, 0, out + err)
            identity = json.loads((linked / "vault" / ".knowledgeos-vault.json").read_text(encoding="utf-8"))["vault_id"]
            call = {"jsonrpc": "2.0", "id": 1, "method": "tools/call",
                    "params": {"name": "memory_search", "arguments": {"query": "what runs billing"}}}
            done = subprocess.run(
                [sys.executable, "-B", "-m", "knowledgeos", "mcp", "--host-vault-id", identity, "--vault", vault],
                input=json.dumps(call) + "\n", capture_output=True, text=True, timeout=60,
                cwd=self.root, env={**os.environ, "PYTHONPATH": str(ROOT)})
            self.assertIn("Billing runs on Postgres", done.stdout, done.stderr)

    def test_init_from_python_accepts_the_same_folder(self):
        (self.root / "disk").mkdir()
        linked = self.root / "linked"
        with self.directory_link(linked, self.root / "disk"):
            self.assertTrue(init_vault(linked / "vault")["ok"])


class AVaultThatMoved(TempVaultCase):
    def test_the_server_says_so_and_starts_no_second_memory(self):
        gone = self.root / "old-place"
        calls = [("memory_session_start", {"task_hint": "plan my week"}),
                 ("memory_capture", {"content": "I drink tea in the morning."}),
                 ("memory_search", {"query": "tea"})]
        lines = [json.dumps({"jsonrpc": "2.0", "id": i, "method": "tools/call",
                             "params": {"name": name, "arguments": arguments}})
                 for i, (name, arguments) in enumerate(calls)]
        away = self.root / "project"
        away.mkdir()
        done = subprocess.run([sys.executable, "-B", "-m", "knowledgeos", "mcp", "--vault", str(gone)],
                              input="\n".join(lines) + "\n", capture_output=True, text=True, timeout=60,
                              cwd=away, env={**os.environ, "PYTHONPATH": str(ROOT)})
        replies = [json.loads(line)["result"] for line in done.stdout.splitlines()]
        self.assertEqual(len(replies), len(calls), done.stderr)
        for reply in replies:
            self.assertTrue(reply["isError"], reply)
            self.assertIn("not a TwinAatma vault", reply["content"][0]["text"])
        self.assertFalse(gone.exists(), "a second, empty memory was started at the old place")

    def test_the_server_and_the_hooks_do_not_use_the_vault_they_are_started_in(self):
        gone = str(self.root / "old-place")
        self.api().session_start(task_hint="plan", session_id="s1")
        state = self.vault / ".knowledgeos/autopilot.json"
        before = state.read_bytes()
        call = {"jsonrpc": "2.0", "id": 1, "method": "tools/call",
                "params": {"name": "memory_capture", "arguments": {"content": "Meant for the other vault."}}}
        event = {"hook_event_name": "SessionStart", "memory_session_id": "s1"}
        for how in ("option", "environment"):
            for argv, said in ((["mcp"], call), (["hook", "twin_session_start"], event), (["hook", "twin_session_end"], event)):
                with self.subTest(argv=argv, how=how):
                    done = subprocess.run(
                        [sys.executable, "-B", "-m", "knowledgeos", *argv, *(["--vault", gone] if how == "option" else [])],
                        input=json.dumps(said) + "\n", capture_output=True, text=True, timeout=60, cwd=self.vault,
                        env={**os.environ, "PYTHONPATH": str(ROOT), "KNOWLEDGEOS_VAULT": gone if how == "environment" else ""})
                    if argv == ["mcp"]:
                        self.assertIn("not a TwinAatma vault", done.stdout, done.stderr)
                    else:
                        self.assertEqual(done.stdout.strip(), "{}", done.stderr)
                    self.assertEqual(state.read_bytes(), before)
        self.assertNotIn("Meant for the other vault", "".join(
            path.read_text(encoding="utf-8") for path in (self.vault / "Inbox").glob("*.md")))

    def test_the_commands_that_init_wrote_for_cursor_do_nothing_after_a_move(self):
        config = json.loads((self.vault / ".cursor/hooks.json").read_text(encoding="utf-8"))
        commands = [entry["command"] for group in config["hooks"].values() for entry in group]
        self.assertEqual(len(commands), 2, config)
        moved = self.root / "moved"
        self.vault.rename(moved)
        for command in commands:
            with self.subTest(command=command):
                self.assertIn(str(self.vault), command)
                done = subprocess.run(command, shell=True, input='{"memory_session_id": "s1"}', capture_output=True,
                                      text=True, timeout=60, cwd=moved)
                self.assertEqual((done.returncode, done.stdout.strip()), (0, "{}"), done.stderr)
        self.vault = moved

    def test_no_hook_starts_a_second_memory(self):
        gone = self.root / "old-place"
        for hook in ("claude-code", "twin_session_start", "twin_session_end"):
            with self.subTest(hook=hook):
                done = subprocess.run(
                    [sys.executable, "-B", "-m", "knowledgeos", "hook", hook, "--vault", str(gone)],
                    input=json.dumps({"hook_event_name": "SessionStart", "memory_session_id": "s1"}),
                    capture_output=True, text=True, timeout=60, cwd=self.root,
                    env={**os.environ, "PYTHONPATH": str(ROOT), "KNOWLEDGEOS_STATE_DIR": str(self.root / "new-computer")})
                self.assertEqual(done.returncode, 0, done.stderr)
                self.assertFalse(gone.exists())
                self.assertFalse((self.root / "new-computer").exists(), "it opened some other folder as a vault")


if __name__ == "__main__":
    unittest.main()
