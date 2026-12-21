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

    def test_checkpoint_key_tracks_every_component(self):
        from speech.embeddings import OPTIONS, profile_key
        from speech.models import EMBED_HASH
        self.assertEqual(profile_key("wespeaker"), EMBED_HASH)
        self.assertEqual(len({profile_key(name) for name in OPTIONS}), len(OPTIONS))
        with self.assertRaises(ValueError):
            profile_key("fake")

    def test_window_local_indices_do_not_merge_in_benchmark(self):
        from speech.cluster_bench import assess
        from speech.core import Turn
        observed = [(i*2000, ([Turn(0, 2000, 0)], [(0, 2000, (0,))], {0: (v, 2000)}))
                    for i, v in enumerate(([1, 0], [0, 1]))]
        reference = [(0, 2000, "A"), (2000, 4000, "B")]
        words = [dict(start_ms=500, end_ms=1100), dict(start_ms=2500, end_ms=3200)]
        result = assess(observed, reference, words)
        self.assertEqual(result["correct"], 2)
        self.assertEqual(result["profiles"], 2)

    def test_diarizer_context_is_bounded_and_includes_last_fragment(self):
        from speech.context_bench import groups
        self.assertEqual(list(groups(iter(range(7)), 3)), [[0, 1, 2], [3, 4, 5], [6]])
        self.assertEqual(list(groups([], 2)), [])
