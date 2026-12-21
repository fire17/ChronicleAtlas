import unittest

from speech.room_packets import METHODS, chunks


class PacketTests(unittest.TestCase):
    def test_no_gaps_at_short_tail(self):
        for mode in METHODS:
            for n in (0, 1, 2560, 16000, 123456):
                seen = 0
                for start, end in chunks(n, mode):
                    self.assertEqual(start, seen)
                    self.assertTrue(1 <= end-start <= 16000)
                    seen = end
                self.assertEqual(seen, n)

    def test_aligned_hits_cadence(self):
        endpoints = {end//16 for _, end in chunks(1_000_000, "aligned")}
        self.assertTrue({8160, 16160, 24160}.issubset(endpoints))
