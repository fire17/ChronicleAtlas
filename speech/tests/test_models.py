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


class LanguagePolicyTests(unittest.TestCase):
    def test_weak_or_conflicting_signals_keep_raw_text(self):
        from types import SimpleNamespace
        from speech.language import annotate
        info = SimpleNamespace(language="en", language_probability=.55,
                               all_language_probs=[("en", .55), ("he", .4)])
        row = dict(text="שלום עולם", words=[{"probability": .14}], speaker="S001",
                   alignment="word")
        annotate(row, info, expected=["he", "ar"])
        self.assertEqual(row["text"], "שלום עולם")
        self.assertEqual(row["speaker"], "S001")
        self.assertEqual(row["language_hint"], "unknown")
        self.assertEqual(set(row["review_reasons"]),
                         {"uncertain_language", "unexpected_language", "script_mismatch", "weak_asr"})

    def test_forcing_language_does_not_fabricate_a_confidence(self):
        from speech.language import flags
        output = flags("שלום", None, forced="he")
        self.assertEqual(output["language_hint"], "he")
        self.assertIsNone(output["language_probability"])
        self.assertEqual(output["language_source"], "forced")

    def test_mixed_scripts_are_reviewable(self):
        from speech.language import flags
        output = flags("أهلا hello", None, forced="ar")
        self.assertEqual(output["language_hint"], "unknown")
        self.assertIn("multiple_scripts", output["language_review"])


class ModeTests(unittest.TestCase):
    def test_caller_can_decline_speaker_models(self):
        from unittest.mock import patch
        from speech.models import prepare
        with patch("speech.models.prepare_speakers", side_effect=AssertionError("Speaker model")):
            with patch("speech.models.prepare_asr", return_value="asr"):
                self.assertEqual(prepare("cache", mode="asr-only"), (None, None, "asr"))

    def test_caller_can_decline_asr_models(self):
        from unittest.mock import patch
        from speech.models import prepare
        with patch("speech.models.prepare_asr", side_effect=AssertionError("ASR model")):
            with patch("speech.models.prepare_speakers", return_value=("segment", "embedding")):
                self.assertEqual(prepare("cache", mode="diarization-only"),
                                 ("segment", "embedding", None))

    def test_no_speaker_state_loaded_when_disabled(self):
        from speech.__main__ import parser, run
        args = parser().parse_args(["transcribe", "sample.wav", "--mode", "asr-only",
                                    "--state", "private.state"])
        with self.assertRaisesRegex(ValueError, "ASR-only"):
            run(args)
