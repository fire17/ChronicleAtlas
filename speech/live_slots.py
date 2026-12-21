"""Streaming anonymous identity from short local activity slots and sparse clean audio."""
from __future__ import annotations

from .core import Registry, UNKNOWN, Turn, solo_ranges, spans
from .probes import pitch
from .pulse import activity


# Published power-set probabilities where each of the three local slots is active.
ACTIVE = ((1, 4, 5), (2, 4, 6), (3, 5, 6))


def slots(net, pcm):
    import numpy as np
    posterior = net.posterior(pcm)
    centers = 495 + 270*np.arange(len(posterior))
    ticks = 80 + 160*np.arange(len(pcm)//160)
    turns = []
    for slot, indices in enumerate(ACTIVE):
        score = np.interp(ticks, centers, posterior[:, indices].sum(axis=1))
        turns.extend(Turn(a, b, slot) for a, b in activity(score))
    return list(spans(turns))


def crossing(timeline, boundary, duration, prior):
    """Permit carry-over only when a single uninterrupted slot spans the join."""
    if prior in (UNKNOWN, None) or duration < 1000 or boundary < 500:
        return None
    local = [(a, b, tracks) for a, b, tracks in timeline if b > boundary]
    if len(local) != 1:
        return None
    a, b, tracks = local[0]
    if len(tracks) == 1 and a <= boundary-500 and b >= boundary+duration-100:
        return tracks[0]
    return None


def reusable(audio, boundary):
    """Pitch continuity can veto reuse. Pitch alone never creates an identity."""
    left = pitch(audio[(boundary-500)*16:boundary*16])
    right = pitch(audio[boundary*16:(boundary+500)*16])
    return left is not None and right is not None and abs(left-right) <= 3.


class LiveSlots:
    def __init__(self, net, worker, *, block_ms=2000, carry=False, calibrated=False,
                 history_ms=2000, clean_ms=2400):
        if block_ms not in (2000, 4000):
            raise ValueError("Use a 2 or 4 second block")
        if (not isinstance(history_ms, int) or history_ms < 2000 or history_ms % 10
                or history_ms+block_ms > 10000 or not isinstance(clean_ms, int)
                or not 650 <= clean_ms <= history_ms+block_ms):
            raise ValueError("Expected at least 650 ms clean evidence and at most 10 s input")
        self.history_samples, self.clean_samples = history_ms*16, clean_ms*16
        self.net, self.worker = net, worker
        self.registry = (Registry(link=.32, margin=.20, novel=.30) if calibrated else Registry())
        self.block = block_ms*16
        self.carry = carry
        self.history = None
        self.previous = UNKNOWN
        self.previous_evidence = []
        self.reused = False
        self.calls = self.samples = self.reuses = self.blocks = self.elapsed = 0
        self.closed = False

    def push(self, pcm):
        import numpy as np
        if self.closed or pcm.ndim != 1 or not 0 < len(pcm) <= self.block:
            raise ValueError("Feed fixed-size blocks and at most one shorter tail")
        n = len(pcm)
        if n < self.block:
            self.closed = True
            pcm = np.pad(pcm, (0, self.block-n))
        prior = 0 if self.history is None else len(self.history)//16
        signal = np.concatenate([self.history, pcm]) if prior else pcm
        self.history = signal[-self.history_samples:].copy()
        length = n//16
        timeline = [(a, min(b, prior+length), tracks) for a, b, tracks in slots(self.net, signal)
                    if a < prior+length]
        self.blocks += 1
        skip = crossing(timeline, prior, length, self.previous)
        if self.carry and not self.reused and skip is not None and reusable(signal, prior):
            labels = {skip: self.previous}
            self.reuses += 1
            self.reused = True
        else:
            active = {t for a, b, ts in timeline if b > prior for t in ts}
            observations = {}
            for t, ranges in solo_ranges(timeline).items():
                if t not in active:
                    continue
                # Latest solo signal only. Never count overlapping frames as clean.
                available = sum(b-a for a, b in ranges)
                if available < 650:
                    continue
                clean = np.concatenate([signal[a*16:b*16] for a, b in ranges])[-self.clean_samples:]
                vector = self.worker.vector(clean)
                self.calls += 1
                self.samples += len(clean)
                if vector is not None:
                    observations[t] = (vector, len(clean)//16)
            labels = self.registry.assign(observations)
            self.reused = False
        rows = []
        # One-block correction evidence. A local slot must continue across
        # the join without interruption and supply a known new observation.
        self.previous_evidence = [
            (self.elapsed + max(a-prior, -self.block//16), self.elapsed, labels[tracks[0]])
            for a, b, tracks in timeline if len(tracks) == 1 and a < prior
            and b >= prior+650 and labels.get(tracks[0], UNKNOWN) != UNKNOWN]
        self.previous = UNKNOWN
        for a, b, tracks in timeline:
            if b <= prior:
                continue
            start = self.elapsed + max(0, a-prior)
            end = self.elapsed + b-prior
            for t in tracks:
                rows.append((start, end, labels.get(t, UNKNOWN)))
            if b >= prior+length-50 and len(tracks) == 1:
                self.previous = labels.get(tracks[0], UNKNOWN)
        self.elapsed += length
        return rows
