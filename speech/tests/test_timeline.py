import json
from pathlib import Path
from io import BytesIO
from unittest.mock import patch
import unittest
from zipfile import ZipFile

from speech.timeline import Timeline, source


def manifest():
    return dict(schema="chronicle.timeline.v1", sessionId="synthetic", audio="recording.aac",
                sampleRate=24000, samplesPerFrame=1024, durationMs=60074, bytes=20000,
                segments=[dict(startFrame=0, frames=704, offsetMs=0, durationMs=30037,
                               startedAt=100000, byteOffset=0, bytes=10000),
                          dict(startFrame=704, frames=704, offsetMs=30037, durationMs=30037,
                               startedAt=190000, byteOffset=10000, bytes=10000)])


class TimelineTests(unittest.TestCase):
    def test_pause_boundaries_and_nested_word(self):
        ledger = Timeline(manifest(), 20000)
        self.assertEqual(ledger.cuts, [30037])
        row = ledger.stamp(dict(start_ms=30000, end_ms=31000,
                                words=[dict(start_ms=30037, end_ms=30200)]))
        self.assertEqual(row["wall_start_ms"], 130000)
        self.assertEqual(row["wall_end_ms"], 190963)
        self.assertEqual(row["words"][0]["wall_start_ms"], 190000)
        self.assertEqual(row["wall_spans"][0]["wall_end_ms"], 130037)
        left = ledger.stamp(dict(start_ms=29999, end_ms=30037))
        self.assertEqual(left["wall_end_ms"], 130037)

    def test_corrupted_data_rejected(self):
        with self.assertRaises(ValueError):
            Timeline(manifest(), 19999)
        for key in ("offsetMs", "startFrame", "durationMs", "frames", "byteOffset", "bytes"):
            doc = manifest()
            doc["segments"][1][key] += 1
            with self.assertRaises(ValueError):
                Timeline(doc, 20000)

    def test_in_memory_zip_stream(self):
        buf = BytesIO()
        path = Path("synthetic.zip")
        with ZipFile(buf, "w") as archive:
            archive.writestr("timeline.json", json.dumps(manifest()))
            archive.writestr("recording.aac", bytes(20000))
        with patch("speech.timeline.ZipFile", side_effect=lambda _: ZipFile(buf)):
            with source(path) as (stream, ledger):
                self.assertFalse(stream.seekable())
                self.assertEqual(len(stream.read(17)), 17)
                self.assertEqual(ledger.session, "synthetic")
            with ZipFile(buf, "a") as archive:
                archive.writestr("../x", b"")
            with self.assertRaises(ValueError):
                with source(path):
                    pass
