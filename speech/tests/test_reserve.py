import unittest

from speech.reserve import Reserve


class ReserveTests(unittest.TestCase):
    def test_requires_disjoint_repetition(self):
        registry = Reserve()
        self.assertEqual(registry.assign({1: ([1, 0], 2000)})[1], "S001")
        candidate = {1: ([.4, .9165], 2000)}
        self.assertEqual(registry.assign(candidate)[1], "unknown")
        self.assertEqual(registry.assign(candidate)[1], "unknown")
        self.assertEqual(registry.assign(candidate)[1], "S002")
        self.assertEqual(registry.recovered, 1)

    def test_old_observations_expire(self):
        registry = Reserve()
        registry.assign({1: ([1, 0], 2000)})
        candidate = {1: ([.4, .9165], 2000)}
        registry.assign(candidate)
        for _ in range(30):
            registry.assign({})
        self.assertEqual(registry.assign(candidate)[1], "unknown")
