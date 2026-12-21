import math
from types import SimpleNamespace as NS
import unittest
from unittest.mock import patch
from pathlib import Path

from speech.benchmark import LastMatch, evaluate, fixture, score
from speech.core import Registry, Turn, UNKNOWN, attribute, solo_ranges, spans, window_rows
from speech.models import fetch


class TestRegistry(unittest.TestCase):
    def test_swapping_local_indices_and_changing_count(self):
        r = Registry()
        a, b, c = ([1, 0, 0], 3000), ([0, 1, 0], 3100), ([0, 0, 1], 3200)
        first = r.assign({0: a, 1: b, 2: c})
        self.assertEqual(len(set(first.values())), 3)
        self.assertNotIn(UNKNOWN, first.values())
        self.assertEqual(r.assign({0: b, 1: a}), {0: first[1], 1: first[0]})
        self.assertEqual(r.assign({4: c}), {4: first[2]})

    def test_ties_short_tracks_and_duplicate_splits(self):
        r = Registry([[1, 0], [0, 1]])
        self.assertEqual(r.assign({1: ([1, 1], 2400)}), {1: UNKNOWN})
        self.assertEqual(r.assign({2: ([1, 0], 300)}), {2: UNKNOWN})
        split = r.assign({1: ([1, .01], 2400), 2: ([1, 0], 2600)})
        self.assertEqual(split, {1: UNKNOWN, 2: "S001"})
        self.assertEqual(len(r.profiles), 2)

    def test_no_false_roster_growth_on_noisy_clips(self):
        r = Registry(capacity=1)
        self.assertEqual(r.assign({1: ([1, 0], 850)}), {1: UNKNOWN})
        self.assertEqual(r.assign({1: ([1, 0], 5000)}), {1: "S001"})
        self.assertEqual(r.assign({1: ([0, 1], 5000)}), {1: UNKNOWN})

    def test_competing_tracks_need_a_new_label_when_distinct(self):
        # A returning speaker and a similar-sounding newcomer. The newcomer
        # resembles the older centroid but is distinct from today's clean track.
        r = Registry([[1, 0]])
        newcomer = [.42, .91]
        tracks = r.assign({0: ([1, 0], 3100), 1: (newcomer, 2700)})
        self.assertEqual(tracks, {0: "S001", 1: "S002"})
        self.assertEqual(r.assign({1: (newcomer, 3000)}), {1: "S002"})

    def test_public_multi_seed_guard(self):
        for seed in (1, 4, 8, 10, 14, 15):
            candidate = evaluate(Registry(), fixture(seed, 180))
            self.assertGreater(candidate["link_f1"], .75)
            self.assertGreater(candidate["coverage"], .75)
            self.assertLess(candidate["false_link_rate"], .05)

    def test_invalid_embedding(self):
        for vec in ([math.inf], [0, 0], [math.nan]):
            with self.assertRaises(ValueError):
                Registry([vec])
        with self.assertRaises(ValueError):
            Registry([[1, 0]]).assign({0: ([1], 1500)})


class TestAlignment(unittest.TestCase):
    def setUp(self):
        self.timeline = list(spans([Turn(0, 600, 1), Turn(500, 1100, 2), Turn(1100, 2000, 1)]))
        self.labels = {1: "S007", 2: "S003"}

    def test_overlap_preserved_and_excluded_from_profiles(self):
        self.assertEqual(self.timeline, [(0, 500, (1,)), (500, 600, (1, 2)),
                                         (600, 1100, (2,)), (1100, 2000, (1,))])
        self.assertEqual(solo_ranges(self.timeline), {1: [(80, 420), (1180, 1920)],
                                                       2: [(680, 1020)]})
        result = attribute(430, 570, self.timeline, self.labels)
        self.assertEqual(result, dict(speaker=UNKNOWN, attribution="overlap",
                                      candidates=["S003", "S007"], overlap_ms=70))
        self.assertEqual(attribute(430, 570, self.timeline, {})["attribution"], "overlap")

    def test_boundaries_silence_and_empty_word(self):
        for a, b, expected in [(500, 500, "insufficient"), (1000, 1300, "boundary"),
                               (1100, 1400, "assigned"), (1990, 2300, "insufficient")]:
            got = attribute(a, b, self.timeline, self.labels)
            self.assertEqual(got["attribution"], expected)

    def test_same_cluster_duplicates_are_not_overlaps(self):
        timeline = list(spans([Turn(0, 20, 2), Turn(10, 40, 2)]))
        result = attribute(0, 40, timeline, self.labels)
        self.assertEqual(result["speaker"], "S003")
        self.assertEqual(result["overlap_ms"], 0)

    def test_raw_text_and_offset(self):
        words = [NS(word=word, start=a, end=b, probability=.9) for word, a, b in [
            (" שלום", .02, .44), (" أهلاً", .48, .59), (" yes!", .62, .90)]]
        text = "".join(w.word for w in words)
        seg = NS(start=0., end=1., text=text, words=words)
        rows = list(window_rows("example", 36000, 2000, [seg], self.timeline,
                                self.labels, "test", "he"))
        self.assertEqual("".join(r["text"] for r in rows), text)
        self.assertEqual([r["speaker"] for r in rows], ["S007", UNKNOWN, "S003"])
        self.assertEqual(rows[0]["words"][0]["start_ms"], 36020)
        self.assertEqual(rows[-1]["end_ms"], 36900)
        self.assertEqual(len(set(r["id"] for r in rows)), 3)
        self.assertEqual([r["part"] for r in rows], [0, 1, 2])
        self.assertEqual(len({r["utterance_id"] for r in rows}), 1)
        self.assertEqual({r["parts"] for r in rows}, {3})
        self.assertTrue(all(not r["verified"] and r["kind"] == "asr" for r in rows))

    def test_unaligned_segment_cannot_be_silently_discarded(self):
        seg = NS(start=0., end=.5, text="No word times.", words=None)
        row, = window_rows("demo", 5, 500, [seg], self.timeline, self.labels, "test", "en")
        self.assertEqual((row["text"], row["speaker"], row["end_ms"]),
                         (seg.text, UNKNOWN, 505))
        self.assertEqual(row["alignment"], "partial")


class TestValidation(unittest.TestCase):
    def test_abstentions_count_against_recall(self):
        self.assertEqual(score([(0, UNKNOWN)] * 100)["link_f1"], 0)
        self.assertEqual(score([(0, "A"), (0, "A"), (1, "B")])["link_f1"], 1)
        self.assertGreater(score([(1, "A"), (2, "A")])["false_link_rate"], 0)

    def test_public_regression(self):
        candidate = evaluate(Registry(), fixture(42))
        baseline = evaluate(LastMatch(), fixture(42))
        self.assertGreater(candidate["link_f1"], baseline["link_f1"])
        self.assertGreaterEqual(candidate["coverage"], .70)
        self.assertLess(candidate["false_link_rate"], .05)

    @patch("urllib.request.urlopen", side_effect=AssertionError("unwanted network"))
    def test_models_require_opt_in(self, _):
        with self.assertRaises(FileNotFoundError):
            fetch(Path("nonexistent.onnx"), "https://example.invalid", 1, "0" * 64, False)
