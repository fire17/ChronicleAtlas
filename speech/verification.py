"""Scoring-only, recording-local speaker verification. No threshold selection."""
from __future__ import annotations

from collections import Counter, defaultdict
from math import isfinite

from .core import cosine


def error_rate(observations):
    """Interpolate between adjacent score groups so tied values always move together."""
    grouped = defaultdict(Counter)
    totals = Counter()
    for value, genuine, weight in observations:
        if not isfinite(value) or not isfinite(weight) or weight <= 0:
            raise ValueError("Invalid verification observation")
        grouped[value][genuine] += weight
        totals[genuine] += weight
    genuine, impostor = totals[True], totals[False]
    values = dict(genuine=genuine, impostor=impostor, eer=None)
    if not genuine or not impostor:
        return values
    far, frr = 0., 1.
    for score in sorted(grouped, reverse=True):
        delta_far = grouped[score][False]/impostor
        delta_frr = grouped[score][True]/genuine
        gap = frr-far
        if gap <= delta_far+delta_frr:
            values["eer"] = far+gap*delta_far/(delta_far+delta_frr)
            return values
        far += delta_far
        frr -= delta_frr
    raise ValueError("Missing verification crossing")


def quality(offset, regions, truth):
    """Classify a candidate waveform by its selected intervals, including padding and gaps."""
    single, multi, total = Counter(), 0, 0
    for first, last in regions:
        start, end = offset+first//16, offset+last//16
        total += end-start
        for x, y, actors in truth:
            length = max(0, min(end, y)-max(start, x))
            if len(actors) == 1:
                single[actors[0]] += length
            elif len(actors) > 1:
                multi += length
    if not single or total == 0:
        return "excluded", None
    actor, duration = single.most_common(1)[0]
    other = sum(single.values())-duration+multi
    if duration*100 >= 95*total and other == 0:
        return "clean", actor
    if duration*2 > total and other >= 80:
        return "mixed", actor
    return "excluded", None


def comparisons(blocks, records, vectors, truth, groups, counts):
    """Compare each probe to all earlier clean clips in a different file of this session."""
    anchors = []
    for row, vector in zip(records, vectors, strict=True):
        category, who = quality(blocks[row.file].start, row.source, truth)
        counts[category] += 1
        if who is None:
            continue
        matches = 0
        for file, owner, saved in anchors:
            if file >= row.file:
                continue
            matches += 1
            groups[category].append((cosine(vector, saved), who == owner, 1))
        if matches:
            counts[category+"_scored"] += 1
        if category == "clean":
            anchors.append((row.file, who, vector))
