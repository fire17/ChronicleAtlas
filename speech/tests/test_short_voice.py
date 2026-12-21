import unittest

from speech.short_voice import Cue, apply, isolated


class ShortVoiceTests(unittest.TestCase):
    def test_speech_support_and_bounds(self):
        energy = [(0, 100), (300, 800), (1100, 2200), (2800, 5100)]
        vad = [(0, 120), (400, 740), (1500, 1740), (2800, 5100)]
        self.assertEqual(list(isolated(energy, vad)), [(300, 800)])

    def test_added_activity_abstains_and_keeps_overlap(self):
        evidence = [(0, 1200, (1,)), (1200, 1450, (1, 2)), (1550, 1700, (2,))]
        cue = Cue(850, 1600, 1, .19)
        guarded = apply(evidence, [cue], .30)
        self.assertEqual(guarded, [(0, 850, (1,)), (850, 1200, (-1,)),
                                   (1200, 1450, (1, 2)), (1450, 1550, (-1,)),
                                   (1550, 1700, (2,))])
        self.assertEqual(apply(evidence, [cue])[0], evidence[0])
        self.assertEqual(apply(evidence, [cue], .10)[0], evidence[0])
        self.assertEqual(apply([], [Cue(0, 400)], .30), [(0, 400, (-1,))])

    def test_abstention_differs_from_new_track_or_missed_activity(self):
        from speech.short_bench import score
        ref = [(0, 500, "A")]
        labels = {1: "S1", 2: "S2"}
        spans = [(0, 550, (1,)), (550, 750, (-1,)), (750, 950, (2,))]
        result = score(spans, labels, {"S1": "A"}, (500, 1000), ref, "new")
        self.assertEqual(result["new_detected"], 450)
        self.assertEqual(result["new_false_link"], 50)
        self.assertEqual(result["new_unknown"], 200)
        self.assertEqual(result["new_unmapped_id"], 200)
        self.assertEqual(result["safe_events"], 1)

    def test_sidecar_preserves_anonymous_primary_evidence(self):
        from speech.short_voice import review_intervals, flag
        evidence = [(0, 1200, (1,))]
        guarded = apply(evidence, [Cue(850, 1350, 1, .2)], .30)
        intervals = review_intervals(evidence, guarded, {1: "S001"}, "test", 9000)
        self.assertEqual(intervals[1]["speaker"], "unknown")
        self.assertEqual(intervals[1]["original"], [dict(start_ms=9850, end_ms=10200,
                                                         track=1, speaker="S001")])
        row = dict(words=[dict(start_ms=9850, end_ms=9900)], review_reasons=[])
        flag(row, intervals)
        self.assertTrue(row["words"][0]["review"])
        self.assertIn("short_voice", row["review_reasons"])

    def test_reference_never_includes_candidate_or_overlaps(self):
        from speech.short_voice import disjoint_ranges
        timeline = [(0, 6400, (3,)), (6800, 7600, (3, 4)), (8000, 9900, (4,))]
        regions = [(900, 1500), (2400, 3500), (5200, 8800)]
        self.assertEqual(disjoint_ranges(timeline, regions),
                         {3: [(80, 720), (1680, 2220), (3680, 5020)], 4: [(8980, 9820)]})
