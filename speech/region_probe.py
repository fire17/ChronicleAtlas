"""Run against the exact pre-corroboration interruption study checkout on Actions."""
from __future__ import annotations

import argparse
from collections import Counter, defaultdict
from pathlib import Path
import tempfile

from .region_look import PROBES, probe

# In order, full issued, full wrong, region issued, region wrong in Actions run 50747079218.
ORDER = ("long", "late", "short", "phone", "replacement")
PINNED = {
    "initial": ((3, 0, 2, 0), (6, 0, 6, 0), (8, 3, 8, 3), (5, 1, 5, 1), (4, 4, 4, 4)),
    "held": ((9, 0, 9, 0), (12, 0, 12, 0), (9, 1, 6, 0), (12, 0, 8, 0), (11, 11, 11, 11)),
    "more": ((16, 0, 16, 0), (17, 0, 16, 0), (11, 0, 10, 0), (10, 0, 10, 0), (8, 8, 7, 7)),
    "fourth": ((12, 0, 12, 0), (9, 0, 9, 0), (6, 1, 4, 1), (7, 0, 7, 0), (8, 7, 7, 6)),
}


def verify(summary, group):
    for case, expected in zip(ORDER, PINNED[group], strict=True):
        actual = tuple(summary[case, mode][key] for mode in ("base", "region")
                       for key in ("assigned", "wrong"))
        if expected != actual:
            raise ValueError(f"Baseline drift {group} {case} expected {expected} got {actual}")


def trial(root, group):
    import numpy as np
    from acoustics.target_trial import (MODELS, Separator, vec, encoder, fetch_encoder, fetch,
                                        FILES, HELD, MORE, FOURTH, report, sources, cases, check,
                                        consistency, assign)
    name, url, size, sha = MODELS["clean"]
    worker = Separator(fetch(root/name, url, size, sha, True).read_bytes(), model="clean", threads=1)
    encoders = [encoder(fetch_encoder(root, key, True), 1) for key in ("campplus", "titanet")]
    phone = encoder(fetch_encoder(root, "wespeaker", True), 1)
    groups = dict(initial=FILES, held=HELD, more=MORE, fourth=FOURTH)
    voices = sources(root, groups[group])
    profiles = [np.stack([vec(model, v[0][0]) for v in voices]) for model in encoders]
    stats, costs = defaultdict(Counter), defaultdict(list)
    total = 0.
    for case, ids, x, y, noise, a, b in cases(voices):
        mix = x+y+noise
        total += len(mix)/16000.
        split = worker.compare(mix)
        if not split.usable():
            continue
        region = check(split, mix, a, b)
        views = [np.stack([np.stack([vec(model, sample) for sample in lane])
                           for lane in (split.a, split.b)]) for model in encoders]
        roster = [p[ids] for p in profiles]
        claims = assign(roster, views)
        withheld = assign([p[[0, 2]] for p in roster], views)
        examined = {}
        if region.accepted:
            for channel in range(2):
                if max(claims[channel], withheld[channel]) < 0:
                    continue
                examined[channel] = probe(phone, split.a[channel], a, b)
                if claims[channel] >= 0:
                    for method in PROBES:
                        costs[method].append(getattr(examined[channel], method+"_s"))

        # Only scoring can see the true separated sources and expected local identity.
        order, corr = consistency(np.stack([x[a:b], y[a:b]]), split.a[:, a:b])
        for method in ("base", "region", *PROBES):
            if method != "base" and not region.accepted:
                continue
            veto = {k for k, row in examined.items()
                    if method in PROBES and getattr(row, method)}
            labels = [claim if k not in veto else -1 for k, claim in enumerate(claims)]
            out = stats[case, method]
            out["eligible"] += 1
            if case in ("single", "gap", "alternating"):
                out["control_pair"] += int(min(labels) >= 0)
                if case in ("single", "gap"):
                    out["absent_claim"] += int(1 in labels)
                continue
            expected = (2 if case == "replacement" else 0, 1)
            for i, k in enumerate(order):
                if labels[k] >= 0:
                    out["assigned"] += 1
                    out["wrong"] += int(labels[k] != expected[i])
                    out["poor_signal"] += int(abs(corr[i]) < .50)
            out["withheld"] += int(withheld[order[1]] >= 0 and order[1] not in veto)
    verify(stats, group)
    for case in (*ORDER, "single", "gap", "alternating"):
        for method in ("base", "region", *PROBES):
            report(f"local_{group}_{case}_{method}", dict(stats[case, method]))
    for method, calls in costs.items():
        if calls:
            report(f"local_{group}_timing_{method}", dict(
                seconds=total, primary_claims=len(calls), evaluated=sum(v > 0 for v in calls),
                seconds_spent=sum(calls), rtf=sum(calls)/total,
                p95_ms=float(np.quantile(calls, .95)*1000)))


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--allow-download", action="store_true", required=True)
    p.add_argument("--group", choices=tuple(PINNED), required=True)
    args = p.parse_args()
    print("LibriSpeech test-clean, Panayotov et al., CC BY 4.0. Aggregate statistics only.")
    print("Baseline 9e66468789592517a61200f5aea1e8579171b96c and run 50747079218.")
    print("One WeSpeaker ResNet34, separately checking the primary lane, without the roster.")
    print("Timing includes additional primary-claim embeddings only, one Linux CPU thread.")
    with tempfile.TemporaryDirectory() as directory:
        trial(Path(directory), args.group)


if __name__ == "__main__":
    main()
