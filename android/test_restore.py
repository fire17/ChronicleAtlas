"""Run from the repository root with python -m unittest discover -s android."""
import hashlib
import json
from pathlib import Path
import tempfile
import unittest
from zipfile import ZipFile

from restore import InvalidArchive, millis, restore
from speech.timeline import source


def packet(payload):
    n = len(payload) + 7
    return bytes([0xff, 0xf1, 0x58, 64 | n >> 11, n >> 3 & 255, n << 5 & 255 | 31, 252]) + payload


class RestoreTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.folder = Path(temp.name) / "session"
        self.folder.mkdir()
        self.output = self.folder.parent / "restored.zip"
        self.one = packet(b"a") + packet(b"b" * 224)
        self.two = packet(b"z" * 4000)
        self.second = self.segment("b", self.two, 2, 1, 1_700_000_420_000)
        self.first = self.segment("a", self.one, 0, 2, 1_700_000_000_000)

    def segment(self, name, audio, start, frames, wall):
        item = dict(schema="chronicle.backup.segment.v1",
                    sessionId="00000000-0000-4000-b000-000000000001", sampleRate=24000,
                    samplesPerFrame=1024, startFrame=start, frames=frames,
                    startedAt=wall, offsetMs=millis(start), bytes=len(audio),
                    durationMs=millis(start + frames) - millis(start), audio=name + ".aac",
                    sha256=hashlib.sha256(audio).hexdigest())
        (self.folder / item["audio"]).write_bytes(audio)
        path = self.folder / (name + ".receipt.json")
        path.write_text(json.dumps(item))
        return path

    def reject(self, expected=None):
        with self.assertRaises(InvalidArchive):
            restore(self.folder, self.output, expected)
        self.assertFalse(self.output.exists())
        self.assertEqual([], list(self.output.parent.glob(".atlas-*")))

    def test_clock_and_audio_round_trip_to_speech_reader(self):
        (self.folder / "dangling.aac").write_bytes(b"incomplete")
        stats = restore(self.folder, self.output, expected_duration_ms=128)
        self.assertEqual(stats, dict(segments=2, durationMs=128,
                                     bytes=len(self.one + self.two), unreferencedAacFiles=1))
        with source(self.output) as (stream, timeline):
            self.assertEqual(stream.read(10_000), self.one + self.two)
            self.assertEqual(timeline.cuts, [85])
            evidence = timeline.stamp(dict(start_ms=84, end_ms=86))
            self.assertEqual(evidence["wall_start_ms"], 1_700_000_000_084)
            self.assertEqual(evidence["wall_end_ms"], 1_700_000_420_001)
            self.assertEqual(len(evidence["wall_spans"]), 2)
        with ZipFile(self.output) as archive:
            self.assertIsNone(archive.testzip())

    def test_duplicate_provider_names_must_agree(self):
        duplicate = self.segment("retry (1)", self.one, 0, 2, 1_700_000_000_123)
        self.reject()
        duplicate.write_text(json.dumps(dict(json.loads(self.first.read_text()),
                                               audio="retry (1).aac")))
        self.assertEqual(2, restore(self.folder, self.output)["segments"])

    def test_corruption_and_missing_tail(self):
        audio = self.folder / "b.aac"
        audio.write_bytes(self.two[:-1] + b"x")
        self.reject()
        self.second.unlink()
        self.reject(expected=128)
        self.assertEqual(85, restore(self.folder, self.output)["durationMs"])

    def test_reject_gaps_overlaps_mixed_sessions_and_bad_clocks(self):
        original = json.loads(self.second.read_text())
        for change in [dict(startFrame=1, offsetMs=42, durationMs=43),
                       dict(startFrame=3, offsetMs=128, durationMs=42), dict(offsetMs=1),
                       dict(sessionId="00000000-0000-4000-b000-000000000002"),
                       dict(sampleRate=48000), dict(frames=True), dict(frames=705),
                       dict(startedAt=0), dict(bytes=10000), dict(durationMs=42)]:
            with self.subTest(change=change):
                self.second.write_text(json.dumps(dict(original, **change)))
                self.reject()

    def test_paths_symlinks_and_repeated_keys(self):
        original = json.loads(self.first.read_text())
        for name in ["../audio.aac", "/private.aac", r"..\private.aac", "C:audio.aac", ".."]:
            self.first.write_text(json.dumps(dict(original, audio=name)))
            self.reject()
        self.first.write_text('{"frames":1,' + json.dumps(original)[1:])
        self.reject()
        self.first.write_text(json.dumps(original))
        audio = self.folder / original["audio"]
        moved = self.folder.parent / "outside.aac"
        audio.rename(moved)
        audio.symlink_to(moved)
        self.reject()

    def test_reject_invalid_adts_even_if_checksum_matches(self):
        for audio in [b"x" * 8, self.two[:-1], self.two + b"x"]:
            self.segment("b", audio, 2, 1, 1_700_000_420_000)
            self.reject()

    def test_never_overwrite_output(self):
        self.output.write_bytes(b"already here")
        with self.assertRaises(InvalidArchive):
            restore(self.folder, self.output)
        self.assertEqual(b"already here", self.output.read_bytes())


if __name__ == "__main__":
    unittest.main()
