"""Causal agreement check between two session-local anonymous speaker indexes."""
from __future__ import annotations

from array import array

from .core import UNKNOWN
from .room_overlap import union

N = 32


def index(tag):
    if not isinstance(tag, str) or not tag.startswith("S") or not tag[1:].isdecimal():
        raise ValueError("Invalid anonymous profile")
    i = int(tag[1:])-1
    if i not in range(N):
        raise ValueError("Invalid anonymous profile")
    return i


class Agreement:
    """No audio or vectors. Never change an input index or fill an abstention."""
    def __init__(self):
        self.cells = array("I", [0]) * (N*N)
        self.end = 0

    def observe(self, begin, end, proposed, witness):
        if begin < self.end or not begin < end <= begin+30040:
            raise ValueError("Unordered or overlong file")
        # Only unmasked, known solo intervals may vote, and every sample votes once.
        def clean(rows):
            items = sorted((max(a, begin), min(b, end), index(s)) for a, b, s in rows
                           if s != UNKNOWN and a < end and b > begin)
            if any(a >= b or (i and items[i-1][1] > a)
                   for i, (a, b, _) in enumerate(items)):
                raise ValueError("Only disjoint nonempty assertions may vote")
            return items

        left, right = clean(proposed), clean(witness)
        pairs, missing = [], []
        for a, b, i in left:
            cursor = a
            for c, d, j in right:
                x, y = max(c, a), min(d, b)
                if y <= x:
                    continue
                if cursor < x:
                    missing.append((cursor, x))
                pairs.append((x, y, i, j))
                cursor = y
            if cursor < b:
                missing.append((cursor, b))
        # Halve all counts together before overflow. Preserve relative strength
        # while preventing an old dominant pair from extending forever.
        if max(self.cells) >= 120_000:
            for k in range(len(self.cells)):
                self.cells[k] //= 2
        for a, b, i, j in pairs:
            self.cells[i*N+j] += b-a
        self.end = end
        disputed = []
        for a, b, i, j in pairs:
            support = self.cells[i*N+j]
            row = max(self.cells[i*N+k] for k in range(N) if k != j)
            column = max(self.cells[k*N+j] for k in range(N) if k != i)
            if support < 600 or support <= 1.25*max(row, column):
                disputed.append((a, b))
        return union(disputed), union(disputed, missing)
