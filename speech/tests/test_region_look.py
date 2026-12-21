import unittest

from speech.region_look import conflicts
from speech.region_probe import verify


class RegionalConflict(unittest.TestCase):
    def test_known_context_isolated_center(self):
        a, b = (1., 0.), (0., 1.)
        self.assertEqual(conflicts(b, a, a, a), (True, True))
        self.assertEqual(conflicts(a, a, a, a), (False, False))
        self.assertEqual(conflicts(a, b, a, b), (True, False))

    def test_ambiguous_wings_cannot_prove_an_isolated_center(self):
        a, b, c = (1., 0., 0.), (0., 1., 0.), (0., 0., 1.)
        self.assertEqual(conflicts(c, a, b, a), (True, False))

    def test_baseline_drift_cannot_pass(self):
        with self.assertRaises(ValueError):
            verify({("long", key): dict(assigned=3, wrong=0) for key in ("base", "region")},
                   "initial")
