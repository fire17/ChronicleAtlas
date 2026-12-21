import unittest

from speech.room_stream import advance
from speech.stream_abi import require


class StreamClockTests(unittest.TestCase):
    def test_raw_frame_lag(self):
        lags = []
        advance(lags, 0, 160)
        advance(lags, 2, 640)
        self.assertEqual(lags, [30, 20])
        advance(lags, 4, 640)
        self.assertEqual(lags, [30, 20, 10, 0])

    def test_invalid_progress_fails(self):
        with self.assertRaises(ValueError):
            advance([30, 20], 1, 640)
        with self.assertRaises(ValueError):
            advance([], 100, 640)
        with self.assertRaises(RuntimeError):
            require(1)
