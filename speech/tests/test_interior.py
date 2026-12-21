from random import Random
import unittest

from speech.interior import METHODS, purity, selected


class Interiors(unittest.TestCase):
    def test_interior_matches_sample_distances(self):
        rng = Random(87432)
        for _ in range(300):
            regions = [(i*64, i*64+rng.randint(1, 60)) for i in range(rng.randint(1, 9))]
            budget = rng.randint(1, sum(y-x for x, y in regions)+3)
            wanted = sorted((min(i-x, y-1-i), y-x, -x, -i)
                            for x, y in regions for i in range(x, y))[::-1][:budget]
            chosen = selected(regions, "interior", budget)
            self.assertEqual({-k for _, _, _, k in wanted}, {i for x, y in chosen for i in range(x, y)})
            for method in METHODS:
                self.assertEqual(sum(y-x for x, y in selected(regions, method, budget)), len(wanted))

    def test_untrimmed_budget_preserves_equal_length_order(self):
        cases = [(0, 30), (100, 150), (200, 230)]
        for method in METHODS:
            self.assertEqual(selected(cases, method), ((100, 150), (0, 30), (200, 230)))

    def test_cropped_interval_selection(self):
        self.assertEqual(selected([(3, 11), (20, 25)], "center", 11), ((3, 11), (21, 24)))
        self.assertEqual(selected([(3, 11), (20, 25)], "leading", 11), ((3, 11), (20, 23)))

    def test_purity_counts_samples_once(self):
        truth = [(80, 110, ("A",)), (110, 116, ("A", "B")), (116, 117, ("B",))]
        self.assertEqual(purity([(0, 320)], 100, truth),
                         dict(sampled=320, dominant=160, overlap=96, secondary=16, inactive=48))
