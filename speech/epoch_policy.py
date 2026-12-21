"""Research-only session ID policies. Accept only anonymous unit vectors."""
from __future__ import annotations

from collections import Counter, defaultdict

from .core import UNKNOWN, cosine, unit
from .mobile_stride import assign


class EpochIndex:
    """Compare per-file linking with pinned and freshly supported slot bindings."""
    def __init__(self, mode):
        if mode not in {"per_file", "pinned", "supported"}:
            raise ValueError("Unknown experiment")
        self.mode = mode
        self.profiles = []
        self.bound = {}
        self.stats = Counter()

    def reset(self):
        self.bound.clear()

    def accept(self, observations):
        # No reference activity or entrant timing is available to this policy.
        result = self.bound.copy() if self.mode == "pinned" else {}
        for slot, vector in observations:
            old = self.bound.get(slot)
            if old is not None and self.mode != "per_file":
                if self.mode == "supported":
                    # A blocked proposal neither changes the prior profile nor
                    # reserves a new one. Retry when clean evidence next arrives.
                    if vector is not None:
                        sample = unit(vector)
                        index = int(old[1:])-1
                        sims = [cosine(v, sample) for v in self.profiles]
                        alternative = max((s for j, s in enumerate(sims) if j != index), default=-1.)
                        if sims[index] >= .42 and sims[index]-alternative >= .05:
                            result[slot] = old
                            continue
                    self.stats["veto"] += 1
                continue
            blocked = set(result.values())
            if self.mode != "per_file":
                blocked.update(self.bound.values())
            tag = assign(self.profiles, vector, blocked)
            if tag != UNKNOWN:
                if old is not None and old != tag:
                    self.stats["drift"] += 1
                if any(other != slot and prior == tag for other, prior in self.bound.items()):
                    self.stats["reuse"] += 1
                self.bound.setdefault(slot, tag)
                result[slot] = tag
        return result


def owner_counts(reference, tracks, mask, *, delay=43):
    """Measure late errors against anonymous ownership in ONLY the opening 30 s.

    All labels below are local scripted roles. Reference timing is scorer-only.
    """
    cuts = {p for a, b, _ in reference+tracks for p in (a, b)}
    cuts.update(p for a, b in mask for p in (a, b))
    intro, long_entry, back = (t+delay for t in (30_000, 70_000, 104_300))
    cuts.update((intro, long_entry, back))
    edges = sorted(cuts)
    evidence, sections = defaultdict(Counter), []
    for a, b in zip(edges, edges[1:]):
        actual = {name for x, y, name in reference if x <= a < y}
        labels = [tag for x, y, tag in tracks if x <= a < y]
        name = labels[0] if len(labels) == 1 and not any(x <= a < y for x, y in mask) else UNKNOWN
        if a < intro:
            if len(actual) == 1 and name != UNKNOWN:
                evidence[name][next(iter(actual))] += b-a
        else:
            sections.append((a, b-a, actual, name))
    owners = {}
    for name, c in evidence.items():
        strongest, total = c.most_common(1)[0]
        if total >= 1000 and total >= .8*sum(c.values()):
            owners[name] = strongest
    counts = Counter(sessions=1, trusted=len(set(owners.values())))
    for a, length, actual, name in sections:
        known = name != UNKNOWN
        owner = owners.get(name)
        if len(actual) > 1 and "D" in actual:
            counts["interrupt_overlap"] += length
            counts["interrupt_exposed"] += length*known
        if len(actual) != 1:
            continue
        role = next(iter(actual))
        if a < back:
            counts["away"] += length
            counts["ghost"] += length*(owner == "C")
        if role == "D":
            counts["entrant"] += length
            counts["entrant_claim"] += length*known
            counts["entrant_prior"] += length*(owner is not None)
            if a < long_entry:
                counts["short"] += length
                counts["short_prior"] += length*(owner is not None)
        elif role in {"A", "B"}:
            counts["continuing"] += length
            counts["continuity"] += length*(owner == role)
        elif role == "C" and a >= back:
            counts["return"] += length
            counts["return_correct"] += length*(owner == "C")
            counts["return_wrong"] += length*(owner in {"A", "B"})
    counts["any_merge"] = int(counts["entrant_prior"] >= 100)
    return counts
