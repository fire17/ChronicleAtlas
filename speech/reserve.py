"""Test a bounded queue for rejected speaker observations in a two-second stream."""
from __future__ import annotations

from collections import deque

from .core import Registry, UNKNOWN, cosine, unit


class Reserve:
    """Preserve the primary policy. Reconsider only repeated, disjoint observations."""

    def __init__(self):
        self.registry = Registry()
        self.pending = deque(maxlen=12)
        self.block = 0
        self.recovered = 0

    def assign(self, observations):
        self.block += 1
        while self.pending and self.pending[0][0] < self.block-30:
            self.pending.popleft()
        labels = self.registry.assign(observations)
        occupied = set(labels.values()) - {UNKNOWN}
        for t, (raw, duration) in observations.items():
            if labels[t] != UNKNOWN or duration < 850 or raw is None:
                continue
            x = unit(raw)
            # Consecutive calls share two seconds of audio. Do not corroborate an
            # observation with another observation derived from the same samples.
            possible = [(cosine(x, old), j) for j, (block, old) in enumerate(self.pending)
                        if self.block-block >= 2]
            similarity, j = max(possible, default=(-1., None))
            if similarity < .58:
                self.pending.append((self.block, x))
                continue
            prior = self.pending[j][1]
            joint = unit(a+b for a, b in zip(x, prior))
            profiles = self.registry.profiles
            ranked = sorted(((cosine(joint, p), i) for i, p in enumerate(profiles)), reverse=True)
            best, i = ranked[0] if ranked else (-1., None)
            gap = best - (ranked[1][0] if len(ranked)>1 else -1.)
            if best < .45 and similarity-best >= .15 and len(profiles) < self.registry.capacity:
                i = len(profiles)
                profiles.append(joint)
            elif best < .60 or gap < .06:
                continue
            name = f"S{i+1:03d}"
            if name in occupied:
                continue
            del self.pending[j]
            self.recovered += 1
            labels[t] = name
            occupied.add(name)
        return labels
