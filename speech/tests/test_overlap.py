import unittest

from speech.overlap import assignments, targets
from speech.overlap_bench import error


class OverlapTests(unittest.TestCase):
    def test_channels_are_arbitrary_and_weak_matches_abstain(self):
        profiles = {"A": [1, 0], "B": [0, 1]}
        self.assertEqual(assignments(profiles, [[0, 1], [1, 0]]), ["B", "A"])
        for signals in ([[0, 1], [0, 1]], [[0, 1], [1, 1]], [None, [1, 0]]):
            self.assertEqual(assignments(profiles, signals), ["unknown", "unknown"])

    def test_two_voice_windows_only(self):
        windows = list(targets([(0, 100, (1, 2)), (100, 1200, (1, 2, 3)),
                                (1200, 9300, (1, 2)), (9300, 9400, (2,))]))
        self.assertEqual(sum(b-a for a, b, _ in windows), 8100)
        self.assertTrue(all(500 <= b-a <= 8000 for a, b, _ in windows))

    def test_score_does_not_assume_channel_order(self):
        self.assertEqual(error(["alpha beta", "gamma"], ["gamma", "alpha beta"]), (0, 3))
        self.assertEqual(error(["alpha beta", "gamma"], ["alpha beta", ""]), (1, 3))
