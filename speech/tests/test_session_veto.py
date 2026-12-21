import unittest

from speech.core import UNKNOWN
from speech.session_veto import Agreement


class SessionVetoTests(unittest.TestCase):
    def test_permuted_labels_are_allowed_but_later_drift_is_detected(self):
        link = Agreement()
        self.assertEqual(link.observe(0, 2000, [(0, 2000, "S1")], [(0, 2000, "S9")]), ([], []))
        primary = [(2000, 3000, "S1"), (3000, 3500, "S2"), (3500, 4000, UNKNOWN)]
        witness = [(2000, 3000, "S2"), (3000, 3500, "S9")]
        self.assertEqual(link.observe(2000, 4000, primary, witness),
                         ([(2000, 3500)], [(2000, 3500)]))

    def test_missing_companion_separates_strict_and_contradiction_only(self):
        link = Agreement()
        self.assertEqual(link.observe(0, 2000, [(0, 2000, "S2")], [(750, 1650, "S3")]),
                         ([], [(0, 750), (1650, 2000)]))
        self.assertEqual(link.observe(2000, 2500, [(2000, 2500, UNKNOWN)], [(2000, 2500, "S3")]),
                         ([], []))

    def test_ambiguous_or_replayed_file_does_not_advance_history(self):
        link = Agreement()
        with self.assertRaises(ValueError):
            link.observe(0, 1000, [(0, 1000, "S1"), (500, 600, "S2")], [(0, 900, "S1")])
        self.assertEqual(sum(link.cells), 0)
        link.observe(0, 1000, [(0, 1000, "S1")], [(0, 1000, "S2")])
        with self.assertRaises(ValueError):
            link.observe(0, 1000, [], [])
        self.assertEqual(sum(link.cells), 1000)

    def test_memory_is_bounded_across_ten_hours(self):
        link = Agreement()
        for at in range(0, 36_000_000, 30_000):
            end = at+30_000
            self.assertEqual(link.observe(at, end, [(at, end, "S32")], [(at, end, "S1")]), ([], []))
        self.assertEqual(len(link.cells), 32*32)
        self.assertLessEqual(max(link.cells), 120_000)
