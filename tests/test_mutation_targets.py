"""Every seeded defect of `mutation_check.py` and `seeded_faults.py` still names code that exists.

Both put a known defect back and expect a check to fail. They find the place by exact
text. When that code is rewritten, the defect is no longer applied, and they run only in
CI. This test finds a moved text in the ordinary suite.
"""
from __future__ import annotations

import importlib.util
import unittest

from support import ROOT


def _mutation_check():
    spec = importlib.util.spec_from_file_location("mutation_check", ROOT / "tests" / "mutation_check.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class MutationTargets(unittest.TestCase):
    def test_every_seeded_defect_finds_its_place_once(self):
        import seeded_faults

        module = _mutation_check()
        moved = []
        for scenario, edits in [*map(module._normalise, module.MUTATIONS), *((f.name, f.edits) for f in seeded_faults.FAULTS)]:
            texts: dict[str, str] = {}
            for relative, fixed, broken in edits:
                # Read as the driver reads: line ends become one form. The edits of one
                # defect are applied one after the other.
                current = texts.get(relative)
                if current is None:
                    current = (ROOT / relative).read_text(encoding="utf-8")
                if current.count(fixed) != 1:
                    moved.append(f"{scenario}: {relative} holds the text {current.count(fixed)} times: "
                                 f"{fixed.strip().splitlines()[0][:70]}")
                    break
                texts[relative] = current.replace(fixed, broken, 1)
        self.assertEqual(moved, [], "rewrite these seeded defects, then run the file that holds them")


    def test_no_module_defines_a_name_twice(self):
        """The second definition takes the place of the first for every caller, and no reader sees it."""
        import ast
        import collections

        twice = []
        for path in sorted((ROOT / "knowledgeos").glob("*.py")):
            names = collections.Counter(node.name for node in ast.parse(path.read_text(encoding="utf-8")).body
                                        if isinstance(node, (ast.FunctionDef, ast.ClassDef)))
            twice += [f"{path.name}: {name}" for name, times in names.items() if times > 1]
        self.assertEqual(twice, [], "give one of the two another name")

    def test_every_seeded_fault_names_checks_and_steps_that_exist(self):
        import seeded_faults

        steps = (ROOT / "tests/life/steps.py").read_text(encoding="utf-8") + (ROOT / "tests/life/odd_steps.py").read_text(encoding="utf-8")
        for fault in seeded_faults.FAULTS:
            with self.subTest(fault=fault.name):
                self.assertEqual([m for m in fault.checks.split() if not (ROOT / "tests" / f"{m}.py").is_file()], [])
                if not fault.steps.startswith("- "):
                    self.assertEqual([s for s in fault.steps.split() if f"def {s}(w, rnd, data)" not in steps], [])


if __name__ == "__main__":
    unittest.main()
