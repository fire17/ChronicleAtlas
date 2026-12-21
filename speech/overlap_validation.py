"""Fixed two-speaker policy on disjoint readers with delayed starts and level changes."""
from __future__ import annotations

import argparse
from collections import Counter
from pathlib import Path
import tempfile
import time

from .adapter import RATE, Worker
from .core import Registry, UNKNOWN
from .overlap import Separator, assignments, candidates, decode_voice, targets, usable
from .overlap_bench import error, quality
from .probes import embedding
from .reader_extra import FILES
from .readers import sources
from .smoke import report


def detection(timeline, start, stop):
    """Sources and detected windows are half-open millisecond intervals."""
    true_ms = false_ms = 0
    for a, b, _ in targets(timeline):
        common = max(0, min(stop, b) - max(start, a))
        true_ms += common
        false_ms += b - a - common
    return Counter(detected_ms=true_ms, missed_ms=stop - start - true_ms,
                   excess_ms=false_ms)


def pair(worker, separator, left, right, index):
    import numpy as np

    def recognize(signal):
        return " ".join(s.text for s in decode_voice(worker, signal))

    noisy = bool(index % 2)
    delay = 1000 if noisy else 350
    a, ar = left[0]
    b, br = right[0]
    b = np.pad(b * (.5 if noisy else 1.), (delay * 16, 0))
    n = max(len(a), len(b))
    stop = min(len(a), len(b)) // 16
    assert delay < stop and n <= RATE * 10
    a = np.pad(a, (0, n - len(a)))
    b = np.pad(b, (0, n - len(b)))
    mixture = a + b
    if noisy:
        mixture += np.random.default_rng(350 + index).normal(0, .003, n)
    _, timeline, observations = worker.observe(mixture)
    counts = detection(timeline, delay, stop)
    any_target = counts["detected_ms"] + counts["excess_ms"] > 0

    # Separating a whole known clip measures capacity and the cost of missing it.
    # The real CLI instead crops around detected intervals and emits review rows.
    start = time.perf_counter()
    channels = separator.separate(mixture)
    cost_ms = round((time.perf_counter() - start) * 1000)
    base, words = error([ar, br], [recognize(mixture), ""])
    eligible = usable(channels)
    tracks = [recognize(signal) for signal in channels] if eligible else ["", ""]
    after, _ = error([ar, br], tracks)
    truth = max((quality(a, x) + quality(b, y), order) for x, y, order in
                [(channels[0], channels[1], ["A", "B"]), (channels[1], channels[0], ["B", "A"])])[1]
    profiles = {"A": embedding(worker, left[1][0]), "B": embedding(worker, right[1][0])}
    labels = assignments(profiles, [embedding(worker, c) for c in channels]) if eligible else []
    anonymous = Registry().assign(observations)
    rows = list(candidates(worker, separator, mixture, "probe", 0, timeline,
                           anonymous, observations))
    assert all(r["requires_review"] and not r["verified"] for r in rows)

    # Different utterance of a single known reader. Measure energy false splits
    # even if diarization would have suppressed them in the actual CLI.
    solo = left[2][0]
    _, control, _ = worker.observe(solo)
    counts.update(dict(
        pairs=1, words=words, mixture_errors=base, separated_errors=after,
        gated_clip_errors=after if any_target and eligible else base,
        triggered=int(any_target), duration_ms=n // 16, separation_ms=cost_ms,
        emitted=int(bool(rows)), review_words=sum(len(r["words"]) for r in rows),
        review_assigned=sum(len(r["words"]) for r in rows if r["speaker"] != UNKNOWN),
        assigned_channels=sum(x != UNKNOWN for x in labels),
        correct_channels=sum(x == y for x, y in zip(labels, truth)),
        single_voice_triggers=int(bool(list(targets(control)))),
        single_voice_energy_splits=int(usable(separator.separate(solo)))))
    return counts


def metrics(counts):
    true_ms = counts["detected_ms"]
    return dict(counts, mixture_cpwer=counts["mixture_errors"] / counts["words"],
                separated_cpwer=counts["separated_errors"] / counts["words"],
                gated_clip_cpwer=counts["gated_clip_errors"] / counts["words"],
                recall=true_ms / (true_ms + counts["missed_ms"]),
                precision=true_ms / max(1, true_ms + counts["excess_ms"]),
                separator_rtf=counts["separation_ms"] / counts["duration_ms"])


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--allow-download", action="store_true", required=True)
    args = p.parse_args()
    print("LibriSpeech test-clean, Panayotov et al., CC BY 4.0. Synthesized overlap.")
    print("Oracle and detector-triggered full clips. Local CLI candidate emission scored separately.")
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        readers = sources(root, files=FILES)
        assert len(readers) == 12
        worker = Worker(root, model="tiny", language="en", beam=1, allow_download=args.allow_download)
        separator = Separator(root, allow_download=True)
        totals = [Counter(), Counter()]
        for i in range(6):
            counts = pair(worker, separator, readers[i], readers[i+6], i)
            report(f"delayed_{i + 1}", metrics(counts))
            totals[i % 2].update(counts)
        report("delayed_level", metrics(totals[0]))
        report("delayed_quiet_noise", metrics(totals[1]))
        report("delayed_total", metrics(totals[0] + totals[1]))


if __name__ == "__main__":
    main()
