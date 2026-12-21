import unittest
from speech.fast_trial import score


class FastTrialTests(unittest.TestCase):
    def test_abstention_cannot_boost_underlying_diarization(self):
        truth = [(0, 4000, "A"), (2400, 5000, "B")]
        predicted = [(0, 3300, "S1"), (3300, 5000, "S2")]
        baseline = score(truth, predicted)
        guarded = score(truth, predicted, [(2200, 3900)])
        self.assertEqual(baseline["missed"], 1600)
        self.assertEqual(guarded["missed"], 1600)
        self.assertEqual(baseline["exposed"], 1600)
        self.assertEqual(guarded["exposed"], 100)
        self.assertEqual(guarded["assigned"], baseline["assigned"] - 200)
