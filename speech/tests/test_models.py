import unittest

from speech.multilingual import edits, tokens
from speech.nemotron import parse


class ModelAdapterTests(unittest.TestCase):
    def test_parse_native_output(self):
        rows = parse({"segments": [{"start": 1.125, "end": 2.875, "speaker": 4}]})
        self.assertEqual((rows[0].start_ms, rows[0].end_ms, rows[0].track), (1125, 2875, 4))
        with self.assertRaises(ValueError):
            parse({"segments": [{"start": 0, "end": 1, "speaker": 9}]})

    def test_multilingual_evaluation_normalization(self):
        self.assertEqual(tokens("שָׁלוֹם، مَرْحَبًا! Yes."), ["שלום", "مرحبا", "yes"])
        self.assertEqual(edits(tokens("ONE TWO three"), tokens("one too")), 2)
        self.assertEqual(edits("שלום", "שלום"), 0)
