"""Select the same waveform budget for each local slot with no confidence thresholds."""
from __future__ import annotations

from collections import Counter

METHODS = ("leading", "center", "interior")


def selected(regions, method, budget=128000):
    if method not in METHODS or budget <= 0 or any(x >= y for x, y in regions):
        raise ValueError("Invalid selection")
    order = sorted(regions, key=lambda ab: ab[0]-ab[1])
    if sum(y-x for x, y in order) <= budget:
        return tuple(order)
    if method != "interior":
        output = []
        for x, y in order:
            n = min(y-x, budget)
            first = x+(y-x-n)//2 if method == "center" else x
            output.append((first, first+n))
            budget -= n
            if not budget:
                break
        return tuple(output)

    # Distance of a sample to its closest edge. Keep those with the greatest
    # distance first. Longer runs win ties, then earlier runs and earlier samples.
    def count(d):
        return sum(max(0, y-x-2*d) for x, y in order)
    low, high = 0, (order[0][1]-order[0][0]+1)//2
    while high > low+1:
        cut = (low+high)//2
        if count(cut) < budget:
            high = cut
        else:
            low = cut
    extra = count(low)-budget
    chosen = []
    for x, y in reversed(order):
        n = y-x-2*low
        if n <= 0:
            continue
        discard = min(extra, n, 2)
        extra -= discard
        if n > discard:
            a = x+low+discard//2
            chosen.append((a, a+n-discard))
    if extra or sum(y-x for x, y in chosen) != budget:
        raise ValueError("Budget changed")
    return tuple(reversed(chosen))


def purity(regions, offset, truth):
    """Score every sampled point against local annotations before decisions."""
    total, overlap, single = 0, 0, Counter()
    for a, b in regions:
        total += b-a
        for x, y, people in truth:
            n = max(0, min(b, (y-offset)*16)-max(a, (x-offset)*16))
            if len(people) == 1:
                single[people[0]] += n
            elif len(people) > 1:
                overlap += n
    best = max(single.values(), default=0)
    return Counter(sampled=total, dominant=best, secondary=sum(single.values())-best,
                   overlap=overlap, inactive=total-overlap-sum(single.values()))
