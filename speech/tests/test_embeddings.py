import unittest

from speech.core import cosine
from speech.embedding_bench import attempts, calibrate, measures
from speech.embeddings import fuse


class EmbeddingTests(unittest.TestCase):
    def test_normalized_fusion_gives_mean_cosine_despite_scales(self):
        a = fuse([[3, 0], [2, 6, 0]])
        b = fuse([[0, 7], [3, 9, 0]])
        self.assertAlmostEqual(cosine(a, b), .5)
        self.assertIsNone(fuse([[1, 0], None]))

    def test_open_set_includes_abstentions(self):
        vectors = {("a", i, condition): vector for i, vector in enumerate(([1, 0], [0, 1]))
                   for condition in ("reference", "clean")}
        cases = list(attempts(vectors, ("a",)))
        result = measures(cases, *calibrate(cases))
        self.assertEqual(result["correct"], 2)
        self.assertEqual(result["novel"], 2)
        self.assertEqual(result["false_link"], 0)

    def test_duration_guard(self):
        cases = [("short_720", True, True, .55, .42), ("clean", False, False, .55, .42)]
        result = measures(cases, .50, .10)
        self.assertEqual(result["correct"], 0)
        self.assertEqual(result["false_link"], 1)
