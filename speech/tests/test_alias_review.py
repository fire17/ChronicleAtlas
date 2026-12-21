import unittest

from speech.alias_review import Decision, projection, proposals, vote


class ReversibleAliases(unittest.TestCase):
    def candidate(self, *scores, risk=0., policy="repeat", blocked=()):
        rows = [vote(a, a+3000, scores, risk) for a in (0, 3000, 7500)]
        return proposals("anon", 3, rows, blocked, policy)

    def test_conflicts_or_weaker_overlap_can_veto(self):
        self.assertEqual(self.candidate(.63, .41, blocked=[(1, 0)]), ())
        self.assertEqual(self.candidate(.63, .41, risk=.5), ())
        self.assertEqual(self.candidate(.63, .41, risk=.21, policy="cautious"), ())
        proposal, = self.candidate(.63, .41, risk=.21)
        self.assertEqual(proposal.citations, ((0, 3000), (7500, 10500)))
        self.assertIsNone(vote(0, 3000, [.68, .38, .36], .0))

    def test_revision_replay_keeps_both_assignments(self):
        candidates = self.candidate(.43, .75)
        first = Decision(1, candidates[0], True)
        revoke = Decision(2, candidates[0], False)
        events = (first, revoke)
        self.assertEqual(projection("anon", 3, candidates, events, as_of=1), {1: 0})
        self.assertEqual(projection("anon", 3, candidates, events), {})
        self.assertEqual(first.proposal.pair, (0, 1))
        for session, generation in (("anon", 4), ("other", 3)):
            with self.assertRaises(ValueError):
                projection(session, generation, candidates, events)

    def test_no_chains_or_one_witness_acceptance(self):
        a, = self.candidate(.75, .43)
        b, = self.candidate(.1, .75, .43)
        once, = self.candidate(.75, .43, policy="once")
        with self.assertRaises(ValueError):
            projection("anon", 3, [a, b], [Decision(1, a, True), Decision(2, b, True)])
        with self.assertRaises(ValueError):
            projection("anon", 3, [once], [Decision(1, once, True)])
