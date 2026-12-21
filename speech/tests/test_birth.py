import unittest

from speech.birth import Observation, aligned, compare, replay


class ShortBirth(unittest.TestCase):
    def test_agreement_needs_two_profiles_and_both_margins(self):
        self.assertTrue(aligned([.29, .1], [.34, .2]))
        self.assertFalse(aligned([.29, .1], [.2, .36]))
        self.assertFalse(aligned([.29, .1], [.38, .36]))
        self.assertFalse(aligned([.27, .23], [.36, .1]))
        self.assertFalse(aligned([.29], [.52]))

    def test_a_second_encoder_may_never_create_links(self):
        voice, other = (1., 0.), (0., 1.)
        seed = Observation(0, 0, 5000, voice, voice)
        query = Observation(0, 0, 1000, other, voice)
        original, _, _ = replay([seed], [query], "original")
        guarded, _, _ = replay([seed], [query], "cam")
        self.assertEqual(original["duplicate"], 1)
        self.assertEqual(guarded["unknown"], 1)
        self.assertEqual(guarded["correct"], 0)

    def test_delayed_and_lost_visitors_are_both_charged(self):
        a, b = (1., 0.), (0., 1.)
        prior = [Observation("a", 0, 5000, a, a)]
        first = Observation("b", 0, 1000, b, b)
        next_time = Observation("b", 5000, 8000, b, b)
        rows = {key: stats for key, stats, _, _ in compare(prior, [first])}
        self.assertEqual(rows["minimum"]["lost"], 1)
        full = {key: (stats, times) for key, stats, times, _ in compare(prior, [first, next_time])}
        self.assertEqual(full["minimum"][0]["later"], 1)
        self.assertEqual(full["minimum"][1], [8000])
        self.assertEqual(full["original"][1], [1000])
        self.assertEqual(full["cam"][1], [1000])

    def test_ambiguous_first_observation_does_not_block_the_empty_gallery(self):
        for rule in ("minimum", "novel", "cam"):
            row, _, _ = replay([], [Observation("a", 0, 1000, (1., 0.), (1., 0.))], rule)
            self.assertEqual(row["first"], 1)
