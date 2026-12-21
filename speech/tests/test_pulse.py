import unittest

from speech.pulse import Policy, activity, second_look
from speech.pulse_bench import score


class PulseTests(unittest.TestCase):
    def test_hysteresis_and_gap_bridging(self):
        sequence = [.6]*10 + [.1]*8 + [.7]*4 + [.39]*7 + [.2]*30 + [.9]*17
        self.assertEqual(activity(sequence), [(0, 290)])
        self.assertEqual(activity([.2]*20), [])

    def test_second_look_only_on_sustained_uncertainty_or_edge(self):
        self.assertTrue(second_look([.99]+[0.]*199))
        self.assertTrue(second_look([.15]*12))
        self.assertFalse(second_look([.01]*20+[.28]*10+[.99]*20))
        with self.assertRaises(ValueError):
            Policy(7000, 4000)

    def test_partial_event_and_false_alarm_accounting(self):
        c = score([(10, 500), (1000, 1900)], [(0, 300), (900, 1100), (2000, 2200)])
        self.assertEqual(c["shared_ms"], 390)
        self.assertEqual(c["recovered"], 1)
        self.assertEqual(c["false_events"], 1)
