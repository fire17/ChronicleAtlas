"""Compare open-set speaker linking with single and fused encoders on disjoint readers."""
from __future__ import annotations

import argparse
from collections import Counter
from itertools import combinations
from pathlib import Path
import tempfile
import time

from .core import cosine
from .embeddings import BACKENDS, encoder, extract, fetch_encoder, fuse
from .reader_extra import FILES as EXTRA
from .readers import sources
from .short_bench import excerpt
from .smoke import report


def conditions(readers):
    import numpy as np

    for i, takes in enumerate(readers):
        ref, test, other = (x[0] for x in takes)
        rng = np.random.default_rng(317+i)
        yield i, "reference", ref
        yield i, "clean", test
        # 300–3400 Hz passband and 8-bit quantization approximate a degraded channel.
        freq = np.fft.rfftfreq(len(other), 1/16000)
        limited = np.fft.irfft(np.fft.rfft(other) * ((freq >= 300) & (freq <= 3400)), n=len(other))
        yield i, "bandlimited", (np.round(limited * 127)/127).astype("float32")
        yield i, "quiet", (.24*other + rng.normal(0, .003, len(other))).astype("float32")
        for length in (720, 1100):
            yield i, f"short_{length}", excerpt(test, length)
        short = excerpt(other, 1100)
        interfering = excerpt(readers[(i+1) % len(readers)][1][0], 1100)
        yield i, "interrupted", short + .5*interfering


def collect(models, readers):
    vectors = {}
    times = Counter()
    duration = 0.
    for reader, condition, signal in conditions(readers):
        duration += len(signal)/16000
        for name, model in models.items():
            start = time.perf_counter()
            vectors[name, reader, condition] = extract(model, signal)
            times[name] += time.perf_counter()-start
    report("embedding_cost", dict(utterances=len(vectors)//len(models), seconds=duration,
                                  **{name+"_rtf": seconds/duration for name, seconds in times.items()}))
    return vectors


def attempts(vectors, backends):
    """Each test voice is known in one fold and absent from the other."""
    combined = {(i, condition): fuse([vectors[name, i, condition] for name in backends])
                for (first, i, condition) in vectors if first == backends[0]}
    for fold in (0, 1):
        gallery = {i: v for (i, c), v in combined.items() if c == "reference" and i % 2 == fold}
        for (i, condition), query in combined.items():
            if condition == "reference":
                continue
            scores = sorted(((cosine(query, ref), k) for k, ref in gallery.items()
                             if query is not None and ref is not None), reverse=True)
            best, predicted = scores[0] if scores else (-1., None)
            runner = scores[1][0] if len(scores) > 1 else -1.
            yield condition, i in gallery, i == predicted, best, best-runner


def measures(cases, threshold, margin):
    result = Counter()
    for condition, known, right, score, gap in cases:
        short = condition.startswith("short") or condition == "interrupted"
        assigned = score >= threshold + (.09 if short else 0) and gap >= margin
        if known:
            result.update(known=1, correct=int(assigned and right),
                          wrong=int(assigned and not right), nearest_correct=int(right))
        else:
            result.update(novel=1, false_link=int(assigned))
    return dict(result, known_correct=result["correct"]/result["known"],
                novel_false_link=result["false_link"]/result["novel"])


def calibrate(cases):
    """Choose the highest coverage operating point with zero observed training mistakes."""
    options = []
    for cutoff in range(30, 81, 2):
        for gap in (8, 12, 16, 20):
            result = measures(cases, cutoff/100, gap/100)
            if result["wrong"] + result["false_link"] == 0:
                options.append((result["correct"], cutoff, gap))
    if not options:
        return 1., 1.
    _, cutoff, gap = max(options)
    return cutoff/100, gap/100


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--allow-download", action="store_true", required=True)
    args = p.parse_args()
    print("LibriSpeech test-clean, Panayotov et al., CC BY 4.0. Anonymous open-set linking.")
    print("Oracle crops. Calibrate on eight readers. Freeze before evaluating twelve disjoint readers.")
    print("Interruption score uses the louder voice as reference. Overlap abstention remains separate.")
    with tempfile.TemporaryDirectory() as folder:
        root = Path(folder)
        models = {name: encoder(fetch_encoder(root, name, args.allow_download)) for name in BACKENDS}
        calibration = collect(models, sources(root))
        policies = []
        for count in range(1, len(BACKENDS)+1):
            for group in combinations(BACKENDS, count):
                threshold, margin = calibrate(list(attempts(calibration, group)))
                policies.append((group, threshold, margin))
        test = collect(models, sources(root, files=EXTRA))
        for group, cutoff, gap in policies:
            name = "+".join(group)
            rows = list(attempts(test, group))
            report(name + "_fixed", measures(rows, .50, .10))
            report(name + "_calibrated", dict(cutoff=cutoff, margin=gap, **measures(rows, cutoff, gap)))
            for key in sorted({row[0] for row in rows}):
                report(name + "_" + key, measures([r for r in rows if r[0] == key], cutoff, gap))


if __name__ == "__main__":
    main()
