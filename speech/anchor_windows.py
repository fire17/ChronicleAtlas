"""Build disjoint, session-local enrollment and retrieval windows from public annotations."""
from __future__ import annotations

from collections import Counter, defaultdict
from statistics import fmean
from time import perf_counter

from .core import Turn, solo_ranges, spans, unit
from .embeddings import extract

RATE = 16000
SPLIT = 90_000


def partition(truth):
    """Keep all enrollment support before the split, including on a long crossing turn."""
    speech = solo_ranges(spans(Turn(a, b, who) for a, b, who in truth), margin_ms=50)
    prior, queries = {}, defaultdict(list)
    for who, ranges in speech.items():
        early = [(a, min(SPLIT, b)) for a, b in ranges if a < SPLIT]
        if sum(b-a for a, b in early) >= 8000:
            remaining, parts = 8000, []
            for a, b in sorted(early, key=lambda x: x[0]-x[1]):
                length = min(remaining, b-a)
                parts.append((a, a+length))
                remaining -= length
                if not remaining:
                    break
            prior[who] = parts
        for a, b in ranges:
            # Each query is continuous. The middle crop isolates the cost of truncation.
            for left in range(max(a, SPLIT), b-999, 1000):
                queries["one"].append((who, left, left+1000))
            for left in range(max(a, SPLIT), b-2999, 3000):
                queries["three"].append((who, left, left+3000))
                queries["middle"].append((who, left+1000, left+2000))
    return prior, queries


def pooled(vectors):
    """Equal weight per observation, then unit normalization like the phone index."""
    return unit(fmean(axis) for axis in zip(*vectors, strict=True))


def timed(net, audio):
    start = perf_counter()
    vector = extract(net, audio)
    if vector is None:
        raise ValueError("Missing observation")
    return vector, perf_counter()-start


def observations(pcm, truth, net):
    import numpy as np
    intervals, requests = partition(truth)
    priors = {speaker: np.concatenate([pcm[a*16:b*16] for a, b in parts])
              for speaker, parts in intervals.items()}
    vectors, elapsed = {}, Counter()
    queries = defaultdict(list)
    for kind, clips in requests.items():
        for target, a, b in clips:
            if (a, b) not in vectors:
                vector, cost = timed(net, pcm[a*16:b*16])
                vectors[a, b] = (vector, cost)
            vector, cost = vectors[a, b]
            elapsed[kind] += cost
            queries[kind].append((target, vector))
    counts = Counter(profiles=len(priors), people=len({who for _, _, who in truth}),
                     fragmented=sum(len(parts) > 1 for parts in intervals.values()),
                     parts=sum(map(len, intervals.values())))
    return priors, queries, counts, elapsed


def verdict(scores, threshold=.55):
    """Distinguish a proposed new ID from an uncertain match. No index updates."""
    ranked = sorted(scores, key=scores.get, reverse=True)
    if not ranked or scores[ranked[0]] < .32:
        return "novel", None
    other = scores[ranked[1]] if len(ranked) > 1 else -1.
    if scores[ranked[0]] < threshold or scores[ranked[0]] - other < .08:
        return "unknown", None
    return "link", ranked[0]


def score(target, scores, threshold=.55):
    result = Counter(requests=1)
    if target in scores:
        status, choice = verdict(scores, threshold)
        result["known"] += 1
        result[("correct" if choice == target else "wrong") if choice is not None else status] += 1
    else:
        result["unenrolled"] += 1
    # Deliberately remove the target. A positive match to any remaining profile is wrong.
    missing = {key: value for key, value in scores.items() if key != target}
    if missing:
        status, _ = verdict(missing, threshold)
        result["absent"] += 1
        result["absent_"+status] += 1
    return result


def metrics(counts):
    matched = counts["correct"] + counts["wrong"]
    eligible, absent = counts["known"], counts["absent"]
    def fraction(n, d):
        return n/d if d else None
    return dict(requests=counts["requests"], known=eligible, correct=counts["correct"],
                wrong=counts["wrong"], novel=counts["novel"], unknown=counts["unknown"],
                precision=fraction(counts["correct"], matched),
                abstention=fraction(eligible-matched, eligible),
                recall=fraction(counts["correct"], eligible), absent=absent,
                false_links=counts["absent_link"], absent_novel=counts["absent_novel"],
                false_accept=fraction(counts["absent_link"], absent))
