import unittest

from speech.aac_profile_trial import packets
from speech.aac_profiles import Segment, Support, anchor, arrivals, attributions, intervals
from speech.core import UNKNOWN


class MatchedAudio(unittest.TestCase):
    def test_adts_parser_checks_last_packet_bounds(self):
        packet = bytes([255, 241, 0, 0, 1, 0, 0, 4])
        self.assertEqual(list(packets(packet+packet)), [packet, packet])
        with self.assertRaises(ValueError):
            list(packets(packet+packet[:-1]))

    def test_only_solo_regions_qualify_and_they_share_an_eight_second_cap(self):
        timeline = [(0, 14000, (1,)), (14000, 26000, (0, 1)), (26000, 110000, (0,)),
                    (110000, 170000, (0,))]
        self.assertEqual(list(intervals(timeline)), [(0, ((26000, 110000), (110000, 154000)))])

    def test_mixed_birth_does_not_establish_identity(self):
        truth = [(0, 700, ("a",)), (700, 1000, ("b",))]
        self.assertIsNone(anchor([(0, 16000)], 0, truth))
        self.assertEqual(anchor([(0, 11200)], 0, truth), "a")

    def test_first_id_uses_seal_time_and_later_birth_is_a_duplicate(self):
        blocks = [Segment(0, 10000, None), Segment(10000, 20000, None)]
        support = [Support(i, 0, ((0, 16000),), .01) for i in range(2)]
        index = [(i, 0, i, 1, 1, 100) for i in range(2)]
        _, owners, latency, counts = arrivals(blocks, support, index,
                                               [(0, 11000, ("a",))], [0., 0.])
        self.assertEqual(owners, {"S0": "a", "S1": "a"})
        self.assertEqual((latency["a"], counts["duplicate"], counts["short_duplicate"]),
                         (10000, 1, 1))

    def test_cannot_credit_a_different_voice_for_an_entrant(self):
        row = attributions([(300, 620, ("D",))],
                           [(300, 400, UNKNOWN), (400, 500, "S0"), (500, 620, "S1")],
                           {"S0": "A", "S1": None})
        self.assertEqual((row["brief_ms"], row["brief_foreign_ms"], row["brief_ambiguous_ms"]),
                         (320, 100, 120))
