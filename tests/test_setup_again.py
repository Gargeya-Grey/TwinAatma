"""Setup that runs again on a later day, after an upgrade, on a USB stick, or twice at once."""
from __future__ import annotations

import datetime
import hashlib
import json
import os
import shutil
import subprocess
import sys
import time
import unittest
from pathlib import Path
from unittest import mock

from support import ROOT, TempVaultCase

from knowledgeos import gate, init_vault as setup
from knowledgeos.mcp_server import dispatch
from knowledgeos.memory import MemoryAPI


class SetupAgain(TempVaultCase):
    def setUp(self):
        super().setUp()
        self.vault = Path(self._tmp.name) / "again"

    def init(self, number: int, name: str = "Asha", **options):
        with mock.patch.object(setup, "datetime", mock.MagicMock(wraps=datetime)) as clock:
            class Day(datetime.date):
                @classmethod
                def today(cls):
                    return cls(2026, 12, number)
            clock.date = Day
            return setup.init_vault(self.vault, source_root=options.pop("source", ROOT), owner_name=name, **options)

    def copies(self):
        return sorted(path.relative_to(self.vault).as_posix() for path in self.vault.rglob("*.new.*"))

    def test_a_later_day_changes_nothing(self):
        self.init(1)
        path = self.vault / ".knowledgeos-vault.json"
        path.write_text(json.dumps({**json.loads(path.read_text(encoding="utf-8")), "mine": 1}, indent=2) + "\n",
                        encoding="utf-8")
        marker = path.read_bytes()
        profile = self.vault / "People" / "Self.md"
        profile.write_text(profile.read_text(encoding="utf-8").replace(
            "Unknown. No owner-confirmed heuristics recorded yet.", "* Say the hard thing first"), encoding="utf-8")
        for number, name in ((2, "Asha"), (3, "Self"), (4, "Asha")):
            again = self.init(number, name)
            self.assertTrue(again["ok"], again["post_init"])
            self.assertEqual((again["conflicts"], self.copies()), ([], []))
        self.assertEqual(path.read_bytes(), marker)
        self.assertIn("Say the hard thing first", profile.read_text(encoding="utf-8"))

    def test_with_force_the_date_alone_is_no_difference(self):
        self.init(1)
        self.assertEqual(self.init(2, force=True)["conflicts"], [])
        self.assertEqual(self.init(3, "Ravi", force=True)["conflicts"], ["People/Self.md", "README.md"])
        self.assertTrue(self.init(4, "Ravi", force=True)["ok"])

    def test_a_new_vault_does_not_take_the_list_of_a_deleted_one_by_moving(self):
        """The deleted vault stood in both places once. What it forgot is its own."""
        def call(tool, **arguments):
            return dispatch(MemoryAPI(self.vault), tool, arguments)

        def save():
            return call("memory_capture", content="I live in Pune.")

        here, there = self.vault, Path(self._tmp.name) / "elsewhere"
        self.init(1)
        made = save()["path"]
        digest = hashlib.sha256((here / made).read_bytes()).hexdigest()
        self.assertTrue(call("memory_forget", path_or_id=made, expected_sha256=digest)["ok"])
        for step in (lambda: here.rename(there), lambda: there.rename(here)):
            step()
            self.vault = there if there.exists() else here
            self.assertFalse(save()["ok"])
        shutil.rmtree(here)
        self.init(2)
        self.assertTrue(save()["ok"])
        here.rename(there)
        self.vault = there
        self.assertEqual(len(call("memory_search", query="Pune")["ranked"]), 1)
        self.assertIsNone(gate.vault_marker_mismatch(there))

    def test_a_missing_starter_file_comes_back(self):
        self.init(1)
        (self.vault / "MOCs" / "_MOC_Active.md").unlink()
        self.assertIn("MOCs/_MOC_Active.md", self.init(2)["created_files"])

    def toolkit(self, version: str) -> Path:
        source = Path(self._tmp.name) / f"toolkit-{version}"
        (source / "Templates").mkdir(parents=True)
        (source / "Templates" / "decision.md").write_text(f"# A decision, version {version}\n", encoding="utf-8")
        return source

    def test_each_upgrade_offers_its_own_version_of_a_changed_file(self):
        self.init(1, source=self.toolkit("one"))
        mine = self.vault / "Templates" / "decision.md"
        mine.write_text("# How I decide\n", encoding="utf-8")
        beside = self.vault / "Templates" / "decision.new.md"
        for version in ("two", "three"):
            again = self.init(2, source=self.toolkit(version))
            self.assertEqual(again["conflicts"], ["Templates/decision.md"])
            self.assertIn(version, beside.read_text(encoding="utf-8"))
        self.assertEqual(mine.read_text(encoding="utf-8"), "# How I decide\n")
        beside.write_text("# I wrote here too\n", encoding="utf-8")
        with self.assertRaisesRegex(FileExistsError, "decision.new.md"):
            self.init(3, source=self.toolkit("four"))
        self.assertEqual(beside.read_text(encoding="utf-8"), "# I wrote here too\n")


class ADiskWithoutLinks(unittest.TestCase):
    """exFAT and FAT32: a file gets another number with its first bytes, and hard links do not exist."""

    def setUp(self):
        import tempfile

        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name)

    def as_on_a_stick(self):
        from knowledgeos import textio

        def no_link(*_args, **_options):
            raise OSError(45, "Operation not supported")

        real = os.fstat

        def number_of_an_empty_file(descriptor):
            info = real(descriptor)
            return info if info.st_size else os.stat_result((info.st_mode, 2 ** 64 - 3, *tuple(info)[2:10]))

        return mock.patch.multiple(textio.os, link=no_link, fstat=number_of_an_empty_file)

    def test_files_are_written_and_a_file_that_is_there_stays(self):
        from knowledgeos.textio import atomic_create_bytes, atomic_write_bytes

        path = self.folder / "note.md"
        with self.as_on_a_stick():
            atomic_create_bytes(path, b"first")
            with self.assertRaises(FileExistsError):
                atomic_create_bytes(path, b"second")
            self.assertEqual(path.read_bytes(), b"first")
            atomic_write_bytes(path, b"third")
        self.assertEqual(path.read_bytes(), b"third")
        self.assertEqual([p.name for p in self.folder.iterdir()], ["note.md"])

    def test_a_failed_write_leaves_no_empty_file(self):
        from knowledgeos import textio

        with self.as_on_a_stick(), mock.patch.object(textio.os, "replace", side_effect=OSError(28, "No space")):
            with self.assertRaises(OSError):
                textio.atomic_create_bytes(self.folder / "note.md", b"text")
        self.assertEqual(list(self.folder.iterdir()), [])


class OneSigningKey(TempVaultCase):
    def test_programs_that_start_together_use_one_key(self):
        code = ("import sys, time; from knowledgeos import gate; "
                "time.sleep(max(0, float(sys.argv[1]) - time.time())); print(gate._signing_key().hex())")
        for number in range(6):
            env = {**os.environ, "PYTHONPATH": str(ROOT),
                   "KNOWLEDGEOS_STATE_DIR": str(Path(self._tmp.name) / f"state-{number}")}
            env.pop("KNOWLEDGEOS_GATE_KEY", None)
            at = str(time.time() + 0.6)
            started = [subprocess.Popen([sys.executable, "-B", "-c", code, at], env=env, text=True,
                                        stdout=subprocess.PIPE) for _ in range(5)]
            self.assertEqual(len({program.communicate()[0].strip() for program in started}), 1)

    def test_the_second_program_takes_the_key_of_the_first(self):
        """The same moment, without luck: the key file appears after the look and before the write."""
        from knowledgeos import gate

        path = Path(self._tmp.name) / "one" / "gate.key"
        path.parent.mkdir()
        real = gate.secrets.token_bytes

        def meanwhile(size):
            path.write_text("ab" * 32 + "\n", encoding="ascii")
            return real(size)

        with mock.patch.object(gate, "_key_path", return_value=path), \
                mock.patch.dict(os.environ), mock.patch.object(gate.secrets, "token_bytes", meanwhile):
            os.environ.pop("KNOWLEDGEOS_GATE_KEY", None)
            self.assertEqual(gate._signing_key(), bytes.fromhex("ab" * 32))


if __name__ == "__main__":
    unittest.main()
