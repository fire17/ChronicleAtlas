"""Overlap-aware, zero-collar duration and speaker-attribution diagnostics."""
from __future__ import annotations

from collections import Counter, defaultdict
import re

from .core import UNKNOWN


def assignment(overlap):
    """Maximum-duration, one-to-one mapping using the Hungarian algorithm."""
    refs = sorted({r for r, h in overlap})
    hyps = sorted({h for r, h in overlap})
    n = max(len(refs), len(hyps))
    weights = [[0] * (n + 1) for _ in range(n + 1)]
    for i, ref in enumerate(refs, 1):
        for j, hyp in enumerate(hyps, 1):
            weights[i][j] = overlap.get((ref, hyp), 0)
    u, v, match = [0] * (n + 1), [0] * (n + 1), [0] * (n + 1)
    for row in range(1, n + 1):
        match[0] = row
        costs = [float("inf")] * (n + 1)
        via = [0] * (n + 1)
        active = set()
        col = 0
        while match[col]:
            active.add(col)
            i = match[col]
            for j in range(1, n + 1):
                if j in active:
                    continue
                cost = -weights[i][j] - u[i] - v[j]
                if cost < costs[j]:
                    costs[j], via[j] = cost, col
            delta, target = min((costs[j], j) for j in range(1, n + 1) if j not in active)
            for j in range(n + 1):
                if j in active:
                    u[match[j]] += delta
                    v[j] -= delta
                else:
                    costs[j] -= delta
            col = target
        while col:
            match[col] = match[via[col]]
            col = via[col]
    return {hyps[j - 1]: refs[match[j] - 1] for j in range(1, len(hyps) + 1)
            if weights[match[j]][j] > 0}


def diarization(reference, hypothesis):
    """Turn triples are (start_ms, end_ms, speaker). Unknown counts as confusion."""
    events = defaultdict(list)
    for source, seq in enumerate((reference, hypothesis)):
        for n, (a, b, speaker) in enumerate(seq):
            if a < 0 or b <= a or not speaker or (not source and speaker == UNKNOWN):
                raise ValueError("Invalid reference or hypothesis")
            # Unknown tracks cannot be optimally matched, even when they dominate.
            key = (None, n) if speaker == UNKNOWN else (speaker, 0)
            events[a].append((source, key, 1))
            events[b].append((source, key, -1))
    ref, hyp = Counter(), Counter()
    overlap = Counter()
    reference_ms = missed = extra = shared = time = 0
    for at in sorted(events):
        duration = at - time
        reference_ms += duration * len(ref)
        missed += duration * max(len(ref) - len(hyp), 0)
        extra += duration * max(len(hyp) - len(ref), 0)
        shared += duration * min(len(ref), len(hyp))
        for r, _ in ref:
            for h, _ in hyp:
                if h is not None:
                    overlap[r, h] += duration
        for source, key, delta in events[at]:
            bag = (ref, hyp)[source]
            bag[key] += delta
            if bag[key] == 0:
                del bag[key]
        time = at
    if not reference_ms:
        raise ValueError("DER requires reference speech")
    mapping = assignment(overlap)
    confusion = shared - sum(overlap[r, h] for h, r in mapping.items())
    return dict(der=(missed + extra + confusion) / reference_ms, missed_ms=missed,
                false_alarm_ms=extra, confusion_ms=confusion,
                reference_ms=reference_ms), mapping


def attributed_words(words, reference, mapping):
    """Score only words centered in one reference turn, including ASR substitutions."""
    scored = assigned = correct = 0
    for word in words:
        mid = (word["start_ms"] + word["end_ms"]) // 2
        active = {name for a, b, name in reference if a <= mid < b}
        if len(active) == 1:
            scored += 1
            if word["speaker"] != UNKNOWN:
                assigned += 1
                correct += mapping.get(word["speaker"]) in active
    return dict(scored_words=scored, assigned_words=assigned, correct_words=correct,
                coverage=assigned / scored if scored else None,
                wrong_assigned=(assigned - correct) / assigned if assigned else None,
                correct_fraction=correct / scored if scored else None)


def word_error_rate(reference, recognized):
    """Whitespace-language CI sanity metric. Case-fold and drop punctuation."""
    ref, hyp = (re.findall(r"\w+", text.casefold()) for text in (reference, recognized))
    if not ref:
        raise ValueError("WER requires a nonempty reference")
    prev = list(range(len(hyp) + 1))
    for i, a in enumerate(ref, 1):
        row = [i]
        for j, b in enumerate(hyp, 1):
            row.append(min(prev[j] + 1, row[-1] + 1, prev[j - 1] + (a != b)))
        prev = row
    return prev[-1] / len(ref)
