import unittest

from speech.anchor_waveform import chosen, compare, sequential


class WaveformPolicies(unittest.TestCase):
    a, b = (1., 0.), (0., 1.)

    def test_retain_chronological_order_and_all_if_ambiguous(self):
        self.assertEqual(chosen((self.a, self.b, self.a)), (0, 2))
        self.assertEqual(chosen((self.a, self.b, (1., 1.))), (0, 1, 2))

    def test_frozen_guest_probes_do_not_create_profiles(self):
        bank = {"owner": self.a}
        counts = compare(bank, "owner", "visitor", [("visitor", self.b), ("visitor", self.b),
                         ("owner", self.b), ("owner", None), ("visitor", self.a)])
        self.assertEqual(counts["guest_novel"], 2)
        self.assertEqual(counts["guest_link"], 1)
        self.assertEqual(counts["novel"], 1)
        self.assertEqual(counts["unknown"], 1)
        self.assertEqual(bank, {"owner": self.a})

    def test_open_set_first_entry_can_be_recognized_later(self):
        counts = sequential({"a": self.a}, [("b", self.b), ("b", self.b), ("c", self.b),
                                              ("d", None), ("a", self.b)])
        self.assertEqual(counts["first"], 1)
        self.assertEqual(counts["correct"], 1)
        self.assertEqual(counts["absent_wrong"], 1)
        self.assertEqual(counts["wrong"], 2)
        self.assertEqual(counts["unknown"], 1)
