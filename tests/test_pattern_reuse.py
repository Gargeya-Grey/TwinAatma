"""Each question asks again whether the text holds a credential or a mark: no answer is kept.

Whether it holds forgotten words is kept, under the digests of the whole text and the whole
list (`test_left_out.py`, `test_a_text_is_searched_for_forgotten_words_once`).
"""
from __future__ import annotations

import unittest
from unittest import mock

from support import TempVaultCase
from knowledgeos import remembering


class PatternReuseTests(TempVaultCase):
    BODY = "redgrain paper review."

    def setUp(self):
        super().setUp()
        self.policy = remembering.RememberingPolicy(self.vault)

    def test_complete_text_and_current_metadata_determine_exclusion(self):
        body = "redgrain paper review. " * 2000
        self.assertIsNone(self.policy.text_reason(body))
        self.assertEqual(self.policy.text_reason(body + " API key: q8Zt3LwP0xYb"), "credential_pattern")
        self.assertEqual(self.policy.text_reason(body, {"privacy": "private"}), "explicit_exclusion")
        self.assertIsNone(self.policy.text_reason(body))

    def test_a_changed_judge_does_not_reuse_a_previous_allowance(self):
        self.assertIsNone(self.policy.text_reason(self.BODY))
        with mock.patch.object(remembering, "holds_credential", lambda text: "redgrain" in text):
            self.assertEqual(self.policy.text_reason(self.BODY), "credential_pattern")
        self.assertIsNone(self.policy.text_reason(self.BODY))

    def test_a_failed_judge_is_not_replaced_with_an_earlier_allowance(self):
        self.assertIsNone(self.policy.text_reason(self.BODY))
        with mock.patch.object(remembering, "holds_credential", side_effect=RuntimeError("synthetic failure")):
            with self.assertRaisesRegex(RuntimeError, "synthetic failure"):
                self.policy.text_reason(self.BODY)


if __name__ == "__main__":
    unittest.main()
