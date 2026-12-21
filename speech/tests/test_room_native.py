import unittest

from speech.core import Turn, UNKNOWN
from speech.room_native import disagreement_mask


class TestMasks(unittest.TestCase):
    def test_claim_boundaries(self):
        original = [(0, 2000, "A"), (2000, 4000, "B"), (4000, 5000, UNKNOWN)]
        second = [Turn(100, 2200, 7), Turn(500, 600, 3), Turn(2200, 3800, 3)]
        self.assertEqual(disagreement_mask(original, second),
                         [(0, 100), (500, 600), (2000, 2200), (3800, 4000)])

    def test_uncertain(self):
        self.assertEqual(disagreement_mask([(1000, 1500, "A")], [Turn(0, 5000, 1)]),
                         [(1000, 1500)])
