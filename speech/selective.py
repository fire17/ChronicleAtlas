"""Withhold a solo claim only if two differently centered views challenge the same interval."""
from __future__ import annotations

from .core import Turn
from .mobile_stride import disjoint
from .window_veto import TICK, WINDOW, conflicts

MINIMUM = 160*16
MAX_CALLS = 3


def targets(size, timeline, assigned, masks):
    """Take at most three contradictions per file, longest first, with deterministic ties."""
    if size <= 160000:
        return []
    candidates = [(max(a, x), min(b, y)) for a, b, labels in timeline
                  if len(labels) == 1 and labels[0] in assigned for x, y in masks
                  if min(b, y)-max(a, x) >= MINIMUM]
    return sorted(sorted(candidates, key=lambda p: (p[0]-p[1], p[0]))[:MAX_CALLS])


def offsets(size, candidates):
    last = (size-WINDOW)//TICK
    return sorted({max(0, min(last, (a+b-WINDOW)//(2*TICK))) for a, b in candidates})


def agreement(candidates, observed):
    return [(max(a, x), min(b, y)) for a, b in candidates for x, y in observed
            if min(b, y)-max(a, x) >= MINIMUM]


def confirm(processor, samples, timeline, assigned, masks):
    """Second-stage review is conditional. Its output is bounded by the original veto."""
    candidates = targets(len(samples), timeline, assigned, masks)
    if not candidates:
        return [], 0
    views = []
    for start in offsets(len(samples), candidates):
        left = start*TICK
        chunk = samples[left:left+WINDOW].copy()
        try:
            turns = []
            for row in processor.process(chunk).sort_by_start_time():
                a, b = max(0, int(row.start*16000)), min(WINDOW, int(row.end*16000))
                if a < b:
                    turns.append(Turn(a, b, row.speaker))
            views.append((start, disjoint(turns)))
        finally:
            chunk.fill(0.)
    return agreement(candidates, conflicts(len(samples), timeline, views)), len(views)
