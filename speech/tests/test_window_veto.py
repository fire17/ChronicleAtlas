import unittest

from speech.window_veto import WINDOW, conflicts, starts, ticks


class WindowReview(unittest.TestCase):
    def test_six_second_segments_are_not_reprocessed(self):
        self.assertEqual(starts(WINDOW), ())
        self.assertEqual(starts(160000), (0, 200, 400))
        self.assertEqual(starts(352*1024*2//3), (0, 300, 600, 901))
        self.assertEqual(len(starts(704*1024*2//3)), 9)

    def test_centers_and_overlap(self):
        self.assertEqual(ticks(560, [(0, 80, (0,)), (80, 240, (1,)),
                                    (240, 400, (1, 2)), (400, 560, (2,))]), [1, -1, 2])

    def test_shifted_support_blocks_erroneous_change(self):
        size = 160000
        base = [(0, size, (33,))]
        change = [(0, 32000, (1,)), (32000, 38400, (2,)), (38400, WINDOW, (1,))]
        self.assertEqual(conflicts(size, base, [(200, change)]), [(62720, 71680)])
        support = [(0, WINDOW, (17,))]
        self.assertEqual(conflicts(size, base, [(200, change), (0, support)]), [])
        self.assertEqual(conflicts(size, base, [(200, support)]), [])
