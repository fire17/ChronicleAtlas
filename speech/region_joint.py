"""Frozen local voice corroboration with a partial encoder path and a no-roster conflict veto."""
from __future__ import annotations

import argparse
from collections import Counter, defaultdict
from pathlib import Path
import tempfile
import time

from .joint_baseline import CASES, PINNED, verify_local
from .region_look import probe
from .region_probe import verify

BLANK = (-1, -1)
LOCAL = ("strict", "relaxed", "partial", "union")
RULES = ("base", "region", *LOCAL, "joined", *(name+"_joined" for name in LOCAL))
OTHER = (332873172, "38e0c86a8104585c577badd707ca4331e20fa2c645f46180af0b7bcdecff9249")


def independent(root):
    """Disjoint public readers chosen solely by archive order and material duration."""
    import pyarrow.parquet as pq
    from .entry_fixtures import BASE, PREVIOUS, speech
    from .models import fetch
    path = fetch(root/"other.parquet", f"{BASE}/other/test/0000.parquet", *OTHER, True)
    rows = defaultdict(list)
    data = pq.ParquetFile(path)
    for batch in data.iter_batches(batch_size=12, use_threads=False, columns=["speaker_id", "audio"]):
        for record in batch.to_pylist():
            key = record["speaker_id"]
            if key in PREVIOUS or len(rows[key]) >= 3:
                continue
            pcm = speech(record["audio"]["bytes"])
            if len(pcm) >= 62400:
                rows[key].append((pcm, None))
        if sum(len(utterances) == 3 for utterances in rows.values()) >= 16:
            break
    candidates = [items for items in rows.values() if len(items) == 3][:16]
    if len(candidates) < 16:
        raise ValueError("Not enough held-out material")
    return candidates


def allow_one(claim, votes):
    """One encoder confirms in both shifted views, with no strong counter-evidence."""
    if claim < 0 or len(votes) != 2 or any(len(row) != 2 for row in votes):
        return False
    return (any(all(k == claim for k in row) for row in votes)
            and all(k in (-1, claim) for row in votes for k in row))


def partial(profiles, views, labels):
    """Use exactly the strict threshold for each eligible encoder and each view."""
    import numpy as np
    results = []
    for channel, claim in enumerate(labels):
        votes = []
        for roster, local in zip(profiles, views, strict=True):
            both = []
            for scores in local[:, channel] @ roster.T:
                i, j = np.argsort(-scores)[:2]
                both.append(int(i) if scores[i] >= .43 and scores[i]-scores[j] >= .105 else -1)
            votes.append(both)
        results.append(claim if allow_one(claim, votes) else -1)
    return tuple(results)


def corroborate(roster, views, claims, samples):
    from acoustics.separate import assign
    if len(views) != len(roster):
        return dict.fromkeys(LOCAL, BLANK)
    tests = {}
    for name, level, gap in (("strict", .43, .105), ("relaxed", .32, .06)):
        agreement = assign(roster, views, minimum=level, margin=gap)
        tests[name] = tuple(k if k == j else -1 for k, j in zip(claims, agreement, strict=True))
    tests["partial"] = (partial(roster, views, claims) if 9600 <= samples <= 17600
                        else tests["strict"])
    tests["union"] = tuple(max(a, b) for a, b in zip(tests["partial"], tests["relaxed"], strict=True))
    return tests


def include_veto(claims, veto):
    results = dict(claims)
    for name in ("region", *LOCAL):
        key = "joined" if name == "region" else name+"_joined"
        results[key] = tuple(-1 if k in veto else value for k, value in enumerate(claims[name]))
    return results


def record(case, labels, missing, order, out):
    if case in CASES[5:]:
        active = [i for i in labels if i >= 0]
        allowed = {0, 1} if case == "alternating" else {0}
        out.update(pair=int(len(active) == 2), any=int(bool(active)), single=int(len(active) == 1),
                   wrong_single=int(len(active) == 1 and active[0] not in allowed),
                   absent_any=int(any(i not in allowed for i in active)),
                   second_absent=int(case != "alternating" and 1 in active))
        return
    expected = (2 if case == "replacement" else 0, 1)
    for truth, slot in zip(expected, order, strict=True):
        guess = labels[slot]
        if guess >= 0:
            out["assigned"] += 1
            out["correct" if guess == truth else "wrong"] += 1
    out["withheld"] += int(missing[order[1]] >= 0)


def trial(root, group):
    import numpy as np
    from acoustics.target_trial import (MODELS, Separator, vec, encoder, fetch_encoder, fetch,
                                        FILES, HELD, MORE, FOURTH, report, sources, cases, check,
                                        consistency, assign)
    name, url, size, sha = MODELS["clean"]
    worker = Separator(fetch(root/name, url, size, sha, True).read_bytes(), model="clean", threads=1)
    encoders = [encoder(fetch_encoder(root, key, True), 1) for key in ("campplus", "titanet")]
    phone = encoder(fetch_encoder(root, "wespeaker", True), 1)
    sets = dict(initial=FILES, held=HELD, more=MORE, fourth=FOURTH)
    voices = independent(root) if group == "unseen" else sources(root, sets[group])
    profiles = [np.stack([vec(e, v[0][0]) for v in voices]) for e in encoders]
    stats = defaultdict(Counter)
    elapsed = Counter()
    duration = 0.
    for case, ids, x, y, noise, a, b in cases(voices):
        mix = x+y+noise
        duration += len(mix)/16000
        start = time.perf_counter()
        split = worker.compare(mix)
        region = check(split, mix, a, b)
        accepted, stable = region.accepted, split.usable()
        full = reduced = BLANK
        if stable:
            views = [np.stack([np.stack([vec(e, s) for s in lane])
                               for lane in (split.a, split.b)]) for e in encoders]
            roster = [p[ids] for p in profiles]
            full = assign(roster, views)
        base_s = time.perf_counter()-start
        if stable:
            smaller = [p[[0, 2]] for p in roster]
            reduced = assign(smaller, views)
        local, crop_s = [], 0.
        normal = dict.fromkeys(LOCAL, BLANK)
        missing = dict.fromkeys(LOCAL, BLANK)
        if accepted:
            start = time.perf_counter()
            for e in encoders:
                try:
                    local.append(np.stack([np.stack([vec(e, s[a:b]) for s in lane])
                                           for lane in (split.a, split.b)]))
                except ValueError:
                    break
            normal = corroborate(roster, local, full, b-a)
            crop_s = time.perf_counter()-start
            missing = corroborate(smaller, local, reduced, b-a)
        normal.update(base=full, region=full if accepted else BLANK)
        missing.update(base=reduced, region=reduced if accepted else BLANK)
        inspected = {k: probe(phone, split.a[k], a, b) for k in range(2)
                     if accepted and max(full[k], reduced[k]) >= 0}
        veto = {k for k, result in inspected.items() if result.joined}
        normal, missing = include_veto(normal, veto), include_veto(missing, veto)
        order, _ = consistency(np.stack([x[a:b], y[a:b]]), split.a[:, a:b])
        for rule in RULES:
            source = "region" if rule == "joined" else rule.removesuffix("_joined")
            elapsed[rule] += base_s+(crop_s if source in LOCAL else 0.)
            if rule != source:
                elapsed[rule] += sum(result.joined_s for k, result in inspected.items()
                                     if normal[source][k] >= 0)
            row = stats[case, rule]
            row.update(events=1, eligible=int(accepted), stable=int(stable), encoded=int(len(local) == 2))
            record(case, normal[rule], missing[rule], order, row)
    if group in PINNED:
        verify(stats, group)
        verify_local(stats, group)
    for case in CASES:
        for rule in RULES:
            values = stats[case, rule]
            if case in CASES[:5]:
                values.update(opportunities=2*values["events"], eligible_slots=2*values["eligible"],
                              lost=stats[case, "region"]["correct"]-values["correct"])
            report(f"joint_{group}_{case}_{rule}", dict(values))
    report(f"joint_{group}_timing", dict(duration=duration, **{k: v/duration for k, v in elapsed.items()}))


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--allow-download", action="store_true", required=True)
    p.add_argument("--group", choices=(*PINNED, "unseen"), required=True)
    args = p.parse_args()
    print("LibriSpeech test-clean controls and disjoint test-other. Panayotov et al. CC BY 4.0.")
    print("Original local baselines 5a8a330b3558b29de8dc077c0b389f24f20d1174, Actions 50748052098.")
    print("One strong local encoder requires both shifts and no strong contrary vote at 600–1100 ms.")
    print("At 400 ms, partial uses strict. Union also permits two relaxed confirmations at any length.")
    print("Each real target gives two opportunities. Controls are counted per event. Lost vs region only.")
    print("Measured components per path, one CPU thread. Excludes loading, missing-profile replays and ASR.")
    with tempfile.TemporaryDirectory() as directory:
        trial(Path(directory), args.group)


if __name__ == "__main__":
    main()
