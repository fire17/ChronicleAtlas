"""Seeded speaker-link benchmark. These are vectors, never acoustic DER or WER."""
from __future__ import annotations

import argparse
from collections import Counter
from random import Random
from statistics import mean

from .core import Registry, UNKNOWN, cosine, unit


def fixture(seed, windows=180, dims=64):
    """Return noisy speaker clusters with shuffled local indexes and device drift."""
    rng = Random(seed)

    def direction():
        return unit(rng.gauss(0, 1) for _ in range(dims))

    def mix(x, y, amount):
        return unit(a + amount * b for a, b in zip(x, y))

    voices = [direction() for _ in range(6)]
    # Two similar voices and a third speaker who leaves, plus a few short callers.
    voices[1] = mix(voices[1], voices[0], .69)
    channel = direction()
    for i in range(windows):
        if i % 30 == 0:
            channel = direction()
        people = [p for p in range(3 if i < windows // 2 else 2) if rng.random() < .78]
        if i % 17 == 0:
            people.append(3 + (i // 17) % 3)
        rng.shuffle(people)
        observations = {}
        for track, person in enumerate(people):
            ms = rng.randint(400, 5300 if person < 3 else 1700)
            spectrum = mix(voices[person], channel, .19)
            noise = .38 + 500 / ms + rng.random() * .25
            observations[track] = (mix(spectrum, direction(), noise), ms)
        yield people, observations


class LastMatch:
    """Reference online nearest-centroid policy with last-observation updates."""

    def __init__(self):
        self.vectors = []

    def assign(self, observations):
        labels = {}
        for track, (v, _) in observations.items():
            best, i = max(((cosine(v, p), i) for i, p in enumerate(self.vectors)),
                          default=(-1, None))
            if best >= .5:
                self.vectors[i] = v
            else:
                i = len(self.vectors)
                self.vectors.append(v)
            labels[track] = f"S{i + 1:03d}"
        return labels


def pair_count(counter):
    return sum(n * (n - 1) // 2 for n in counter.values())


def score(records):
    """Every abstention counts against recall and against assigned coverage."""
    records = list(records)
    assigned = [(p, tag) for p, tag in records if tag != UNKNOWN]
    reference = pair_count(Counter(p for p, _ in records))
    predicted = pair_count(Counter(tag for _, tag in assigned))
    correct = pair_count(Counter(assigned))
    return dict(link_f1=2 * correct / max(1, reference + predicted),
                false_link_rate=(predicted - correct) / max(1, predicted),
                coverage=len(assigned) / max(1, len(records)),
                records=len(records),
                profiles=len(set(tag for _, tag in assigned)))


def evaluate(tracker, data):
    results = []
    for people, observations in data:
        labels = tracker.assign(observations)
        results.extend((p, labels.get(i, UNKNOWN)) for i, p in enumerate(people))
    return score(results)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--windows", type=int, default=180)
    parser.add_argument("--sweep", action="store_true",
                        help="Macro averages over 16 public seeds and 3 recording lengths")
    args = parser.parse_args()
    if args.windows < 1:
        parser.error("Use positive --windows")
    if args.sweep:
        for label, factory in [("baseline", LastMatch), ("candidate", Registry)]:
            runs = [evaluate(factory(), fixture(seed, size))
                    for size in (40, 180, 750) for seed in range(1, 17)]
            for metric in runs[0]:
                print(f"{label}_mean_{metric}: {mean(m[metric] for m in runs):.6f}")
            print(f"{label}_worst_false_link_rate: {max(m['false_link_rate'] for m in runs):.6f}")
            print(f"{label}_worst_link_f1: {min(m['link_f1'] for m in runs):.6f}")
        return
    for label, tracker in [("baseline", LastMatch()), ("candidate", Registry())]:
        metrics = evaluate(tracker, fixture(args.seed, args.windows))
        for metric, value in metrics.items():
            print(f"{label}_{metric}: {value:.6f}")


if __name__ == "__main__":
    main()
