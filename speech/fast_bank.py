"""Bounded, anonymous online clustering for normalized causal frame embeddings.

This experiment keeps a short decision buffer and one robust centroid per
speaker. It makes no attempt to associate identities across sessions.
"""
from __future__ import annotations

from array import array
from collections import deque
from dataclasses import dataclass

from .core import UNKNOWN, cosine, unit


@dataclass
class Profile:
    vector: array
    updates: int = 1

    def observe(self, feature):
        self.updates = min(48, self.updates + 1)
        weight = 1. / self.updates
        self.vector = array("f", unit((1-weight)*a + weight*b
                                      for a, b in zip(self.vector, feature)))


class FrameBank:
    """Hold 960 ms of decisions. Every call emits zero or one finalized label."""

    delay = 12
    anchor_gap = 10

    def __init__(self, *, dimension=192, capacity=48, threshold=.40, margin=.08):
        if not 1 <= capacity <= 128 or not 1 <= dimension <= 4096:
            raise ValueError("Invalid speaker bank dimensions")
        if not .0 <= threshold <= 1. or not .0 <= margin <= 1.:
            raise ValueError("Invalid assignment threshold")
        self.dimension = dimension
        self.capacity = capacity
        self.threshold = threshold
        self.margin = margin
        self.queue = deque()
        self.profiles = []
        self.cursor = 0

    def rank(self, vector):
        scores = sorted(((cosine(vector, p.vector), i) for i, p in enumerate(self.profiles)),
                        reverse=True)
        if not scores:
            return None, -1., 0.
        score, i = scores[0]
        return i, score, score - (scores[1][0] if len(scores) > 1 else -1.)

    def learn(self):
        x, active = self.queue[-1]
        if not active or len(self.queue) <= self.anchor_gap:
            return
        y, prior = self.queue[-1-self.anchor_gap]
        if not prior or cosine(x, y) < .80:
            return
        if any(not self.queue[-1-i][1] for i in range(1, self.anchor_gap)):
            return
        i, score, lead = self.rank(x)
        if i is not None and score >= .40 and lead >= .08:
            self.profiles[i].observe(x)
        elif score < .32 and len(self.profiles) < self.capacity:
            self.profiles.append(Profile(x))

    def decide(self):
        if not self.queue[0][1]:
            return None
        # The causal embedding trails the acoustic change. Look ahead by up
        # to 800 ms without crossing a confirmed silence or the decision lag.
        probe = 0
        while probe < min(self.anchor_gap, len(self.queue)-1) and self.queue[probe+1][1]:
            probe += 1
        i, score, lead = self.rank(self.queue[probe][0])
        if i is None or score < self.threshold or lead < self.margin:
            return UNKNOWN
        return f"S{i+1:03d}"

    def emit(self):
        label = self.decide()
        self.queue.popleft()
        index = self.cursor
        self.cursor += 1
        return index, label

    def push(self, vector, speech):
        if len(vector) != self.dimension:
            raise ValueError("Unexpected frame dimension")
        x = array("f", unit(vector))
        self.queue.append((x, bool(speech)))
        self.learn()
        return self.emit() if len(self.queue) > self.delay else None

    def finish(self):
        while self.queue:
            yield self.emit()

    @property
    def vector_bytes(self):
        return (len(self.queue)+len(self.profiles))*self.dimension*array("f").itemsize


class BoundedDiarizer:
    """Pair upstream causal encoding and VAD with a bounded frame queue."""

    def __init__(self, model):
        from fastdiar.encoder import StreamingEncoder
        from fastdiar.vad import StreamingVAD
        self.encoder = StreamingEncoder(model, shift_frames=4)
        self.detector = StreamingVAD(sr=16000, shift_ms=320)
        if self.encoder.frame_samples != 1280:
            raise ValueError("Expected 80 ms frames")
        self.reset()

    def reset(self):
        self.bank = FrameBank()
        self.encoder.reset()
        self.detector.reset()
        self.intervals = deque()
        self.pending = deque()
        self.frame = 0
        self.peak = 0
        self.closed = False

    def _advance(self, intervals, vectors, decided):
        for a, b in intervals:
            left, right = round(a/1280), round(b/1280)
            if right > left:
                self.intervals.append((left, right))
        self.pending.extend(vectors)
        # Fail explicitly if a different upstream component breaks the latency contract.
        if len(self.pending) > 32 or len(self.intervals) > 32:
            raise ValueError("Unexpected activity or feature backlog")
        self.peak = max(self.peak, self.bank.vector_bytes + len(self.pending)*192*4)
        output = []
        while self.pending and (self.frame+1)*1280 <= decided:
            while self.intervals and self.intervals[0][1] <= self.frame:
                self.intervals.popleft()
            speech = bool(self.intervals and self.intervals[0][0] <= self.frame)
            result = self.bank.push(self.pending.popleft().detach().cpu().numpy(), speech)
            self.frame += 1
            if result is not None:
                output.append(result)
        return output

    def push(self, pcm):
        import torch
        if self.closed or pcm.ndim != 1 or not 0 < len(pcm) <= 5120:
            raise ValueError("Feed mono PCM chunks of at most 320 ms before finishing")
        with torch.inference_mode():
            x = torch.tensor(pcm, dtype=torch.float32)
            intervals = self.detector(x)
            return self._advance(intervals, self.encoder.push(x), self.detector.decided_upto())

    def finish(self):
        import torch
        if self.closed:
            return []
        self.closed = True
        with torch.inference_mode():
            last = self._advance(self.detector.flush(), self.encoder.flush(), float("inf"))
        return last + list(self.bank.finish())


def turns(frames):
    """Merge contiguous equal labels in a finite benchmark, preserving unknowns."""
    rows = []
    for i, label in frames:
        if label is None:
            continue
        if rows and rows[-1][2] == label and rows[-1][1] == i*80:
            rows[-1] = (rows[-1][0], (i+1)*80, label)
        else:
            rows.append((i*80, (i+1)*80, label))
    return rows
