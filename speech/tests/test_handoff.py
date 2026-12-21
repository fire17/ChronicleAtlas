import unittest

from speech.core import UNKNOWN
from speech.handoff import Handoff, PREFIX, align
from speech.room_handoff import returning


class EpochTests(unittest.TestCase):
    def test_handoff_matches_without_replaying_prefix(self):
        engine = Handoff("tail")
        rows, _ = engine.assign([], [(0, 2000, 3)], 0, 2000)
        self.assertEqual(rows, [(0, 2000, "P001")])
        engine.epoch = 1
        rows, mapping = engine.assign(
            [(250, 1750, "P001")],
            [(300, 1800, 7), (8500, 9800, 5), (10000, 13000, 7)], PREFIX, 3000)
        self.assertEqual(rows, [(0, 800, "P002"), (1000, 3000, "P001")])
        self.assertEqual(mapping[7], "P001")

    def test_conflicting_channel_stays_unassigned(self):
        labels = [(0, 1500, "A"), (1500, 3000, "B")]
        tracks = [(0, 4000, 1)]
        self.assertEqual(align(labels, tracks, 3000), ({}, {1}))
        rows, mapping = Handoff("exemplars").assign(labels, tracks, 3000, 1000)
        self.assertEqual(rows, [(0, 1000, UNKNOWN)])
        self.assertEqual(mapping, {})

    def test_return_metric_is_global_and_excludes_recent_speakers(self):
        truth = [(1000, 5000, "A"), (58000, 61000, "B"), (62000, 64000, "A")]
        output = [(1000, 5000, "S"), (58000, 61000, "T"), (62000, 64000, "U")]
        stats = returning(truth, output, 120000)
        self.assertEqual(stats["return_solo"], 2000)
        self.assertEqual(stats["return_assigned"], 2000)
        self.assertEqual(stats["return_correct"], 0)
