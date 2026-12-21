import unittest
from collections import defaultdict

from speech.app_trial import add, overlay
from speech.core import UNKNOWN


class AndroidApproximationTests(unittest.TestCase):
    def test_base_only_becomes_unknown_and_risk_requires_no_identity(self):
        base = [(0, 70, (1,)), (70, 120, (1, 2)), (140, 170, (2,))]
        strict = [(20, 130, "X")]
        loose = [(10, 155, "X"), (45, 75, "Y")]
        self.assertEqual(overlay(base, strict, loose), [
            (0, 20, (), False), (20, 45, ("X",), False),
            (45, 120, ("X",), True), (120, 130, ("X",), False), (140, 170, (), False),
        ])

    def test_risk_preserved_with_no_strict_slot(self):
        self.assertEqual(overlay([], [], [(0, 500, 1), (100, 700, 3)]),
                         [(100, 500, (), True)])

    def test_fragment_and_possible_overlap_statistics(self):
        out = defaultdict(list)
        add(out, [(0, 3200, (), True), (3200, 8000, (7,), False)], {7: "S1"}, 600)
        self.assertEqual(out["short"], [(600, 800)])
        self.assertEqual(out["decode"], [(800, 1100)])
        self.assertEqual(out["mask"], [(600, 800)])
        self.assertEqual(out["tracks"], [(600, 800, UNKNOWN), (800, 1100, "S1")])
