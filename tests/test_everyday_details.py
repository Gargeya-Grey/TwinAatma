"""Small things a person meets in ordinary use."""
from __future__ import annotations

import contextlib
import io
import json
import os
import stat
import subprocess
import sys
import unittest
from unittest import mock

from support import TempVaultCase
from test_import_command import CommandCase

from knowledgeos.memory import dispatch


@unittest.skipIf(os.name == "nt", "Windows has no file mode to keep")
class FileModes(TempVaultCase):
    def test_a_file_the_toolkit_changes_keeps_its_mode(self):
        """A vault that another account or a sync tool reads must stay readable."""
        profile = self.vault / "People/Self.md"
        for mode in (0o644, 0o664, 0o600):
            with self.subTest(mode=oct(mode)):
                os.chmod(profile, mode)
                draft = self.api().propose_self_update(
                    "Rule", "heuristics", f"* Rule for {oct(mode)}.", "Said so.", "append")
                self.assertTrue(self.approve(draft["proposal_path"]).get("ok"))
                self.assertIn(oct(mode), profile.read_text(encoding="utf-8"))
                self.assertEqual(stat.S_IMODE(profile.stat().st_mode), mode)


@unittest.skipIf(os.name == "nt", "mise and Volta put links on PATH only here")
class AProgramBehindALink(TempVaultCase):
    def test_a_host_that_a_version_manager_provides_is_started_by_its_own_name(self):
        """The link `codex` leads to `mise`, which looks at the name it was called by."""
        from knowledgeos.safe_exec import resolve_executable

        shims, tools = self.root / "shims", self.root / "tools"
        for folder in (shims, tools):
            folder.mkdir()
        (tools / "mise").write_text('#!/bin/sh\necho "$(basename "$0")"\n', encoding="utf-8")
        os.chmod(tools / "mise", 0o755)
        os.symlink(tools / "mise", shims / "codex")
        with mock.patch.dict(os.environ, {"PATH": str(shims)}):
            found = resolve_executable("codex", forbid_under=self.vault)
        said = subprocess.run([str(found)], capture_output=True, text=True, env={"PATH": "/usr/bin:/bin"}).stdout
        self.assertEqual(said.strip(), "codex")

    def test_a_program_in_the_vault_is_refused_at_both_ends_of_a_link(self):
        from knowledgeos.safe_exec import resolve_executable

        outside, inside = self.root / "bin", self.vault / "Assets"
        outside.mkdir()
        for folder in (outside, inside):
            (folder / "real").write_text("#!/bin/sh\n", encoding="utf-8")
            os.chmod(folder / "real", 0o755)
        os.symlink(inside / "real", outside / "leads-in")
        os.symlink(outside / "real", inside / "leads-out")
        with mock.patch.dict(os.environ, {"PATH": os.pathsep.join((str(outside), str(inside)))}):
            for name in ("leads-in", "leads-out"):
                with self.subTest(name=name):
                    self.assertIsNone(resolve_executable(name, forbid_under=self.vault))


class EndedChats(TempVaultCase):
    def state(self) -> dict:
        return json.loads((self.vault / ".knowledgeos/autopilot.json").read_text(encoding="utf-8"))

    def test_the_record_of_chats_does_not_grow_for_ever(self):
        api = self.api()
        api.session_start("first", session_id="open-one")
        path = self.vault / ".knowledgeos/autopilot.json"
        state = self.state()
        state["sessions"].update({f"old-{number}": {
            "status": "ended", "started_at": number, "ended_at": number, "task_hint": "x"} for number in range(300)})
        path.write_text(json.dumps(state), encoding="utf-8")
        dispatch(api, "memory_session_start", {"session_id": "today", "task_hint": "plan"})
        ended = dispatch(api, "memory_session_end", {"session_id": "today", "summary": "Planned the week."})
        kept = self.state()["sessions"]
        self.assertLess(len(kept), 100)
        self.assertEqual(kept["open-one"]["status"], "open")
        self.assertIn("old-299", kept)
        self.assertNotIn("old-0", kept)
        again = dispatch(api, "memory_session_end", {"session_id": "today", "summary": "Planned the week."})
        self.assertEqual(again, ended, "a retry of the same wrap-up must not save it again")


class NamesAndTitles(TempVaultCase):
    def test_a_file_name_keeps_the_vowels_of_its_language(self):
        for title in ("हिन्दी में चाय", "ชาขิงตอนเช้า", "தமிழ் தேநீர்", "회의 기록"):
            with self.subTest(title=title):
                saved = self.api().capture(title, "A fact about tea.")
                self.assertIn(title.replace(" ", "-"), saved["path"])

    def test_a_title_ends_where_the_first_sentence_ends(self):
        for text, title in (("会議は火曜日です。場所は東京です。", "会議は火曜日です"),
                            ("我喜欢绿茶！每天早上喝。", "我喜欢绿茶！"),
                            ("मुझे चाय पसंद है। रोज़ सुबह पीता हूँ।", "मुझे चाय पसंद है"),
                            ("Billing runs on Postgres. The host is in Pune.", "Billing runs on Postgres")):
            with self.subTest(text=text):
                saved = dispatch(self.api(), "memory_capture", {"content": text})
                note = (self.vault / saved["path"]).read_text(encoding="utf-8")
                self.assertRegex(note, rf"(?m)^title: ['\"]?{title}['\"]?$")


class DecideAChange(CommandCase):
    def test_the_first_rule_takes_the_place_of_the_empty_text(self):
        from knowledgeos.init_vault import init_vault

        new = self.root / "new"
        init_vault(new)
        from knowledgeos.memory import MemoryAPI

        for rule in ("Keep answers short.", "Use metric units."):
            MemoryAPI(new).propose_self_update("Rule", "heuristics", f"* {rule}", "Said so.", "append")
            code, _out, err, _ = self.run_cli("self", "review", "--vault", str(new), answers=["y"])
            self.assertEqual(code, 0, err)
        section = (new / "People/Self.md").read_text(encoding="utf-8").split("kos:section=heuristics -->")[1].split("##")[0]
        self.assertEqual(section.strip(), "* Keep answers short.\n* Use metric units.")

    def test_a_person_reads_a_sentence_and_not_json(self):
        draft = self.api().propose_self_update("Rule", "heuristics", "* Keep answers short.", "Said so.", "append")
        code, out, _err, _ = self.run_cli("self", "approve", draft["proposal_path"], "--vault", str(self.vault), answers=["y"])
        self.assertEqual(code, 0)
        self.assertNotIn('"ok"', out)
        self.assertIn("Applied. ", out)

    def test_doctor_is_a_command_like_the_others(self):
        for argv, code in ((["doctor", "--help"], 0), (["doctor", "--vault"], 2), (["doctor", "--valt", "x"], 2)):
            with self.subTest(argv=argv):
                done = subprocess.run([sys.executable, "-B", "-m", "knowledgeos", *argv], capture_output=True, text=True,
                                      cwd=self.root, env={**os.environ, "PYTHONPATH": os.path.dirname(os.path.dirname(os.path.abspath(__file__)))})
                self.assertEqual(done.returncode, code, done.stdout + done.stderr)

    def test_doctor_does_not_warn_about_a_hook_that_is_isolated(self):
        hooks = self.vault / ".cursor/hooks.json"
        hooks.write_text(json.dumps({"version": 1, "hooks": {"sessionStart": [
            {"command": f"{sys.executable} -I -m knowledgeos hook session-start --vault {self.vault}"}]}}), encoding="utf-8")
        said = io.StringIO()
        with contextlib.redirect_stdout(said):
            self.run_cli("doctor", "--vault", str(self.vault))
        code, out, _err, _ = self.run_cli("doctor", "--vault", str(self.vault))
        self.assertNotIn("without -P", out)


if __name__ == "__main__":
    unittest.main()
