"""Reuse the app's segmenter on local six-second views. No added identity hypotheses."""
from __future__ import annotations

from .core import Turn
from .mobile_stride import disjoint
from .slot_disagreement import mismatches, pad

TICK = 160
WINDOW = 6*16000
HOP = 310  # Maximum in 10 ms units. Four calls cover a 352-frame AAC file.


def starts(samples):
    """Deterministic ticks, including both ends within one tick. Skip duplicate views."""
    distance = (samples-WINDOW)//TICK
    if distance <= 0:
        return ()
    steps = (distance+HOP-1)//HOP
    return tuple(i*distance//steps for i in range(steps+1))


def ticks(size, timeline):
    """Use a slot only where it is the sole active speaker at a 10 ms cell center."""
    labels = [-1]*((size+79)//TICK)
    for a, b, active in timeline:
        if len(active) != 1:
            continue
        lo, hi = max(0, (a+79)//TICK), min(len(labels), (b+79)//TICK)
        for i in range(lo, hi):
            labels[i] = active[0]
    return labels


def conflicts(size, timeline, views):
    """Views have independent local slot numbers. One supporting vote preserves the claim."""
    base = ticks(size, timeline)
    changed = bytearray(len(base))
    supported = bytearray(len(base))
    for start, local in views:
        slots = ticks(WINDOW, local)
        for i, vote in enumerate(mismatches(base[start:start+len(slots)], slots), start):
            if vote > 0:
                changed[i] = 1
            elif vote < 0:
                supported[i] = 1
    return pad((c and not s for c, s in zip(changed, supported, strict=True)), size)


def audit(processor, samples, timeline):
    """No model changes. Never send >6 seconds to an individual verification call."""
    def views():
        for start in starts(len(samples)):
            left = start*TICK
            chunk = samples[left:left+WINDOW].copy()
            try:
                rows = processor.process(chunk).sort_by_start_time()
                turns = []
                for row in rows:
                    a, b = max(0, int(row.start*16000)), min(WINDOW, int(row.end*16000))
                    if a < b:
                        turns.append(Turn(a, b, row.speaker))
                yield start, disjoint(turns)
            finally:
                chunk.fill(0.)
    if not any(len(tags) == 1 for _, _, tags in timeline):
        return []
    return conflicts(len(samples), timeline, views())
