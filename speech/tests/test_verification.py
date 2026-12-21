from collections import Counter, defaultdict
from types import SimpleNamespace
import unittest

from speech.confidence_veto import regions, weak
from speech.verification import comparisons, error_rate, quality


class Verification(unittest.TestCase):
    def test_ties_and_weights(self):
        self.assertEqual(error_rate([]), dict(genuine=0, impostor=0, eer=None))
        self.assertIsNone(error_rate([(1, True, 1)])["eer"])
        self.assertEqual(error_rate([(1, True, 4), (1, False, 3)])["eer"], .5)
        self.assertEqual(error_rate([(1, True, 1), (0, False, 1)])["eer"], 0.)
        self.assertEqual(error_rate([(0, True, 1), (1, False, 1)])["eer"], 1.)
        self.assertAlmostEqual(error_rate([(1, True, 8), (.5, True, 2), (.5, False, 4),
                                          (0, False, 6)])["eer"], 2/15)

    def test_only_mixes_with_a_majority_are_verified(self):
        full = [(0, 16000)]
        self.assertEqual(quality(0, full, [(0, 955, ("A",))]), ("clean", "A"))
        self.assertEqual(quality(0, full, [(0, 955, ("A",)), (955, 976, ("B",))]), ("excluded", None))
        self.assertEqual(quality(0, full, [(0, 501, ("A",)), (501, 599, ("A", "B"))]), ("mixed", "A"))
        self.assertEqual(quality(0, full, [(0, 500, ("A",)), (500, 1000, ("B",))]), ("excluded", None))

    def test_same_file_never_supplies_an_anchor(self):
        blocks = [SimpleNamespace(start=i*2000) for i in range(2)]
        records = [SimpleNamespace(file=i, source=[(a, a+16000)]) for i, a in ((0, 0), (0, 16000), (1, 0))]
        reference = [(0, 1000, ("A",)), (1000, 2000, ("B",)), (2000, 3000, ("B",))]
        groups = defaultdict(list)
        comparisons(blocks, records, [(1., 0.), (0., 1.), (0., 1.)], reference, groups, Counter())
        self.assertEqual(groups["clean"], [(0., False, 1), (1., True, 1)])

    def test_never_treat_missing_confidence_as_an_adverse_signal(self):
        spans = [(0, 600, (1,)), (600, 700, (1, 2)), (700, 900, (2,))]
        scores = {1: [(0, 200, -2), (200, 350, .5), (350, 650, .05)]}
        self.assertEqual(weak(regions(900, spans, scores)), [(350, 600)])
