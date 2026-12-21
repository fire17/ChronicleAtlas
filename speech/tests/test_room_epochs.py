import unittest

from speech.app_trial import identify
from speech.core import UNKNOWN
from speech.room_epochs import CAP, cut, groups


class EpochTests(unittest.TestCase):
    def test_real_rollovers_never_exceed_bound(self):
        for frames, count in ((234, 9), (352, 6), (704, 3)):
            step = frames*1024*2//3
            lengths = [step]*20
            split = list(groups(lengths))
            self.assertEqual(len(split[0]), count)
            self.assertEqual([i for run in split for i in run], list(range(20)))
            self.assertTrue(all(len(run)*step <= CAP for run in split))

    def test_wall_pause_forces_a_new_epoch_even_with_contiguous_media(self):
        runs = list(groups([160000]*5, breaks={0, 2, 4}))
        self.assertEqual(runs, [range(2), range(2, 4), range(4, 5)])
        for invalid in [0, -1, CAP+1]:
            with self.assertRaises(ValueError):
                list(groups([invalid]))

    def test_trim_to_audio_before_minimum_then_keep_partial_edges(self):
        rows = [(500, 1100, "A"), (800, 1200, "B"), (900, 1600, "C")]
        limit = 1300*16
        # C has only 400 ms of real audio. A crosses a sub-millisecond edge.
        boundary = 1000*16+7
        self.assertEqual(cut(rows, 0, boundary, limit), [(500*16, boundary, "A")])
        self.assertEqual(cut(rows, boundary, limit, limit), [(0, 1593, "A")])

    def test_bound_names_last_within_epoch_unknown_retries(self):
        bound = {"a": "S1", "b": UNKNOWN}
        spans = [(0, 1000, ("a",), False), (2000, 3000, ("b",), False)]
        self.assertEqual(identify(None, [], spans, None, bound=bound), {"a": "S1"})
        self.assertEqual(identify(None, [], spans, None), {})
        self.assertEqual(bound, {"a": "S1", "b": UNKNOWN})
