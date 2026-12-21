"""Synthetic desktop decoder checks. No recording or export inputs."""
import hashlib
import io
import math
import os
from pathlib import Path
import shutil
import struct
import subprocess
import sys
import tempfile
from unittest import mock
import wave

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from portable.adts import AdtsIndex
from portable.review_server import Audio, launch

FFMPEG = shutil.which("ffmpeg")


def measure(wav):
    with wave.open(io.BytesIO(wav)) as clip:
        assert clip.getframerate() == 16000 and clip.getnchannels() == 1
        assert 14398 <= clip.getnframes() <= 14400
        body = clip.readframes(14400)
    pcm = [x[0] for x in struct.iter_unpack("<h", body)]
    core = pcm[1000:-1000]
    return math.sqrt(sum(x*x for x in core) / len(core))


def check(directory, rate):
    original = directory / "test.aac"
    # Most of this stream is quiet. The late excerpt contains a tone.
    subprocess.run([FFMPEG, "-v", "error", "-nostdin", "-y", "-f", "lavfi", "-i",
                    f"sine=frequency=500:duration=37:sample_rate={rate}",
                    "-af", "volume=0:enable='lt(t,30)'", "-c:a", "aac", "-f", "adts", str(original)],
                   check=True)
    data = original.read_bytes()
    index = AdtsIndex()
    for i in range(0, len(data), 53):
        index.feed(data[i:i+53])
    assert index.tail == b"" and index.rate == rate
    position, trim = index.seek(31_200)
    assert 0 < position < len(data)
    assert 1_000_000 <= trim < 10_000_000
    assert data[position] == 255
    assert index.seek(100) == (0, 100000)
    index.feed(b"truncated!")
    assert index.seek(31_200) == (0, 31_200_000)
    part = {"sessionId": "test", "part": 1, "basename": original.name, "bytes": len(data),
            "sha256": hashlib.sha256(data).hexdigest()}
    fd = os.open(directory, os.O_RDONLY | os.O_DIRECTORY)
    try:
        player = Audio(fd, FFMPEG)
        late = measure(player.render(part, 31_200, 900))
        early = measure(player.render(part, 18_000, 900))
        assert late > 1000 > early
    finally:
        os.close(fd)


with tempfile.TemporaryDirectory() as name:
    for sr in (16000, 24000, 44100, 48000):
        check(Path(name), sr)
for success in [True, False]:
    with mock.patch("webbrowser.open", return_value=success) as opener, mock.patch("builtins.print") as output:
        launch("http://127.0.0.1:12345/test/")
        opener.assert_called_once_with("http://127.0.0.1:12345/test/")
        assert output.call_count == (0 if success else 1)
print("Synthetic ADTS seek checks passed at 16, 24, 44.1 and 48 kHz.")
