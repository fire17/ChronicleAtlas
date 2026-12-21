import unittest
from collections import Counter

from speech.room_brief import BriefMask, assess, short_exposure


ONE = [.90] + [0.] * 7
PAIR = [.95, .25] + [0.] * 6


class BriefMaskTests(unittest.TestCase):
    def test_confirmation_across_packets_and_timing(self):
        m = BriefMask("pair")
        m.feed([ONE]*20 + [PAIR]*5)
        self.assertEqual(m.ranges, [])
        m.feed([PAIR])
        self.assertEqual(m.ranges, [(80, 300)])
        m.feed([ONE]*20)
        self.assertEqual(m.finish(), [(80, 300)])

    def test_hysteresis_alternatives_and_tail_clipping(self):
        mask = BriefMask("short")
        mask.feed([PAIR]*10)
        self.assertEqual(mask.finish(), [])
        mask = BriefMask("sensitive")
        mask.feed([PAIR]*7 + [ONE]*10 + [PAIR]*8)
        self.assertEqual(mask.finish(), [(0, 250)])
        mask = BriefMask("pair")
        mask.feed([[.5, .45]+[0.]*6]*10)
        self.assertEqual(mask.finish(), [])

    def test_malformed_frame_rejected(self):
        for frame in ([.8], [float("nan")]*8, [2.]*8):
            with self.assertRaises(ValueError):
                BriefMask("pair").feed([frame])

    def test_short_overlap_exposure_excludes_mask_and_multiples(self):
        self.assertEqual(short_exposure([(80, 280), (400, 1200)],
                                        [(0, 1200, "A"), (200, 240, "B")], [(120, 160)]),
                         (200, 120))

    def test_guard_prevents_erasing_coverage_or_assigning_more_errors(self):
        base = Counter(speech=1000, solo=1000, concurrent=200, assigned=900,
                       exposed=100, wrong=9, seconds=1, elapsed=.1)
        candidate = base.copy()
        candidate.update(exposed=-25, assigned=-1, wrong=-1)
        self.assertTrue(assess(base, candidate))
        for delta in ({"assigned": -100}, {"wrong": 1}, {"exposed": 1}):
            other = candidate.copy()
            other.update(delta)
            self.assertFalse(assess(base, other))
