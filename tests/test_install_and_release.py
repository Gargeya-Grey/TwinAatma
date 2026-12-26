"""How a person gets the toolkit, and how the next version reaches them."""
from __future__ import annotations

import os
import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from support import ROOT
from test_import_command import CommandCase

import knowledgeos

INSTALL = "uv tool install https://github.com/Gargeya-Grey/TwinAatma/archive/refs/heads/main.zip"


class Install(unittest.TestCase):
    def test_a_build_tool_that_is_too_old_is_refused_with_the_line_that_works(self):
        """The `pip3` of a stock Mac built an empty package named UNKNOWN and reported success."""
        with tempfile.TemporaryDirectory() as folder:
            old = Path(folder) / "setuptools"
            (old / "command").mkdir(parents=True)
            (old / "__init__.py").write_text(
                "__version__ = '58.0.4'\ndef setup(**_): print('built')\n", encoding="utf-8")
            (old / "command" / "__init__.py").write_text("", encoding="utf-8")
            (old / "command" / "build_py.py").write_text("class build_py: pass\n", encoding="utf-8")
            run = subprocess.run(
                [sys.executable, "-B", str(ROOT / "setup.py"), "--version"],
                cwd=folder, env={**os.environ, "PYTHONPATH": folder}, stdin=subprocess.DEVNULL,
                capture_output=True, text=True, encoding="utf-8", errors="replace")
        self.assertNotEqual(run.returncode, 0, run.stdout)
        self.assertNotIn("built", run.stdout)
        self.assertIn(INSTALL, run.stderr)

    def test_every_page_gives_the_same_install_line(self):
        for name in ("README.md", "docs/try-it.md"):
            text = (ROOT / name).read_text(encoding="utf-8")
            self.assertIn(INSTALL, text, name)
            self.assertIsNone(re.search(r"\bpip3? install (?!-e)", text), f"{name} tells a person to use pip")


class Release(unittest.TestCase):
    def test_the_two_places_that_state_the_version_agree(self):
        """A source checkout and an installed copy must name one version: the index belongs to it."""
        project = (ROOT / "pyproject.toml").read_text(encoding="utf-8")
        self.assertEqual(re.findall(r'(?m)^version = "([^"]+)"', project), [knowledgeos.FALLBACK_VERSION])


class AskingForHelp(CommandCase):
    def test_self_help_is_an_answer_and_not_an_error(self):
        for flag in ("--help", "-h"):
            code, out, err, _ = self.run_cli("self", flag)
            self.assertEqual((code, err), (0, ""))
            self.assertIn("twinaatma self review", out)


if __name__ == "__main__":
    unittest.main()
