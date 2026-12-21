import unittest

from speech.signal_rooms import label


class WindowLabels(unittest.TestCase):
    def test_voice_distribution_is_disjoint_and_preserves_interruption(self):
        self.assertEqual(label([(50, 850, ("a",))], 0, 1000), ("solo", "a"))
        self.assertEqual(label([(0, 800, ("a",)), (800, 950, ("b",))], 0, 1000),
                         ("mixed", -1))
        self.assertEqual(label([(800, 1400, ("a", "b"))], 0, 1000), ("overlap", -1))
        self.assertEqual(label([(950, 1000, ("b",))], 0, 1000), ("quiet", -1))
