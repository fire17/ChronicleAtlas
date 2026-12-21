"""Only provisional short new-ID decisions may be vetoed. No new links may be proposed."""
from __future__ import annotations

from collections import Counter
from dataclasses import dataclass
import time

from .core import UNKNOWN, cosine
from .mobile_stride import assign

POLICIES = ("original", "minimum", "novel", "cam", "agreement")
SECONDARY = ("cam", "agreement")


@dataclass(frozen=True)
class Observation:
    owner: object
    begin_ms: int
    end_ms: int
    primary: object
    second: object
    primary_s: float = 0.
    second_s: float = 0.


def aligned(a, b):
    """Both models independently point to the same existing profile. Only a veto."""
    if len(a) < 2 or len(a) != len(b):
        return False
    i, j = sorted(range(len(a)), key=a.__getitem__, reverse=True)[:2]
    k, m = sorted(range(len(b)), key=b.__getitem__, reverse=True)[:2]
    return (i == k and a[i] >= .20 and b[i] >= .32 and
            a[i]-a[j] >= .08 and b[i]-b[m] >= .08)


def blocked(rule, sample, primary, secondary):
    if rule == "minimum":
        return True
    if rule == "novel":
        return any(cosine(sample.primary, v) >= .20 for v in primary)
    if rule == "cam" and sample.second is not None:
        scores = sorted((cosine(sample.second, v) for v in secondary if v is not None), reverse=True)
        return bool(scores and scores[0] >= .55 and (len(scores) == 1 or scores[0]-scores[1] >= .08))
    if rule == "agreement" and sample.second is not None and all(v is not None for v in secondary):
        return aligned([cosine(sample.primary, v) for v in primary],
                       [cosine(sample.second, v) for v in secondary])
    return False


def replay(initial, queries, rule):
    if rule not in POLICIES:
        raise ValueError("Unknown ablation")
    eligible = [obs for obs in initial if obs.primary is not None]
    primary = [obs.primary for obs in eligible]
    owners = [obs.owner for obs in eligible]
    secondary = [obs.second for obs in eligible]
    originals = set(owners)
    stats = Counter(starting_profiles=len(primary))
    stats["setup_s"] = sum(obs.primary_s+(obs.second_s if rule in SECONDARY else 0.) for obs in eligible)
    arrival, assigned, costs = {}, {}, []
    last = 0
    for sample in queries:
        if sample.begin_ms < last or sample.end_ms <= sample.begin_ms:
            raise ValueError("Expected disjoint chronological observations")
        last = sample.end_ms
        role = sample.owner
        known = role in owners
        if role not in originals:
            arrival.setdefault(role, sample.begin_ms)
        stats["requests"] += 1
        stats["absent_requests"] += int(not known)
        cost = sample.primary_s
        start = time.perf_counter()
        name = assign(primary, sample.primary, set())
        if len(primary) > len(owners):
            # Account for an extra encoder only on a short birth decision, or to
            # prepare the reference of a new longer voice needed by later checks.
            if rule in SECONDARY:
                cost += sample.second_s
                stats["secondary_calls"] += 1
            short = sample.end_ms-sample.begin_ms < 2000
            if owners and short and blocked(rule, sample, primary[:-1], secondary):
                primary.pop()
                name = UNKNOWN
                stats["blocked"] += 1
        costs.append(cost+time.perf_counter()-start)
        if name == UNKNOWN:
            stats["unknown"] += 1
        elif len(primary) > len(owners):
            stats["duplicate" if known else "first"] += 1
            owners.append(role)
            secondary.append(sample.second)
            if not known:
                assigned[role] = sample.end_ms-arrival[role]
        elif owners[int(name[1:])-1] == role:
            stats["correct"] += 1
        else:
            stats["wrong"] += 1
            stats["absent_wrong"] += int(not known)
    stats["arrivals"] += len(arrival)
    stats["never"] += len(arrival)-len(assigned)
    return stats, assigned, costs


def compare(initial, probes):
    baseline = None
    for policy in POLICIES:
        counts, latency, times = replay(initial, probes, policy)
        if baseline is None:
            baseline = latency
        counts.update(lost=sum(key not in latency for key in baseline),
                      later=sum(latency[k] > t for k, t in baseline.items() if k in latency))
        yield policy, counts, list(latency.values()), times
