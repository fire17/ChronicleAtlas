import unittest

from speech.entry_fixtures import PREVIOUS, SCHEDULE
from speech.epoch_policy import EpochIndex, owner_counts


class EpochPolicyTests(unittest.TestCase):
    def test_conflicting_embedding_neither_reassigns_nor_contaminates_prior(self):
        fresh, pinned, supported = [EpochIndex(name) for name in ("per_file", "pinned", "supported")]
        for index in (fresh, pinned, supported):
            self.assertEqual(index.accept([(0, [1., 0.]), (1, [0., 1.])]), {0: "S1", 1: "S2"})
        poison = [(0, [.1, .995])]
        self.assertEqual(fresh.accept(poison), {0: "S2"})
        self.assertEqual(fresh.stats["drift"], 1)
        self.assertEqual(fresh.stats["reuse"], 1)
        self.assertEqual(pinned.accept(poison)[0], "S1")
        snapshot = [v.copy() for v in supported.profiles]
        self.assertEqual(supported.accept(poison), {})
        self.assertEqual(supported.accept([]), {})
        self.assertEqual(supported.profiles, snapshot)
        self.assertEqual(supported.accept([(0, [1., 0.])]), {0: "S1"})
        supported.reset()
        self.assertEqual(supported.accept(poison), {0: "S2"})

    def test_departed_owner_and_newcomer_use_introduction_only(self):
        intro = [(0, 2000, "A"), (3000, 5000, "B"), (6000, 8000, "C")]
        truth = intro + [(44000, 44320, "D"), (50000, 52000, "A"), (51000, 51640, "D"),
                         (74000, 88000, "D"), (104300, 106900, "C")]
        guesses = intro + [(44000, 44320, "B"), (50000, 52000, "C"),
                           (74000, 88000, "B"), (104300, 106900, "C")]
        stats = owner_counts(truth, guesses, [(51000, 51640)], delay=0)
        self.assertEqual(stats["trusted"], 3)
        self.assertEqual(stats["entrant_prior"], 14320)
        self.assertEqual(stats["any_merge"], 1)
        self.assertEqual(stats["short_prior"], 320)
        self.assertEqual(stats["ghost"], 1360)
        self.assertEqual(stats["interrupt_overlap"], 640)
        self.assertEqual(stats["interrupt_exposed"], 0)
        self.assertEqual(stats["return_correct"], 2600)

    def test_previous_readers_excluded_and_mix_budget_is_bounded(self):
        self.assertEqual(len(PREVIOUS), 40)
        for role in "ABCD":
            self.assertLessEqual(sum(b-a for a, b, r in SCHEDULE if r == role), 50_000)
        self.assertFalse(any(r == "C" and 30_000 <= a < 104_300 for a, _, r in SCHEDULE))
