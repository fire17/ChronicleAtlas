"""Measure duplicate-ID vetoes, lost entrants, time to first ID and per-query cost."""
from __future__ import annotations

import argparse
from collections import Counter, defaultdict
from pathlib import Path
import tempfile

from .anchor_robustness import reader_audio
from .anchor_waveform import encode, room_windows
from .anchor_windows import RATE, partition, timed
from .birth import Observation, compare
from .embeddings import encoder, fetch_encoder
from .meetings import clips
from .smoke import report

EXPECTED = {
    "room_test": ((140, 4, 32, 0, 0, 19, 4, 85), (34, 3, 26, 0, 0, 1, 3, 4)),
    "room_validation": ((166, 6, 36, 0, 0, 15, 6, 109), (42, 3, 39, 0, 0, 0, 3, 0)),
    "fresh_test": ((163, 4, 101, 0, 0, 11, 4, 47), (42, 3, 39, 0, 0, 0, 3, 0)),
    "fresh_validation": ((168, 8, 25, 0, 0, 18, 6, 119), (41, 4, 27, 0, 0, 1, 2, 11)),
}
KEYS = ("requests", "absent_requests", "correct", "wrong", "absent_wrong", "duplicate", "first", "unknown")


def embedded(main, extra, jar, examples):
    """Precompute the two possible embeddings once. Policy timing includes only required calls."""
    waves = [pcm for _, _, pcm in examples]
    rows = []
    for (target, begin, pcm), (vector, elapsed) in zip(examples, encode(main, jar, waves), strict=True):
        second, cost = timed(extra, pcm) if vector is not None else (None, 0.)
        rows.append(Observation(target, begin, begin+len(pcm)//16, vector, second, elapsed, cost))
    return rows


def natural(root, engines, shard, start):
    import numpy as np
    for pcm, truth in clips(root, True, shard=shard, start_s=start, end_s=start+180):
        gallery, requests = room_windows(pcm, truth)
        initial = embedded(*engines, [(who, 0, np.concatenate(parts)) for who, parts in gallery.items()])
        _, schedule = partition(truth)
        for kind, examples in requests.items():
            times = sorted(schedule[kind], key=lambda v: v[1])
            rows = [(owner, a, audio) for (owner, audio), (tag, a, b) in zip(examples, times, strict=True)
                    if owner == tag and b-a == len(audio)//16]
            if len(rows) != len(examples):
                raise ValueError("Unexpected window order")
            yield kind, initial, embedded(*engines, rows)


def arrivals(root, engines, further):
    """Each reader is absent once. Two separate utterances, a 1 s introduction and a 3 s return."""
    import numpy as np
    def center(pcm, seconds):
        a = (len(pcm)-seconds*RATE)//2
        return pcm[a:a+seconds*RATE]
    groups = reader_audio(root, further=further)
    gallery = embedded(*engines, [
        (i, 0, np.concatenate([center(parts[k], n) for k, n in enumerate((3, 3, 2))]))
        for i, parts in enumerate(groups)])
    intros = embedded(*engines, [(i, 0, center(items[3], 1)) for i, items in enumerate(groups)])
    returns = embedded(*engines, [(i, 5000, center(items[0], 3)) for i, items in enumerate(groups)])
    for i in range(len(groups)):
        # Never use the return utterance as a reference for the guest in this session.
        others = gallery[i+1:]+gallery[:i]
        for size in (3, 19):
            yield f"prior{size}", others[:size], [intros[i], returns[i]]


def summarize(label, sessions):
    import numpy as np
    scores, latencies, timings = defaultdict(Counter), defaultdict(list), defaultdict(list)
    for kind, initial, requests in sessions:
        for rule, stats, delay, costs in compare(initial, requests):
            scores[kind, rule].update(stats)
            latencies[kind, rule].extend(delay)
            timings[kind, rule].extend(costs)
    if label in EXPECTED:
        for i, kind in enumerate(("one", "three")):
            baseline = scores[kind, "original"]
            actual = tuple(baseline[k] for k in KEYS)
            if EXPECTED[label][i] != actual:
                raise ValueError(f"Baseline drift {label} {kind} actual {actual}")
    for key, stats in scores.items():
        name, rule = key
        delays, calls = latencies[key], timings[key]
        report(f"birth_{label}_{name}_{rule}", dict(
            **stats, first_median_ms=float(np.median(delays)) if delays else None,
            first_p95_ms=float(np.quantile(delays, .95)) if delays else None,
            call_p95_ms=float(np.quantile(calls, .95))*1000 if calls else None, service_s=sum(calls)))


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--allow-download", action="store_true", required=True)
    p.add_argument("--jar", required=True, type=Path)
    p.add_argument("--group", choices=("matched", "further", "heldout"), required=True)
    args = p.parse_args()
    print("AMI Consortium SDM and LibriSpeech validation, Panayotov et al., CC BY 4.0.")
    print("Frozen chronological baseline b2dbb29 and Actions 50749187658, shared Kotlin signal guard.")
    print("Arrival delay starts with first eligible solo query, ends at first valid ID issuance.")
    print("Absent people with no ID are censored and counted. Cost excludes model loading, gate and IPC.")
    print("Hard guard requires no lost or delayed valid arrivals and no increase in incorrect claims.")
    with tempfile.TemporaryDirectory() as directory:
        root = Path(directory)
        engines = (encoder(fetch_encoder(root, "wespeaker", True), threads=1),
                   encoder(fetch_encoder(root, "campplus", True), threads=1), args.jar.resolve(strict=True))
        if args.group != "heldout":
            further = args.group == "further"
            summarize("clean" if further else "other", arrivals(root, engines, further))
        start, sections = {
            "matched": (240, (("room_test", 2), ("room_validation", 3))),
            "further": (420, (("fresh_test", 1), ("fresh_validation", 4))),
            "heldout": (420, (("held_test", 2), ("held_validation", 5))),
        }[args.group]
        for name, shard in sections:
            print(f"{name} shard {shard%3}, first three sessions, {start}–{start+180}s.")
            summarize(name, natural(root, engines, shard, start))


if __name__ == "__main__":
    main()
