"""Experimental cross-epoch aliases using a bounded, private acoustic prefix.

A prefix exists solely inside the model input. It never appears in recorded time,
transcripts or downstream evidence. Discard this object at the end of each session.
"""
from __future__ import annotations

from collections import Counter
from dataclasses import dataclass

from .consensus import reconcile
from .core import Turn, UNKNOWN

PREFIX = 9000
CLIP = 2000
LIMIT = 4


@dataclass
class Exemplar:
    audio: object
    epoch: int
    quality: float


def choose(probabilities, slot):
    """Find a 2 s region with strong ownership and little competing evidence."""
    import numpy as np
    count = CLIP//10
    if len(probabilities) < count:
        return None
    owner = probabilities[:, slot]
    competitor = np.max(np.delete(probabilities, slot, axis=1), axis=1)

    def mean(values):
        summed = np.r_[0., np.cumsum(values, dtype=np.float64)]
        return (summed[count:]-summed[:-count])/count

    quality = mean(owner - competitor)
    eligible = (mean(owner >= .70) >= .65) & (mean(competitor > .35) <= .05)
    quality[~eligible] = -1
    i = int(np.argmax(quality))
    return (i*160, float(quality[i])) if quality[i] >= .60 else None


def align(evidence, local, prefix_ms):
    """Map only supported prefix matches. Quarantine conflicting tracks."""
    prefix = [Turn(a, min(b, prefix_ms), tag) for a, b, tag in local if a < prefix_ms]
    mapping, _ = reconcile(evidence, prefix)
    support = Counter()
    for t in prefix:
        support[t.track] += sum(max(0, min(t.end_ms, b)-max(t.start_ms, a))
                                for a, b, voice in evidence if voice != UNKNOWN)
    disputed = {tag for tag, ms in support.items() if tag not in mapping and ms >= 200}
    return mapping, disputed


class Handoff:
    def __init__(self, mode):
        if mode not in ("tail", "exemplars"):
            raise ValueError("Unsupported transfer mode")
        self.mode = mode
        self.epoch = self.next_id = 0
        self.bank = {}
        self.tail = None
        self.matches = self.disputes = self.candidates = 0

    @property
    def retained_bytes(self):
        return (0 if self.tail is None else self.tail[0].nbytes) + sum(
            entry.audio.nbytes for entry in self.bank.values())

    def prefix(self):
        import numpy as np
        if not self.epoch:
            return np.zeros(0, dtype=np.float32), []
        if self.mode == "tail":
            return self.tail
        audio = np.zeros(PREFIX*16, dtype=np.float32)
        labels = []
        for i, (voice, entry) in enumerate(sorted(self.bank.items())):
            left = i*(CLIP+250)
            audio[left*16:(left+CLIP)*16] = entry.audio
            labels.append((left, left+CLIP, voice))
        return audio, labels

    def assign(self, evidence, local, prefix_ms, length_ms):
        mapping, disputed = align(evidence, local, prefix_ms)
        active = sorted({slot for a, b, slot in local if b > prefix_ms and a < prefix_ms+length_ms})
        for slot in active:
            if self.epoch:
                self.candidates += 1
            if slot in mapping:
                self.matches += 1
            elif slot in disputed or self.next_id >= 48:
                mapping[slot] = UNKNOWN
                self.disputes += 1
            else:
                self.next_id += 1
                mapping[slot] = f"P{self.next_id:03d}"
        rows = []
        for a, b, slot in local:
            left = max(0, a-prefix_ms)
            right = min(length_ms, b-prefix_ms)
            if left < right:
                rows.append((left, right, mapping[slot]))
        return rows, {slot: mapping[slot] for slot in active if mapping[slot] != UNKNOWN}

    def remember(self, pcm, rows, mapping, probabilities):
        self.epoch += 1
        if len(pcm) < PREFIX*16 or len(pcm) % 160:
            raise ValueError("Expected a complete benchmark epoch aligned to 10 ms")
        if self.mode == "tail":
            start = len(pcm)//16-PREFIX
            evidence = [(max(0, a-start), b-start, name) for a, b, name in rows if b > start]
            self.tail = pcm[-PREFIX*16:].copy(), evidence
        else:
            if probabilities.shape != (len(pcm)//160, 8):
                raise ValueError("Expected one native score vector per 10 ms of new audio")
            candidates = self.bank.copy()
            for slot, voice in mapping.items():
                selected = choose(probabilities, slot)
                if selected is None:
                    continue
                offset, quality = selected
                prior = self.bank.get(voice)
                if prior is None or quality >= prior.quality or self.epoch-prior.epoch >= 2:
                    candidates[voice] = Exemplar(pcm[offset:offset+CLIP*16], self.epoch, quality)
            ranking = sorted(candidates.items(), key=lambda pair: (pair[1].epoch, pair[1].quality),
                             reverse=True)
            self.bank = {voice: Exemplar(item.audio.copy(), item.epoch, item.quality)
                         for voice, item in ranking[:LIMIT] if self.epoch-item.epoch < 3}
        if self.retained_bytes > PREFIX*16*4:
            raise ValueError("Acoustic context exceeds budget")
