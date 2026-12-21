import unittest

from speech.core import Turn
from speech.signal_environment import dominant, schedule, trace


class Environment(unittest.TestCase):
    def test_sources_have_separate_takes_and_distinct_readers(self):
        plan = schedule(20)
        self.assertEqual(len(plan), 40)
        self.assertEqual(len({(source, take) for _, take, source in plan}), 40)
        self.assertEqual(len({(reader, source) for reader, _, source in plan}), 40)

    def test_dominant_uses_solo_ranges_and_counts_other_eligible_slots(self):
        self.assertEqual(dominant([Turn(0, 32000, 1), Turn(10000, 23000, 2)]),
                         ([(0, 10000), (23000, 32000)], 1))
        self.assertEqual(dominant([Turn(0, 15999, 1)]), ([], 0))
        self.assertEqual(dominant([Turn(0, 16000, 1), Turn(16000, 33000, 2)]),
                         ([(16000, 33000)], 2))

    def test_background_never_gets_a_correct_link(self):
        x, y = (1., 0.), (0., 1.)
        refs = [x]
        result = trace(refs, [x, y, y, y], [None]*4, [True, True, False, True])
        self.assertEqual(result, dict(accepted=3, new=1, confirmed=0, wrong=2, unknown=0))
        self.assertEqual(refs, [x])
