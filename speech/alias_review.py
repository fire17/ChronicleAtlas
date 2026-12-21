"""Review-only alias candidates. Original profile assignments are never rewritten."""
from __future__ import annotations

from dataclasses import dataclass
from math import isfinite

POLICIES = ("once", "repeat", "cautious")


@dataclass(frozen=True)
class Witness:
    begin_ms: int
    end_ms: int
    pair: tuple[int, int]
    overlap: float


@dataclass(frozen=True)
class Proposal:
    session: str
    generation: int
    pair: tuple[int, int]
    citations: tuple[tuple[int, int], ...]


@dataclass(frozen=True)
class Decision:
    revision: int
    proposal: Proposal
    accept: bool


def vote(begin_ms, end_ms, scores, overlap):
    """One strong match and one plausible match, separated from alternatives."""
    if (begin_ms < 0 or end_ms-begin_ms < 3000 or not 0 <= overlap <= 1
            or len(scores) > 32 or not all(isfinite(x) for x in scores)):
        raise ValueError("Invalid evidence")
    ranked = sorted(range(len(scores)), key=scores.__getitem__, reverse=True)
    if len(ranked) < 2:
        return None
    first, second = ranked[:2]
    if scores[first] < .55 or scores[second] < .32:
        return None
    if len(ranked) > 2 and scores[second]-scores[ranked[2]] < .08:
        return None
    return Witness(begin_ms, end_ms, tuple(sorted((first, second))), overlap)


def proposals(session, generation, witnesses, concurrent, policy):
    """Only time references survive. Keep at most two witnesses per possible profile pair."""
    if policy not in POLICIES or not session or generation < 0:
        raise ValueError("Unknown review policy or recording revision")
    limit = .2 if policy == "cautious" else .5
    needed = 1 if policy == "once" else 2
    records = {}
    blocked = {tuple(sorted(pair)) for pair in concurrent}
    last = -1
    for row in witnesses:
        if row.begin_ms < last:
            raise ValueError("Unordered witnesses")
        last = row.begin_ms
        i, j = row.pair
        if (not 0 <= i < j < 32 or row.begin_ms < 0 or row.end_ms-row.begin_ms < 3000
                or not 0 <= row.overlap <= 1):
            raise ValueError("Invalid witness")
        if row.pair in blocked or row.overlap >= limit:
            continue
        history = records.setdefault(row.pair, [])
        if len(history) < needed and (not history or row.begin_ms-history[-1][1] >= 1000):
            history.append((row.begin_ms, row.end_ms))
    return tuple(Proposal(session, generation, key, tuple(times))
                 for key, times in records.items() if len(times) == needed)


def projection(session, generation, candidates, events, *, concurrent=(), as_of=None):
    """Rebuild a display-only one-hop alias map from explicit accept or revoke events."""
    blocked = {tuple(sorted(pair)) for pair in concurrent}
    available = set(candidates)
    active = {}
    if as_of is not None and not 0 <= as_of <= len(events):
        raise ValueError("Revision out of bounds")
    for rev, event in enumerate(events, 1):
        if as_of is not None and rev > as_of:
            break
        proposal = event.proposal
        i, j = proposal.pair
        if (event.revision != rev or type(event.accept) is not bool or proposal not in available
                or proposal.session != session or proposal.generation != generation
                or not 0 <= i < j < 32 or (i, j) in blocked or len(proposal.citations) != 2):
            raise ValueError("Stale or ineligible review decision")
        first, second = proposal.citations
        if (first[0] < 0 or first[1]-first[0] < 3000 or second[1]-second[0] < 3000
                or second[0]-first[1] < 1000):
            raise ValueError("Insufficient independent evidence")
        if event.accept:
            if any(k in active or k in active.values() for k in (i, j)):
                raise ValueError("Ambiguous or transitive alias")
            active[j] = i
        elif active.get(j) != i:
            raise ValueError("No matching alias to revoke")
        else:
            del active[j]
    return active
