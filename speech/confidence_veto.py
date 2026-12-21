"""Use only single-window sherpa outputs to review long-file speaker disagreements."""
from __future__ import annotations

from .core import Turn
from .mobile_stride import disjoint
from .slot_disagreement import mismatches, pad
from .window_veto import TICK, ticks

WIDTH = 160000
HOP = 510  # In 10 ms ticks. One original and one last view cover a 352-frame file.


def regions(size, original, assigned):
    """Restrict silhouette evidence to the speaker's actual solo regions."""
    for a, b, tags in original:
        if len(tags) != 1 or tags[0] not in assigned:
            continue
        key = tags[0]
        for x, y, confidence in assigned[key]:
            start, end = max(0, a, x), min(size, b, y)
            if start < end:
                yield start, end, key, confidence


def weak(segments):
    """Zero is a weak or singleton cluster. -2 means no silhouette was computed."""
    return sorted((a, b) for a, b, _, value in segments if -1 <= value <= .15)


def review(processor, samples, timeline, focus=None):
    """Check against the same model in ≤10s views, never comparing slot numbers across views."""
    size = len(samples)
    if size <= WIDTH or focus == []:
        return [], 0
    distance = (size-WIDTH)//TICK
    steps = max(1, (distance+HOP-1)//HOP)
    base = ticks(size, timeline)
    changed = bytearray(len(base))
    supported = bytearray(len(base))
    calls = 0
    for start in sorted({i*distance//steps for i in range(steps+1)}):
        left = start*TICK
        if focus is not None and not any(a < left+WIDTH and b > left for a, b in focus):
            continue
        calls += 1
        chunk = samples[left:left+WIDTH].copy()
        try:
            turns = []
            for row in processor.process(chunk).sort_by_start_time():
                a, b = max(0, int(row.start*16000)), min(WIDTH, int(row.end*16000))
                if a < b:
                    turns.append(Turn(a, b, row.speaker))
            slots = ticks(WIDTH, disjoint(turns))
        finally:
            chunk.fill(0.)
        for index, vote in enumerate(mismatches(base[start:start+len(slots)], slots), start):
            if vote > 0:
                changed[index] = 1
            elif vote < 0:
                supported[index] = 1
    if focus is None:
        return pad((c and not s for c, s in zip(changed, supported, strict=True)), size), calls
    # Restrict both the count of conflicting ticks and the final padding to weak spans.
    active = ticks(size, [(a, b, (1,)) for a, b in focus])
    flagged = (c and not s and tag == 1 for c, s, tag in zip(changed, supported, active, strict=True))
    masks = pad(flagged, size)
    return [(max(a, x), min(b, y)) for a, b in masks for x, y in focus if x < b and y > a], calls
