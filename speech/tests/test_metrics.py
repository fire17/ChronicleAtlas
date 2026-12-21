import unittest

from speech.metrics import assignment, attributed_words, diarization, word_error_rate


class MetricTests(unittest.TestCase):
    def test_global_assignment(self):
        self.assertEqual(assignment({("A", "x"): 10, ("A", "y"): 9, ("B", "x"): 9}),
                         {"x": "B", "y": "A"})

    def test_permutation_and_overlap(self):
        reference = [(0, 10, "A"), (5, 15, "B")]
        hypothesis = [(0, 10, "Y"), (5, 15, "X")]
        result, mapping = diarization(reference, hypothesis)
        self.assertEqual(result["der"], 0)
        self.assertEqual(mapping, {"Y": "A", "X": "B"})
        result, _ = diarization(reference, [(0, 17, "Y")])
        self.assertEqual(result["missed_ms"], 5)
        self.assertEqual(result["confusion_ms"], 5)
        self.assertEqual(result["false_alarm_ms"], 2)
        self.assertAlmostEqual(result["der"], .60)

    def test_unknown_is_never_credited(self):
        ref = [(0, 5, "a")]
        result, mapping = diarization(ref, [(0, 5, "unknown")])
        self.assertEqual(mapping, {})
        self.assertEqual(result["der"], 1)
        result, mapping = diarization(ref, [])
        self.assertEqual(result["missed_ms"], 5)

    def test_time_attribution_coverage_and_error(self):
        words = [dict(start_ms=0, end_ms=10, speaker=x) for x in ["A", "B", "unknown"]]
        result = attributed_words(words, [(0, 10, "a")], {"A": "a"})
        self.assertEqual(result["coverage"], 2/3)
        self.assertEqual(result["wrong_assigned"], 1/2)
        self.assertEqual(result["correct_fraction"], 1/3)

    def test_wer(self):
        self.assertEqual(word_error_rate("One, two!", "One too."), .5)
        self.assertEqual(word_error_rate("שלום עולם", "שלום עולם"), 0)
