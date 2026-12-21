import unittest

from speech.anchor_cache import Cache
from speech.anchor_robustness import evaluation


class ThreeReferences(unittest.TestCase):
    a = (1., 0.)
    b = (0., 1.)

    def test_rogue_anchor_cannot_mutate_the_original(self):
        cache = Cache({0: [self.a]*3, 1: [self.b]*3})
        trial = cache.substitute(0, 1)
        self.assertEqual(cache.float32_bytes, 2*3*2*4)
        self.assertNotIn(1, trial.compare(self.b))
        self.assertAlmostEqual(cache.compare(self.b)[0]["centroid"], 0.)
        scores = trial.compare(self.b)[0]
        self.assertAlmostEqual(scores["maximum"], 1.)
        self.assertAlmostEqual(scores["centroid"], 1./5**.5)
        self.assertAlmostEqual(scores["closest"], 0.)
        self.assertAlmostEqual(scores["conditional"], 0.)
        self.assertAlmostEqual(scores["nearest"], 1./2**.5)

    def test_no_isolated_anchor_keeps_all_evidence(self):
        cache = Cache({0: [self.a, self.b, (1., 1.)]})
        scores = cache.compare(self.a)[0]
        self.assertFalse(cache.references[0].isolated)
        self.assertAlmostEqual(scores["conditional"], scores["centroid"])

    def test_known_and_guest_denominators_remain_matched(self):
        results, facts, _ = evaluation({0: [self.a]*3, 1: [self.b]*3},
                                       {"one": [(0, self.a), (1, self.b)]})
        self.assertEqual(facts["swaps"], 2)
        for stats in results.values():
            self.assertEqual((stats["known"], stats["absent"]), (2, 2))
        self.assertEqual(results["one", "mistake", "maximum"]["absent_link"], 2)
        self.assertEqual(results["one", "mistake", "median"]["absent_link"], 0)

    def test_require_three_and_bounded_session(self):
        with self.assertRaises(ValueError):
            Cache({"a": [self.a]*2})
        with self.assertRaises(ValueError):
            Cache({key: [self.a]*3 for key in range(33)})
