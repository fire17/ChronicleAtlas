import unittest

from speech.revisit import reconcile


class RevisitTests(unittest.TestCase):
    def test_changed_portion_only_and_source_intact(self):
        source = [(200, 1000, "unknown")]
        review = reconcile(source, [(400, 1300, "S001")])
        self.assertEqual(review, [(200, 400, "unknown"), (400, 1000, "S001")])
        self.assertEqual(source, [(200, 1000, "unknown")])

    def test_conflicting_identity_can_only_abstain(self):
        source = [(200, 1000, "S002")]
        fresh = [(150, 1300, "S001")]
        self.assertEqual(reconcile(source, fresh), source)
        self.assertEqual(reconcile(source, fresh, withhold_conflicts=True),
                         [(200, 1000, "unknown")])

    def test_overlap_or_short_support_cannot_resolve_an_unknown(self):
        source = [(200, 1000, "unknown"), (200, 800, "S001")]
        self.assertEqual(reconcile(source, [(200, 1000, "S002")]), source)
        self.assertEqual(reconcile(source[:1], [(500, 1000, "S002")]), source[:1])
