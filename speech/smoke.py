"""Real CPU inference against generated speech. For GitHub-hosted CI only."""
from __future__ import annotations

import argparse
import json
import os
import subprocess
import tempfile
import time
import wave
from pathlib import Path

from .adapter import Worker, windows
from .core import Registry
from .metrics import attributed_words, diarization, word_error_rate
from .probes import pause_probe, speaker_probe, register_probe, pauses, pitch

SCRIPT = [
    ("en-us+m3", "The train arrives at the station in twenty minutes."),
    ("en-gb+f3", "I will get a ticket and meet you at the platform."),
    ("en-us+m3", "Please remember to bring the blue suitcase with you."),
    ("en-gb+f3", "I have already put the suitcase in the car."),
]


def synthesize(path, script):
    import numpy as np

    reference = []
    pos = 0
    with wave.open(str(path), "wb") as stream:
        for i, (voice, line) in enumerate(script):
            tmp = path.with_name("single.wav")
            subprocess.run(["espeak-ng", "-v", voice, "-s", "144", "-w", str(tmp), line],
                           check=True)
            with wave.open(str(tmp), "rb") as item:
                if i == 0:
                    stream.setparams(item.getparams())
                assert item.getnchannels() == 1 and item.getsampwidth() == 2
                rate = item.getframerate()
                signal = item.readframes(item.getnframes())
                audible = np.flatnonzero(np.abs(np.frombuffer(signal, dtype="<i2")) > 32)
                a, b = int(audible[0]), int(audible[-1]) + 1
                reference.append(((pos + a) * 1000 // rate, (pos + b) * 1000 // rate, voice))
                stream.writeframes(signal)
                stream.writeframes(b"\0\0" * (rate // 2))
                pos += item.getnframes() + rate // 2
    return reference


def trial(worker, path, reference, script, window, threshold=.5, probe=None):
    worker.set_threshold(threshold)
    registry = Registry()
    rows, turns, samples = [], [], 0
    start = time.perf_counter()
    for offset, audio in windows(path, window):
        batch, intervals = worker.block(audio, "smoke", offset, registry, probe=probe)
        samples += len(audio)
        rows.extend(batch)
        turns.extend(intervals)
    seconds = samples / 16000
    elapsed = time.perf_counter() - start
    assert all(0 <= r["start_ms"] < r["end_ms"] <= seconds * 1000 + 1 for r in rows)
    words = [word for row in rows for word in row["words"]]
    predicted = [(r["start_ms"], r["end_ms"], r["speaker"]) for r in turns]
    errors, mapping = diarization(reference, predicted)
    recognized = " ".join(r["text"] for r in rows)
    return dict(audio_seconds=seconds, inference_rtf=elapsed / seconds,
                reference_voices=len({t[2] for t in reference}),
                profiles=len(registry.profiles), turns=len(turns), words=len(words),
                wer=word_error_rate(" ".join(line for _, line in script), recognized),
                **errors, **attributed_words(words, reference, mapping))


def report(key, values):
    metrics = {k: round(v, 4) if isinstance(v, float) else v for k, v in values.items()}
    print(f"{key}: {json.dumps(metrics)}", flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--allow-download", action="store_true")
    parser.add_argument("--cache", default=os.environ.get("ATLAS_CACHE", "~/.cache/chronicle-atlas"))
    args = parser.parse_args()
    with tempfile.TemporaryDirectory() as tmp:
        import numpy as np
        path = Path(tmp) / "conversation.wav"
        worker = Worker(args.cache, model="tiny", language="en", beam=1,
                        allow_download=args.allow_download)
        print("Synthetic diagnostic only. One generated dialogue and a single-voice control.")
        for case, script in [("dialogue", SCRIPT), ("solo", [(SCRIPT[0][0], s) for _, s in SCRIPT])]:
            reference = synthesize(path, script)
            audio = np.concatenate([block for _, block in windows(path)])
            report(f"{case}_oracle_separation", speaker_probe(worker, audio, reference))
            report(f"{case}_pause_pitch", {str(i): pitch(audio[a * 16:b * 16])
                                          for i, (a, b) in enumerate(pauses(audio))})
            for name, window, threshold, probe in (
                ("baseline", 12, .50, None),
                ("long", 24, .50, None),
                ("register", 24, .50, register_probe),
                ("pause", 24, .50, pause_probe),
            ):
                stats = trial(worker, path, reference, script, window, threshold, probe)
                report(f"{case}_{name}", stats)
                if name == "baseline" and case == "dialogue":
                    assert stats["words"] and stats["turns"] and stats["assigned_words"], stats


if __name__ == "__main__":
    main()
