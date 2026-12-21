import unittest
from speech.selective import agreement, offsets, targets


class Selective(unittest.TestCase):
    def test_only_long_files_with_known_solo_claims(self):
        spans = [(0, 6400, (1,)), (6400, 16000, (2, 3)), (16000, 32000, (4,))]
        self.assertEqual(targets(160000, spans, {1: 0}, [(0, 24000)]), [])
        self.assertEqual(targets(164000, spans, {1: 0}, [(0, 24000)]), [(0, 6400)])
        self.assertEqual(targets(164000, spans, {}, [(0, 24000)]), [])

    def test_limit_deduplicate_and_clip(self):
        masks = [(0, 3200), (6000, 10000), (11000, 19000), (160000, 176000)]
        candidates = targets(176000, [(0, 176000, (9,))], {9: 0}, masks)
        self.assertEqual(candidates, masks[1:])
        self.assertEqual(offsets(176000, candidates), [0, 500])
        self.assertEqual(agreement(candidates, [(7000, 13000), (170000, 200000)]),
                         [(7000, 10000), (170000, 176000)])
