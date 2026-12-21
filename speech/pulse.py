"""Experimental bounded-latency overlap evidence from pyannote powerset posteriors.

This detects simultaneous source activity. It never allocates speaker identities.
"""
from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Policy:
    block_ms: int
    history_ms: int = 0
    selective: bool = False

    def __post_init__(self):
        if not (self.block_ms >= 500 and self.history_ms >= 0 and
                self.block_ms + self.history_ms <= 10000 and
                self.block_ms % 10 == 0 and self.history_ms % 10 == 0):
            raise ValueError("Use 10 ms multiples with up to 10 s total context")


def activity(scores, *, high=.5, low=.35, minimum=180, bridge=120):
    """Threshold evidence at 10 ms resolution and join brief within-event dips."""
    merged = []
    start = None
    for i, value in enumerate(scores):
        if start is None and value >= high:
            start = i * 10
        if start is not None and value < low:
            end = i * 10
            if merged and start - merged[-1][1] <= bridge:
                start = merged.pop()[0]
            merged.append((start, end))
            start = None
    if start is not None:
        if merged and start - merged[-1][1] <= bridge:
            start = merged.pop()[0]
        merged.append((start, len(scores)*10))
    return [(a, b) for a, b in merged if b-a >= minimum]


def second_look(scores):
    """Ask for more context only around sustained uncertain overlap evidence."""
    return sum(.08 <= p <= .82 for p in scores) >= 12 or any(p >= .5 for p in scores[:8])


class Segmenter:
    """One verified ONNX model shared by independent streaming sessions."""

    def __init__(self, path, threads=2):
        import onnxruntime as ort
        opts = ort.SessionOptions()
        opts.intra_op_num_threads = threads
        opts.inter_op_num_threads = 1
        self.net = ort.InferenceSession(str(path), sess_options=opts,
                                        providers=["CPUExecutionProvider"])

    def posterior(self, pcm):
        import numpy as np
        if pcm.ndim != 1 or not 8000 <= len(pcm) <= 160000:
            raise ValueError("Expected 0.5–10 s mono 16 kHz")
        logits = self.net.run(["y"], {"x": pcm[None, None, :]})[0][0]
        if logits.ndim != 2 or logits.shape[1] != 7 or not np.isfinite(logits).all():
            raise ValueError("Expected finite seven-class powerset evidence")
        if logits.min() >= 0 and np.allclose(logits.sum(axis=1), 1., atol=1e-4):
            probabilities = logits
        else:
            relative = np.exp(logits - logits.max(axis=1, keepdims=True))
            probabilities = relative / relative.sum(axis=1, keepdims=True)
        return probabilities

    def evidence(self, pcm):
        import numpy as np
        probabilities = self.posterior(pcm)
        # The publisher specifies 991-sample receptive field and 270-sample stride.
        centers = 495 + 270 * np.arange(len(probabilities))
        ticks = 80 + 160 * np.arange(len(pcm)//160)
        return np.interp(ticks, centers, probabilities[:, 4:].sum(axis=1))


class Stream:
    """Only previous samples may enter the next decision. Reset after a capture gap."""

    def __init__(self, model, policy):
        self.model = model
        self.policy = policy
        self.history = None
        self.blocks = self.rechecks = self.samples_processed = 0

    def push(self, pcm):
        import numpy as np
        n = self.policy.block_ms * 16
        if not 0 < len(pcm) <= n or pcm.ndim != 1 or pcm.dtype != np.float32:
            raise ValueError("Expected a bounded float32 block")
        count = len(pcm)//160
        audio = pcm if len(pcm) == n else np.pad(pcm, (0, n-len(pcm)))
        self.blocks += 1
        if self.history is None or self.policy.selective:
            scores = self.model.evidence(audio)
            self.samples_processed += n
        if self.history is not None and (not self.policy.selective or second_look(scores[:count])):
            longer = np.concatenate([self.history, audio])
            self.samples_processed += len(longer)
            contextual = self.model.evidence(longer)[-n//160:]
            if self.policy.selective:
                self.rechecks += 1
                scores = .25*scores + .75*contextual
            else:
                scores = contextual
        if self.policy.history_ms:
            size = self.policy.history_ms*16
            self.history = (audio.copy() if self.history is None else
                            np.concatenate([self.history, audio]))[-size:].copy()
        return scores[:count]
