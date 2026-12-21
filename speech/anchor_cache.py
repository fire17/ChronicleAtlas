"""A bounded, anonymous, three-reference cache used only in the retrieval experiment."""
from __future__ import annotations

from itertools import combinations
from math import sqrt

from .core import cosine, unit


class Triplet:
    """Three disjoint observations per local identity. Keep no audio in the cache."""
    def __init__(self, vectors):
        if len(vectors) != 3:
            raise ValueError("Three separate observations required")
        self.rows = tuple(tuple(unit(row)) for row in vectors)
        if len({len(row) for row in self.rows}) != 1:
            raise ValueError("One embedding dimension required")
        similarities = {pair: cosine(self.rows[pair[0]], self.rows[pair[1]])
                        for pair in combinations(range(3), 2)}
        self.closest = max(similarities, key=similarities.get)
        # Reuse the phone's novelty boundary. Only one supported pair implies
        # that exactly one anchor is isolated from both of the others.
        self.isolated = sum(value >= .32 for value in similarities.values()) == 1
        # ||a+b||² = 2+2<a,b> for unit vectors. Reuse three query dot products.
        self.norms = {pair: sqrt(max(0., 2+2*value)) for pair, value in similarities.items()}
        self.total = sqrt(max(0., 3+2*sum(similarities.values())))
        if self.total < 1e-6 or min(self.norms.values()) < 1e-6:
            raise ValueError("Ill-conditioned reference set")

    def scores(self, query):
        values = [cosine(query, row) for row in self.rows]
        first, middle, _ = sorted(range(3), key=values.__getitem__, reverse=True)
        def pair(indices):
            i, j = indices
            return (values[i]+values[j])/self.norms[indices]
        center, closest = sum(values)/self.total, pair(self.closest)
        return dict(centroid=center, maximum=values[first], median=values[middle],
                    closest=closest, nearest=pair(tuple(sorted((first, middle)))),
                    conditional=closest if self.isolated else center)


class Cache:
    """Instances are scoped to one simulated session. Queries cannot create new profiles."""
    LIMIT = 32

    def __init__(self, observations):
        if not 0 < len(observations) <= self.LIMIT:
            raise ValueError("Capacity exceeded or empty cache")
        self.references = {key: Triplet(rows) for key, rows in observations.items()}
        if len({len(value.rows[0]) for value in self.references.values()}) != 1:
            raise ValueError("Inconsistent embedding dimensions")

    @property
    def float32_bytes(self):
        return sum(4*len(row) for ref in self.references.values() for row in ref.rows)

    def compare(self, query):
        sample = unit(query)
        return {key: ref.scores(sample) for key, ref in self.references.items()}

    def substitute(self, recipient, guest):
        """Drop the guest identity and replace one recipient excerpt in a separate snapshot."""
        if recipient == guest or recipient not in self.references or guest not in self.references:
            raise ValueError("Need two distinct profiles")
        snapshot = {key: ref.rows for key, ref in self.references.items() if key != guest}
        snapshot[recipient] = snapshot[recipient][:2]+self.references[guest].rows[2:]
        return Cache(snapshot)
