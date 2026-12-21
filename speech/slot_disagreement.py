"""Withhold brief contradictory slot activity. This procedure cannot introduce a label."""
from __future__ import annotations


def mismatches(labels, classes):
    """Compare the cluster assignment with the unclustered local slots in one view."""
    from collections import Counter, defaultdict
    counts = defaultdict(Counter)
    for tag, slot in zip(labels, classes, strict=True):
        if tag >= 0 and slot >= 0:
            counts[int(tag)][int(slot)] += 1
    mapping = {}
    for tag, row in counts.items():
        best, runner_up, *_ = row.most_common()+[(-1, 0)]
        if best[1] >= 100 and best[1] >= 2*runner_up[1]:
            mapping[tag] = best[0]
    return [(0 if tag not in mapping or slot < 0 else 1 if mapping[tag] != slot else -1)
            for tag, slot in zip(labels, classes, strict=True)]


def pad(votes, samples):
    """Join gaps of at most 40ms. Require 160ms of evidence and add 80ms margins."""
    runs = []
    for i, flagged in enumerate(votes):
        if not flagged:
            continue
        if runs and i-runs[-1][1] <= 4:
            runs[-1][1] = i+1
            runs[-1][2] += 1
        else:
            runs.append([i, i+1, 1])
    masks = []
    for first, last, count in runs:
        if count < 16:
            continue
        a, b = max(0, first*160-1280), min(samples, last*160+1280)
        if masks and a <= masks[-1][1]:
            masks[-1] = (masks[-1][0], b)
        else:
            masks.append((a, b))
    return masks


def inspect(net, pcm, timeline):
    """Use the same pinned powerset model with at most ten seconds in each direct call."""
    import numpy as np
    size = len(pcm)
    if size < 16000 or not timeline:
        return []
    centers = np.arange(80, size, 160)
    labels = np.full(len(centers), -1)
    for a, b, active in timeline:
        if len(active) == 1:
            labels[(centers >= a) & (centers < b)] = active[0]
    positive, negative = np.zeros((2, len(centers)), dtype=bool)
    width = min(size, 160000)
    steps = int(np.ceil((size-width)/80000))
    for begin in np.linspace(0, size-width, steps+1, dtype=int):
        probabilities = net.posterior(pcm[begin:begin+width])
        indices = np.flatnonzero((centers >= begin) & (centers < begin+width))
        # Round 10 ms ticks to the nearest model output centered at 495 + 270*k.
        aligned = np.clip((centers[indices]-begin-495+135)//270, 0, len(probabilities)-1)
        solo = probabilities[aligned, 1:4]
        slots = np.where(solo.max(axis=1) >= .65, solo.argmax(axis=1), -1)
        decisions = np.asarray(mismatches(labels[indices], slots))
        positive[indices] |= decisions > 0
        negative[indices] |= decisions < 0
    # In overlapping windows one counter-vote is enough to preserve the original.
    return pad(positive & ~negative, size)


def mark(timeline, masks):
    """Split solo claims at mask edges, preserving all original audio and local slot keys."""
    for a, b, labels in timeline:
        if len(labels) != 1:
            yield a, b, labels, False
            continue
        current = a
        for left, right in masks:
            if right <= current or left >= b:
                continue
            if left > current:
                yield current, left, labels, False
                current = left
            current, previous = min(right, b), current
            yield previous, current, labels, True
            if current == b:
                break
        if current < b:
            yield current, b, labels, False
