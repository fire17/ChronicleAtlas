"""Validate Android exports and map media milliseconds to capture wall time."""
from __future__ import annotations

from bisect import bisect_right
from contextlib import contextmanager
from dataclasses import dataclass
import json
from pathlib import Path
from zipfile import ZipFile

MAX_MANIFEST = 32 * 1024 * 1024


@dataclass(frozen=True)
class Segment:
    offset: int
    duration: int
    start: int


def positive(obj, key, minimum=0):
    x = obj.get(key)
    if type(x) is not int or x < minimum:
        raise ValueError(f"Invalid timeline {key}")
    return x


class Timeline:
    def __init__(self, document, audio_size):
        if (not isinstance(document, dict) or document.get("schema") != "chronicle.timeline.v1"
                or document.get("audio") != "recording.aac" or document.get("sampleRate") != 24000
                or document.get("samplesPerFrame") != 1024):
            raise ValueError("Unsupported Android archive schema")
        self.session = document.get("sessionId")
        segments = document.get("segments")
        if not isinstance(self.session, str) or not self.session or not isinstance(segments, list) or not segments:
            raise ValueError("Missing session or segments")
        self.offsets, self.segments, self.cuts = [], [], []
        frames = length = end = 0
        for part in segments:
            if not isinstance(part, dict):
                raise ValueError("Invalid segment")
            if (positive(part, "startFrame") != frames or positive(part, "byteOffset") != length or
                    positive(part, "offsetMs") != end):
                raise ValueError("Discontinuous segment index")
            count = positive(part, "frames", 1)
            size = positive(part, "bytes", 1)
            if count > 704 or not 8 * count <= size <= 8191 * count:
                raise ValueError("Impossible ADTS segment dimensions")
            wall = positive(part, "startedAt", 1)
            frames += count
            length += size
            duration = frames * 1024 * 1000 // 24000 - end
            if positive(part, "durationMs", 1) != duration:
                raise ValueError("Incorrect media duration")
            if self.segments:
                last = self.segments[-1]
                if abs(wall - last.start - last.duration) > 1:
                    self.cuts.append(end)
            self.segments.append(Segment(end, duration, wall))
            self.offsets.append(end)
            end += duration
        if (positive(document, "durationMs") != end or positive(document, "bytes") != length
                or length != audio_size):
            raise ValueError("Manifest totals disagree with recording")
        self.duration = end

    def stamp(self, row):
        """Apply half-open bounds, so a turn ending at pause never includes the pause."""
        start, end = row["start_ms"], row["end_ms"]
        if not 0 <= start <= end <= self.duration + 1:
            raise ValueError("Media interval outside capture")
        i = bisect_right(self.offsets, start) - 1
        segment = self.segments[i]
        row["wall_start_ms"] = segment.start + start - segment.offset
        j = bisect_right(self.offsets, max(start, end - 1)) - 1
        segment = self.segments[j]
        row["wall_end_ms"] = segment.start + end - segment.offset
        if i != j:
            parts = []
            for s in self.segments[i:j+1]:
                a, b = max(start, s.offset), min(end, s.offset + s.duration)
                parts.append(dict(start_ms=a, end_ms=b, wall_start_ms=s.start + a - s.offset,
                                  wall_end_ms=s.start + b - s.offset))
            row["wall_spans"] = parts
        for word in row.get("words", []):
            self.stamp(word)
        return row


class ForwardStream:
    """Prevent media length probing from seeking across a multi-hour ZIP entry."""

    def __init__(self, fp):
        self.fp = fp

    def read(self, length):
        return self.fp.read(length)

    def seekable(self):
        return False


@contextmanager
def source(path, manifest=None):
    """Yield a stream for PyAV and an optional Android media clock. Never extract ZIPs."""
    path = Path(path)
    if path.suffix.lower() == ".zip":
        if manifest is not None:
            raise ValueError("A ZIP includes its own timeline")
        with ZipFile(path) as archive:
            if sorted(archive.namelist()) != ["recording.aac", "timeline.json"]:
                raise ValueError("Expected only timeline.json and recording.aac")
            if archive.getinfo("timeline.json").file_size > MAX_MANIFEST:
                raise ValueError("Timeline too large")
            size = archive.getinfo("recording.aac").file_size
            metadata = Timeline(json.loads(archive.read("timeline.json")), size)
            with archive.open("recording.aac") as stream:
                yield ForwardStream(stream), metadata
        return
    if manifest is not None:
        if path.suffix.lower() != ".aac" or manifest.stat().st_size > MAX_MANIFEST:
            raise ValueError("Pass a supported Android AAC file and timeline")
        metadata = Timeline(json.loads(manifest.read_bytes()), path.stat().st_size)
    else:
        metadata = None
    with path.open("rb") as stream:
        yield stream, metadata
