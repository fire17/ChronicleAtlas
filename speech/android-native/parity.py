"""Run the same synthetic PCM through the pinned Linux C API and compare Android results."""
from __future__ import annotations

from array import array
import ctypes as ct
import json
import math
from pathlib import Path
import sys

from speech.stream_abi import Library, Handle, Samples, require


def reference(library, pcm):
    engine = Library(library)
    copy = engine.lib.nemo_speech_diar_frame_probs
    copy.argtypes = [Handle, Samples, ct.c_size_t]
    copy.restype = ct.c_int
    samples = (ct.c_float*(len(pcm)//4)).from_buffer_copy(pcm)
    with engine.model(Path("model.gguf"), chunk_frames=100) as model:
        with engine.session(model) as stream:
            for k in range(0, len(samples), 1280):
                data = ct.cast(ct.byref(samples, 4*k), Samples)
                require(engine.stream_push_f32(stream, data, min(1280, len(samples)-k), 16000))
            count = engine.finish(stream)
            scores = (ct.c_float*(count*8))()
            require(copy(stream, scores, len(scores)))
            return scores, engine.intervals(stream), engine.intervals(stream, lower_by=.20)


def main():
    if sys.byteorder != "little":
        raise RuntimeError("This benchmark requires little-endian Linux")
    samples = Path("probe.pcm").read_bytes()
    if len(samples) != 12*16000*4:
        raise ValueError("Expected the 12 second synthetic signal")
    expected, strict, loose = reference(sys.argv[1], samples)
    actual = array("f", Path("scores.f32").read_bytes())
    if len(expected) != len(actual):
        raise ValueError(f"Score count differs, {len(expected)} vs {len(actual)}")
    errors = [abs(a-b) for a, b in zip(expected, actual)]
    android = [tuple(map(int, line.split())) for line in Path("bounds.tsv").read_text().splitlines()]
    if not android or any(a < 0 or b > 12000 or a >= b or not 0 <= mask < 256 or risk not in (0,1)
                          for a, b, mask, risk in android):
        raise ValueError("Invalid Android bounds")
    if any(prev[1] > curr[0] for prev, curr in zip(android, android[1:])):
        raise ValueError("Overlapping Android partitions")

    def active(turns, at):
        return {int(tag[1:])-1 for a, b, tag in turns if a <= at < b}

    delta = 0
    for t in range(0, 12000):
        slots = active(strict, t)
        mask = sum(1 << k for k in slots)
        risk = int(len(slots) > 1 or len(active(loose, t)) > 1)
        got = next(((s, r) for a, b, s, r in android if a <= t < b), (0, 0))
        delta += got != (mask, risk)
    result = dict(scores=len(actual), mean_abs=sum(errors)/len(errors), max_abs=max(errors),
                  mismatched_ms=delta, compared_ms=12000)
    print("ANDROID_PARITY", json.dumps(result, allow_nan=False))
    if not all(map(math.isfinite, errors)) or result["mean_abs"] > .01 or delta > 240:
        raise ValueError("Android diverged beyond the 0.01 probability or 2% duration guard")


if __name__ == "__main__":
    main()
