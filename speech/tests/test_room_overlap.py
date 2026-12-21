import unittest

from speech.room_overlap import union
from speech.stream_abi import thresholds


class OverlapTests(unittest.TestCase):
    def test_flags_count_each_tick_once(self):
        self.assertEqual(union([(0, 50), (120, 300), (600, 700)],
                               [(30, 120), (155, 245), (500, 610)]),
                         [(0, 300), (500, 700)])
        self.assertEqual(union([]), [])
        with self.assertRaises(ValueError):
            union([(120, 120)])

    def test_only_shift_thresholds(self):
        a, b = thresholds(0), thresholds(.20)
        self.assertAlmostEqual(a.onset-b.onset, .20)
        self.assertAlmostEqual(a.offset-b.offset, .20)
        self.assertEqual(a.min_duration, b.min_duration)
        with self.assertRaises(ValueError):
            thresholds(.8)
