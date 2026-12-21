import unittest

from speech.core import Turn
from speech.mobile_stride import assign, disjoint


class MobileStrideTests(unittest.TestCase):
    def test_weak_or_occupied_profiles_abstain(self):
        profiles = []
        self.assertEqual(assign(profiles, [1, 0], set()), "S1")
        self.assertEqual(assign(profiles, [1, 0], {"S1"}), "unknown")
        self.assertEqual(assign(profiles, [.45, .89], set()), "unknown")
        self.assertEqual(assign(profiles, [0, 1], set()), "S2")
        self.assertEqual(assign(profiles, [1, 1], set()), "unknown")

    def test_rollover_span_join_matches_phone(self):
        turns = [Turn(0, 8000, 1), Turn(11999, 18000, 1), Turn(22000, 26000, 1)]
        self.assertEqual(disjoint(turns), [(0, 18000, (1,)), (22000, 26000, (1,))])

    def test_encoder_rejects_reused_output_even_when_tool_would_exit_success(self):
        from unittest.mock import Mock, patch
        from speech.archive_smoke import adts
        target = Mock()
        target.exists.return_value = True
        with patch("speech.archive_smoke.run") as encode:
            with self.assertRaises(FileExistsError):
                adts("input.wav", target)
            encode.assert_not_called()
