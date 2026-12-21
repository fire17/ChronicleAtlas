"""Real CPU inference against generated speech. For GitHub-hosted CI only."""
from __future__ import annotations

import argparse
import os
import subprocess
import tempfile
import time
import wave
from pathlib import Path

from .adapter import Worker, windows
from .core import Registry

SCRIPT = [
    ("en-us+m3", "The train arrives at the station in twenty minutes."),
    ("en-gb+f3", "I will get a ticket and meet you at the platform."),
    ("en-us+m3", "Please remember to bring the blue suitcase with you."),
    ("en-gb+f3", "I have already put the suitcase in the car."),
]


def synthesize(path):
    with wave.open(str(path), "wb") as stream:
        for i, (voice, script) in enumerate(SCRIPT):
            tmp = path.with_name("single.wav")
            subprocess.run(["espeak-ng", "-v", voice, "-s", "144", "-w", str(tmp), script],
                           check=True)
            with wave.open(str(tmp), "rb") as item:
                if i == 0:
                    stream.setparams(item.getparams())
                assert item.getnchannels() == 1 and item.getsampwidth() == 2
                stream.writeframes(item.readframes(item.getnframes()))
                stream.writeframes(b"\0\0" * (item.getframerate() // 2))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--allow-download", action="store_true")
    parser.add_argument("--cache", default=os.environ.get("ATLAS_CACHE", "~/.cache/chronicle-atlas"))
    args = parser.parse_args()
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "conversation.wav"
        synthesize(path)
        worker = Worker(args.cache, model="tiny", language="en", beam=1,
                        allow_download=args.allow_download)
        start = time.perf_counter()
        registry = Registry()
        rows, turns, samples = [], [], 0
        for offset, audio in windows(path, 12):
            batch, intervals = worker.block(audio, "smoke", offset, registry)
            samples += len(audio)
            rows.extend(batch)
            turns.extend(intervals)
        seconds = samples / 16000
        elapsed = time.perf_counter() - start
        assert rows and turns and registry.profiles, "Missing ASR, turns or embeddings"
        assert all(0 <= r["start_ms"] < r["end_ms"] <= seconds * 1000 + 1 for r in rows)
        words = [word for row in rows for word in row["words"]]
        assert words and any(w["speaker"] != "unknown" for w in words)
        print(f"audio_seconds: {seconds:.2f}")
        print(f"inference_rtf: {elapsed / seconds:.3f}")
        print(f"synthetic_profiles: {len(registry.profiles)}")
        print(f"synthetic_turns: {len(turns)}")
        print(f"synthetic_words: {len(words)}")
        print(f"synthetic_coverage: {sum(w['speaker'] != 'unknown' for w in words)/len(words):.3f}")


if __name__ == "__main__":
    main()
