import unittest
from collections import Counter

from speech.region_joint import LOCAL, allow_one, include_veto, record


class RegionCombination(unittest.TestCase):
    def test_one_high_encoder_requires_shift_consistency_and_no_dissent(self):
        self.assertTrue(allow_one(1, [[1, 1], [-1, -1]]))
        self.assertFalse(allow_one(1, [[1, 1], [-1, 0]]))
        self.assertFalse(allow_one(1, [[1, -1], [-1, 1]]))

    def test_veto_can_only_withdraw_and_preserves_reference(self):
        rows = dict.fromkeys(("region", *LOCAL), (0, -1))
        results = include_veto(rows, {0})
        self.assertEqual(results["strict_joined"], (-1, -1))
        self.assertEqual(results["joined"], (-1, -1))
        self.assertEqual(results["region"], (0, -1))

    def test_controls_count_single_and_absent_separately(self):
        out = Counter()
        for labels in ((0, -1), (1, -1), (1, 2), (-1, -1)):
            record("gap", labels, (), (), out)
        self.assertEqual((out["any"], out["single"], out["wrong_single"]), (3, 2, 1))
        self.assertEqual((out["pair"], out["absent_any"]), (1, 2))

    def test_replacement_scores_the_center_only(self):
        out = Counter()
        record("replacement", (1, 0), (0, -1), (1, 0), out)
        self.assertEqual((out["assigned"], out["correct"], out["wrong"], out["withheld"]),
                         (2, 1, 1, 1))
