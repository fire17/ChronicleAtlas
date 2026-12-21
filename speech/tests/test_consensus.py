import unittest

from speech.consensus import CrossCheck
from speech.core import Turn, UNKNOWN


class CrossCheckTests(unittest.TestCase):
    def setUp(self):
        self.check = CrossCheck([(0, 3000, "S001"), (3000, 6000, "S002")],
                                [Turn(0, 2400, 2), Turn(2400, 6000, 1)])

    def word(self, start, speaker="S001"):
        return dict(start_ms=start, end_ms=start+250, speaker=speaker, text=" example",
                    attribution="assigned" if speaker != UNKNOWN else "boundary")

    def test_label_permutation_and_disagreement(self):
        self.assertEqual(self.check.mapping, {2: "S001", 1: "S002"})
        self.assertEqual(self.check.word(self.word(500))["speaker"], "S001")
        self.assertEqual(self.check.word(self.word(2600))["speaker"], UNKNOWN)
        self.assertEqual(self.check.word(self.word(2600))["cross_check"], "disagree")
        self.assertEqual(self.check.word(self.word(2270))["cross_check"], "secondary_uncertain")
        self.assertEqual(self.check.word(self.word(50, UNKNOWN))["speaker"], UNKNOWN)

    def test_unresolved_mapping_does_not_force_a_winner(self):
        merged = CrossCheck([(0, 1000, "S001"), (1000, 2000, "S002")], [Turn(0, 2000, 1)])
        self.assertEqual(merged.mapping, {})

    def test_never_overwrite_raw_or_reviewed_source(self):
        row = dict(id="test", text=" example", speaker="S001",
                   words=[self.word(2500)], kind="asr", verified=False)
        revised = self.check.row(row)
        self.assertEqual(revised["text"], row["text"])
        self.assertEqual(revised["speaker"], UNKNOWN)
        self.assertEqual(row["words"][0]["speaker"], "S001")
        with self.assertRaises(ValueError):
            self.check.row(dict(row, verified=True))
