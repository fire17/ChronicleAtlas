"""Compare the app's full PCM reference with conditional re-encoding after a bad excerpt."""
from __future__ import annotations

import argparse
from collections import Counter, defaultdict
from itertools import permutations
from pathlib import Path
import tempfile

from .anchor_cache import Triplet
from .anchor_robustness import reader_audio
from .anchor_windows import RATE, partition, timed, verdict
from .core import UNKNOWN, cosine
from .embeddings import encoder, fetch_encoder
from .meetings import clips
from .mobile_stride import assign
from .signal_study import kotlin
from .smoke import report

METHODS = ("full", "trim")


def chosen(vectors):
    anchors = Triplet(vectors)
    return anchors.closest if anchors.isolated else (0, 1, 2)


def encode(net, jar, clips):
    if not clips:
        return []
    accepted, _ = kotlin(jar, clips)
    return [timed(net, pcm) if keep else (None, 0.) for keep, pcm in zip(accepted, clips, strict=True)]


def references(net, jar, pieces):
    """One original and one substituted observation per guest. Bound PCM scratch per owner."""
    import numpy as np
    outcomes, costs = {}, defaultdict(Counter)
    evidence = {owner: [timed(net, pcm) for pcm in parts] for owner, parts in pieces.items()}
    for owner in pieces:
        buffers, kept = {}, {}
        for guest in pieces:
            sources = ((owner, 0), (owner, 1), (guest, 2))
            keep = chosen([evidence[k][i][0] for k, i in sources])
            subset = tuple(sources[index] for index in keep)
            for support in (sources, subset):
                if support not in buffers:
                    buffers[support] = np.concatenate([pieces[k][i] for k, i in support])
            kept[guest] = (sources, subset)
        embeddings = dict(zip(buffers, encode(net, jar, list(buffers.values())), strict=True))
        for guest, (full, subset) in kept.items():
            raw, raw_s = embeddings[full]
            trimmed, trimmed_s = embeddings[subset]
            if raw is None:
                # A failed basic gate always blocks enrollment, including any retry.
                trimmed = None
            outcomes[owner, guest] = dict(full=raw, trim=trimmed)
            costs["clean" if owner == guest else "mistake"].update(
                profiles=1, removed=int(subset != full), removed_last=int(subset == full[:2]),
                veto_full=int(raw is None), veto_trim=int(trimmed is None), full_s=raw_s,
                trim_s=trimmed_s+sum(evidence[k][i][1] for k, i in full) if raw is not None else 0.)
    return outcomes, costs


def sequential(bank, probes):
    """Reproduce profile creation, visibility and updates in chronological query order."""
    profiles = [v for v in bank.values() if v is not None]
    owners = [key for key, value in bank.items() if value is not None]
    stats = Counter(starting_profiles=len(owners))
    for role, embedding in probes:
        stats["requests"] += 1
        known = role in owners
        if not known:
            stats["absent_requests"] += 1
        name = assign(profiles, embedding, set())
        if name == UNKNOWN:
            stats["unknown"] += 1
        elif len(profiles) > len(owners):
            stats["duplicate" if known else "first"] += 1
            owners.append(role)
        elif owners[int(name[1:])-1] == role:
            stats["correct"] += 1
        else:
            stats["wrong"] += 1
            if not known:
                stats["absent_wrong"] += 1
    return stats


def compare(bank, owner, guest, probes):
    result = Counter()
    for who, query in probes:
        if who not in (owner, guest):
            continue
        result["owners" if who == owner else "guests"] += 1
        status, key = ("unknown", None) if query is None else verdict({
            k: cosine(query, v) for k, v in bank.items() if v is not None})
        if who == owner:
            result[("correct" if key == owner else "wrong") if status == "link" else status] += 1
        else:
            result["guest_"+status] += 1
    return result


def evaluate(net, jar, priors, requests, *, natural=False):
    evidence, costs = references(net, jar, priors)
    totals = defaultdict(Counter)
    # Match trial 45. Both people must have a probe in at least one duration.
    enrolled = {who for rows in requests.values() for who, _ in rows}
    pairs = list(permutations([who for who in priors if who in enrolled], 2))
    for kind, queries in requests.items():
        vectors = encode(net, jar, [pcm for _, pcm in queries])
        probes = [(who, vector) for (who, _), (vector, _) in zip(queries, vectors, strict=True)]
        present = {who for who, _ in probes}
        for method in METHODS:
            normal = {k: evidence[k, k][method] for k in priors}
            if natural:
                totals[kind, "chronological", method].update(sequential(normal, probes))
            for owner, guest in pairs:
                if owner not in present and guest not in present:
                    continue
                bank = {k: v for k, v in normal.items() if k != guest}
                for state in ("clean", "mistake"):
                    if state == "mistake":
                        bank[owner] = evidence[owner, guest][method]
                    totals[kind, state, method].update(compare(bank, owner, guest, probes))
    return totals, costs


def room_windows(pcm, truth):
    import numpy as np
    prior, queries = partition(truth)
    profiles = {}
    for who, ranges in prior.items():
        samples = np.concatenate([pcm[a*16:b*16] for a, b in ranges])
        if len(samples) != 8*RATE:
            raise ValueError("Expected the full 8 s phone cap")
        profiles[who] = (samples[:3*RATE], samples[3*RATE:6*RATE], samples[6*RATE:])
    requests = {kind: [(who, pcm[a*16:b*16]) for who, a, b in sorted(queries[kind], key=lambda v: v[1])]
                for kind in ("one", "three")}
    return profiles, requests


def read_windows(root, further):
    groups = reader_audio(root, further=further)
    def part(pcm, seconds):
        start = (len(pcm)-seconds*RATE)//2
        return pcm[start:start+seconds*RATE]
    prior = {i: tuple(part(group[k], duration) for k, duration in enumerate((3, 3, 2)))
             for i, group in enumerate(groups)}
    queries = {kind: [(i, part(group[3], seconds)) for i, group in enumerate(groups)]
               for kind, seconds in (("one", 1), ("three", 3))}
    return prior, queries


def summarize(label, studies):
    scores, costs = defaultdict(Counter), defaultdict(Counter)
    for groups, timing in studies:
        for key, values in groups.items():
            scores[key].update(values)
        for key, values in timing.items():
            costs[key].update(values)
    for key, values in costs.items():
        report(f"wave_{label}_{key}_cost", dict(**values, ratio=(
            values["trim_s"]/values["full_s"] if values["full_s"] else None)))
    for (kind, state, method), values in sorted(scores.items()):
        report(f"wave_{label}_{kind}_{state}_{method}", dict(values))


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--allow-download", action="store_true", required=True)
    p.add_argument("--further", action="store_true")
    p.add_argument("--jar", required=True, type=Path)
    args = p.parse_args()
    print("Public LibriSpeech validation by Panayotov et al. and AMI SDM, CC BY 4.0.")
    print("Actual shared Kotlin signal gate. App-like sorted solo waveform, cap 8s, known boundaries.")
    print("Reference lengths 3+3+2 seconds. One misplaced guest in final 2 s for mistake condition.")
    print("Conditional retry scores three disjoint anchors then encodes the retained waveform.")
    print("Times sum full measured embedding durations per simulated update. No loading, JVM or IPC.")
    print("Chronological AMI includes speakers who had no prior. Other comparisons freeze the gallery.")
    with tempfile.TemporaryDirectory() as scratch:
        root, jar = Path(scratch), args.jar.resolve(strict=True)
        net = encoder(fetch_encoder(root, "wespeaker", True), threads=1)
        label = "additional" if args.further else "synthetic"
        summarize(label, [evaluate(net, jar, *read_windows(root, args.further))])
        sections = (("fresh_test", 1), ("fresh_validation", 4)) if args.further else (
            ("room_test", 2), ("room_validation", 3))
        start = 420 if args.further else 240
        for label, shard in sections:
            print(f"AMI {label} shard {shard%3}, first three sessions, {start}–{start+180}s.")
            sessions = clips(root, True, shard=shard, start_s=start, end_s=start+180)
            summarize(label, (evaluate(net, jar, *room_windows(pcm, truth), natural=True)
                              for pcm, truth in sessions))


if __name__ == "__main__":
    main()
