"""A few short random lives, so that the simulator itself cannot break unseen.

The long run stands in `tests/life/life.py`, and `tests/seeded_faults.py --life` shows that it
finds the faults it is there for. A fault here names its life: `python tests/life/life.py --seed 3`.
"""
from __future__ import annotations

import os
import subprocess
import sys
import unittest

from support import ROOT


@unittest.skipIf(os.name == "nt" or os.geteuid() == 0, "the simulator uses folder rights and signals of macOS and Linux")
class AFewLives(unittest.TestCase):
    def test_every_promise_holds(self):
        done = subprocess.run([sys.executable, "-B", str(ROOT / "tests/life/life.py"), "--lives", "6", "--steps", "12", "--jobs", "3"],
                              capture_output=True, text=True, encoding="utf-8", stdin=subprocess.DEVNULL, timeout=1200,
                              env={**os.environ, "LIFE_SLOWER": "5", "PYTHONUTF8": "1"})
        self.assertEqual(done.returncode, 0, done.stdout[-3000:] + done.stderr[-1000:])


if __name__ == "__main__":
    unittest.main()
