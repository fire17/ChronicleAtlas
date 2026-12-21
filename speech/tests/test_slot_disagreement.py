import unittest
from speech.slot_disagreement import mark, mismatches, pad


class LocalContradiction(unittest.TestCase):
    def test_short_and_disputed_clusters_are_neutral(self):
        self.assertEqual(set(mismatches([1]*99, [0]*90+[1]*9)), {0})
        self.assertEqual(set(mismatches([1]*170, [0]*100+[1]*70)), {0})
        result = mismatches([1]*182, [0]*150+[2]*31+[-1])
        self.assertEqual((result.count(1), result.count(-1), result[-1]), (31, 150, 0))

    def test_has_minimum_support_and_padding(self):
        self.assertEqual(pad([False]*5+[True]*15, 16000), [])
        self.assertEqual(pad([False]*10+[True]*8+[False]*4+[True]*8, 16000), [(320, 6080)])

    def test_veto_never_removes_the_underlying_claim_or_extends_solo_into_overlap(self):
        timeline = [(0, 15000, (1,)), (15000, 16000, (1, 2))]
        result = list(mark(timeline, [(1000, 5000), (14000, 16000)]))
        self.assertEqual(result, [(0, 1000, (1,), False), (1000, 5000, (1,), True),
                                  (5000, 14000, (1,), False), (14000, 15000, (1,), True),
                                  (15000, 16000, (1, 2), False)])
