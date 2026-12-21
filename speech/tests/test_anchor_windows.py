import unittest

from speech.anchor_windows import partition, pooled, score, metrics


class EnrollmentWindows(unittest.TestCase):
    def test_enrollment_never_reaches_query_or_overlap(self):
        prior, queries = partition([(0, 4000, "a"), (84950, 93050, "a"),
                                    (86500, 87200, "b")])
        self.assertNotIn("b", prior)
        self.assertEqual(sum(b-a for a, b in prior["a"]), 8000)
        for a, b in prior["a"]:
            self.assertLessEqual(b, 90000)
            self.assertTrue(b <= 86500 or a >= 87200)
        self.assertEqual(queries["middle"], [("a", 91000, 92000)])
        self.assertEqual(queries["three"], [("a", 90000, 93000)])
        self.assertEqual(len(queries["one"]), 3)

    def test_missing_gallery_does_not_privilege_a_distractor(self):
        m = metrics(score("a", {"a": .76, "b": .60}))
        self.assertEqual((m["correct"], m["false_links"]), (1, 1))
        m = metrics(score("c", {"a": .76, "b": .72}))
        self.assertEqual((m["known"], m["absent"], m["false_links"]), (0, 1, 0))
        self.assertIsNone(m["precision"])

    def test_novel_and_uncertain_count_as_abstentions(self):
        for value, tag in [(.10, "novel"), (.50, "unknown")]:
            m = metrics(score("a", {"a": value}))
            self.assertEqual((m[tag], m["absent"], m["abstention"]), (1, 0, 1.))

    def test_pool_uses_unit_norm(self):
        self.assertAlmostEqual(pooled([(1, 0), (0, 1)])[0], .5**.5)
