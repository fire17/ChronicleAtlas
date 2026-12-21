import unittest

from speech.core import UNKNOWN
from speech.metrics import diarization
from speech.room_veto import challenge, withheld


class TemporalVetoTests(unittest.TestCase):
    def test_local_labels_may_reverse_but_unmatched_time_is_withheld(self):
        tracks = [(0, 1500, "A"), (1500, 3000, "B")]
        second = [(0, 1500, 1), (1500, 2200, 0), (2300, 3000, 0)]
        self.assertEqual(challenge(tracks, 0, 3000, second), [(2200, 2300)])
        self.assertEqual(challenge(tracks, 1250, 1750, []), [(1250, 1500), (1500, 1750)])

    def test_missing_evidence_cannot_fill_an_unknown_or_create_a_voice(self):
        tracks = [(0, 500, "A"), (500, 2500, UNKNOWN)]
        mask = challenge(tracks, 0, 2500, [(0, 2500, 0)])
        self.assertEqual(mask, [(0, 500)])
        self.assertTrue(all(name == UNKNOWN for _, _, name in withheld(tracks, mask)))

    def test_full_abstention_penalizes_each_simultaneous_speaker(self):
        tracks = [(0, 3000, "A"), (500, 1500, "B")]
        asserted = withheld(tracks, [(750, 1250)])
        self.assertEqual(sum(b-a for a, b, _ in asserted), 4000)
        error, _ = diarization(tracks, asserted)
        self.assertEqual(error["confusion_ms"], 1000)
        self.assertEqual(error["der"], .25)
        self.assertEqual(withheld(tracks, []), tracks)
