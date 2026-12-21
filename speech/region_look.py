"""One-way vetoes based on a short change inside an otherwise consistent separated lane."""
from __future__ import annotations

from dataclasses import dataclass
from time import perf_counter

from .core import cosine
from .embeddings import extract

PROBES = ("joined", "bridge", "both")


@dataclass(frozen=True)
class Evidence:
    joined: bool
    bridge: bool
    both: bool
    joined_s: float = 0.
    bridge_s: float = 0.
    both_s: float = 0.


def conflicts(center, before, after, outside):
    """Use only the observed lane. No profiles, listener names or source labels."""
    rejected_by_context = cosine(center, outside) < .32
    flank_agreement = cosine(before, after)
    highest_center = max(cosine(center, before), cosine(center, after))
    isolated = (flank_agreement >= .32 and highest_center < .32
                and flank_agreement-highest_center >= .08)
    return rejected_by_context, isolated


def probe(net, lane, a, b):
    """Inspect a separated lane only when audible material flanks the suspected replacement."""
    import numpy as np
    def timed(engine, pcm):
        start = perf_counter()
        value = extract(engine, pcm)
        if value is None:
            raise ValueError("Missing regional evidence")
        return value, perf_counter()-start

    if lane.ndim != 1 or not 0 <= a < b <= len(lane):
        raise ValueError("Misaligned lane")
    edge = 1280  # 80 ms, avoid including the uncertain boundary in the reference.
    tail = 32000
    if a < edge or b+edge > len(lane):
        return Evidence(False, False, False)
    observed = lane[a:b]
    before = lane[max(0, a-edge-tail):a-edge]
    after = lane[b+edge:b+edge+tail]
    if min(len(before), len(after)) < 8000 or len(observed) < 5600:
        return Evidence(False, False, False)
    levels = [float(np.mean(x*x)) for x in (before, after, observed)]
    if min(levels) < 1e-9 or min(levels[:2]) < levels[2]*.0144:
        return Evidence(False, False, False)
    center, center_s = timed(net, observed)
    outside, outside_s = timed(net, np.concatenate([before, after]))
    left, left_s = timed(net, before)
    right, right_s = timed(net, after)
    joined, bridge = conflicts(center, left, right, outside)
    return Evidence(joined, bridge, joined and bridge, center_s+outside_s,
                    center_s+left_s+right_s, center_s+outside_s+left_s+right_s)
