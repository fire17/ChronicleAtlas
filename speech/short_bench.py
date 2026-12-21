"""Brief unknown interruptions vs familiar voices and non-speech controls."""
from __future__ import annotations

import argparse
from collections import Counter, defaultdict
from pathlib import Path
import tempfile
import time

from .adapter import Worker
from .core import UNKNOWN, Registry
from .metrics import diarization
from .readers import sources
from .reader_extra import FILES as EXTRA
from .short_voice import apply, inspect
from .smoke import report


def excerpt(audio, ms):
    """Take a contiguous speech-rich excerpt, independent of all model outputs."""
    import numpy as np
    n = min(ms*16, len(audio))
    energy = np.cumsum(np.pad(audio.astype("float64")**2, (1, 0)))
    i = int(np.argmax(energy[n:] - energy[:-n]))
    return audio[i:i+n]


def mixture(group, length, quiet, kind):
    import numpy as np
    rng = np.random.default_rng(7 + length)
    a, b, c = group
    left = excerpt(a[0][0], 4000)
    middle = excerpt(b[0][0], 4000)
    right = excerpt(a[2][0], 4000)
    gap = np.zeros((180 if quiet else 350)*16, dtype="float32")
    if kind == "control":
        tone = .04*np.sin(np.arange(length*16)*2*np.pi*440/16000)
        piece = (tone if quiet else rng.normal(0, .025, length*16)).astype("float32")
    else:
        piece = excerpt((c if kind == "new" else a)[1][0], length)
        if quiet:
            piece = piece * .38
    audio = np.concatenate((gap, left, gap, middle, gap, piece, gap, right, gap))
    if quiet:
        audio += rng.normal(0, .002, len(audio))
    i = len(gap)
    j = i + len(left) + len(gap)
    k = j + len(middle) + len(gap)
    m = k + len(piece) + len(gap)
    anchors = [(i//16, (i+len(left))//16, "A"), (j//16, (j+len(middle))//16, "B"),
               (m//16, (m+len(right))//16, "A")]
    return audio, anchors, (k//16, (k+len(piece))//16)


def score(timeline, labels, mapping, target, anchors, kind):
    a, b = target
    result = Counter()
    for s, e, tracks in timeline:
        overlap = max(0, min(e, b) - max(s, a))
        label = labels.get(tracks[0], UNKNOWN) if len(tracks) == 1 else UNKNOWN
        if kind == "new":
            result["new_detected"] += overlap
            if label in mapping:
                result["new_false_link"] += overlap
            elif label == UNKNOWN:
                result["new_unknown"] += overlap
            else:
                result["new_unmapped_id"] += overlap
        if kind == "same" and mapping.get(label) == "A":
            result["same_correct"] += overlap
        if kind == "control":
            result["control_false"] += overlap
        for left, right, truth in anchors:
            if mapping.get(label) == truth:
                result["anchor_correct"] += max(0, min(e, right) - max(s, left))
    result[kind + "_total"] = b-a
    result["anchor_total"] = sum(e-s for s, e, _ in anchors)
    if kind == "new":
        result["new_count"] = 1
        result["safe_events"] = int(result["new_detected"] >= (b-a)/2 and
                                    result["new_false_link"] <= (b-a)*.1)
    return result


def measures(stats):
    return dict(novel_events=stats["new_count"], retained_without_merge=stats["safe_events"],
                novel_recall=stats["new_detected"]/stats["new_total"],
                novel_false_link=stats["new_false_link"]/stats["new_total"],
                novel_unknown=stats["new_unknown"]/stats["new_total"],
                novel_unmapped_id=stats["new_unmapped_id"]/stats["new_total"],
                familiar_correct=stats["same_correct"]/stats["same_total"],
                anchor_correct=stats["anchor_correct"]/stats["anchor_total"],
                non_speech_activation=stats["control_false"]/stats["control_total"])


def evaluate(worker, readers, batch, independent=False):
    results = defaultdict(Counter)
    guard_s = diar_s = audio_s = 0.
    for j in range(0, len(readers), 2):
        group = [readers[(j+k) % len(readers)] for k in range(3)]
        for length in (320, 640, 1100):
            for quiet in (False, True):
                for kind in ("new", "same", "control"):
                    audio, anchors, target = mixture(group, length, quiet, kind)
                    audio_s += len(audio)/16000
                    t = time.perf_counter()
                    turns, timeline, obs = worker.observe(audio)
                    labels = Registry().assign(obs)
                    diar_s += time.perf_counter() - t
                    intervals = [(s.start_ms, s.end_ms, labels.get(s.track, UNKNOWN)) for s in turns]
                    # Shared anonymous-ID permutation from long anchors alone.
                    _, mapping = diarization(anchors, intervals)
                    t = time.perf_counter()
                    cues = inspect(worker, audio, timeline, obs, labels, independent=independent)
                    guard_s += time.perf_counter() - t
                    for name, spans in (("primary", timeline), ("vad", apply(timeline, cues)),
                                        ("guard", apply(timeline, cues, .30))):
                        counts = score(spans, labels, mapping, target, anchors, kind)
                        for key in ("all", "quiet" if quiet else "clear", str(length)):
                            results[f"{key}_{name}"].update(counts)
    for key, counts in results.items():
        report(f"{batch}_{key}", measures(counts))
    report(batch + "_cost", dict(audio_seconds=audio_s, diarizer_rtf=diar_s/audio_s,
                                 extra_guard_rtf=guard_s/audio_s))


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--allow-download", action="store_true", required=True)
    p.add_argument("--additional", action="store_true", help="Use the independent 12-reader batch")
    p.add_argument("--independent", action="store_true", help="Exclude interruptions from comparisons")
    args = p.parse_args()
    print("LibriSpeech test-clean, Panayotov et al., CC BY 4.0. Simulated brief interruptions.")
    print("Control excerpts are synthetic tones or noise. Speech boundaries are inferred.")
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        worker = Worker(root, mode="diarization-only", allow_download=args.allow_download)
        evaluate(worker, sources(root, EXTRA) if args.additional else sources(root),
                 "additional" if args.additional else "initial", independent=args.independent)


if __name__ == "__main__":
    main()
