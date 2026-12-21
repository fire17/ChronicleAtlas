"""Short solo retrieval from matched 1/3/8 second materials in the same AMI session."""
from __future__ import annotations

import argparse
from collections import Counter, defaultdict
from pathlib import Path
import tempfile

from .anchor_windows import RATE, metrics, observations, pooled, score, timed
from .core import cosine
from .embeddings import encoder, fetch_encoder
from .meetings import clips
from .smoke import report


def prepare(net, priors):
    """The concatenated audio for each comparison is identical across policies."""
    banks, costs = defaultdict(dict), Counter()
    for who, pcm in priors.items():
        if len(pcm) != 8*RATE:
            raise ValueError("Insufficient prior speech")
        for seconds in (1, 3, 8):
            key = f"concat{seconds}"
            vector, cost = timed(net, pcm[:seconds*RATE])
            banks[key][who] = vector
            costs[key] += cost
        units = [timed(net, pcm[i:i+RATE]) for i in range(0, len(pcm), RATE)]
        for count in (3, 8):
            key = f"pooled{count}"
            banks[key][who] = pooled([vec for vec, _ in units[:count]])
            costs[key] += sum(duration for _, duration in units[:count])
        pairs = [timed(net, pcm[i:i+2*RATE]) for i in range(0, len(pcm), 2*RATE)]
        banks["pooled4x2"][who] = pooled([vec for vec, _ in pairs])
        costs["pooled4x2"] += sum(duration for _, duration in pairs)
    return banks, costs


def run(root, net, label, shard):
    overall, elapsed, queries_ms = Counter(), Counter(), Counter()
    hits = defaultdict(Counter)
    for i, (pcm, truth) in enumerate(clips(root, True, shard=shard, start_s=240, end_s=420)):
        priors, queries, counts, query_s = observations(pcm, truth, net)
        report(f"{label}_session{i}", dict(**counts, one=len(queries["one"]),
                                           three=len(queries["three"])))
        overall.update(counts)
        if not priors:
            continue
        banks, costs = prepare(net, priors)
        elapsed.update(costs)
        queries_ms.update({k: 1000*v for k, v in query_s.items()})
        for kind, rows in queries.items():
            for name, bank in banks.items():
                for target, query in rows:
                    scores = {key: cosine(query, prior) for key, prior in bank.items()}
                    hits[kind, name].update(score(target, scores))
    if not hits:
        raise ValueError("No reference and query material")
    report(f"{label}_observations", dict(**overall))
    report(f"{label}_profile_ms", {k: 1000*v/overall["profiles"] for k, v in elapsed.items()})
    for (kind, name), counts in sorted(hits.items()):
        report(f"{label}_{kind}_{name}", dict(**metrics(counts),
                                               query_ms=queries_ms[kind]/counts["requests"]))


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--allow-download", action="store_true", required=True)
    args = p.parse_args()
    print("AMI SDM, AMI Consortium and University of Edinburgh, CC BY 4.0.")
    print("First three sessions each in validation shard 2 and test shard 2. New time ranges.")
    print("Within each session use seconds 240–330 for prior support and 330–420 for queries.")
    print("Annotations supply solo regions with 50 ms margins. Continuous 1 s and 3 s queries.")
    print("Middle is the center second of each 3 s query. Profile assembly uses longest regions first.")
    print("0.55 threshold and 0.08 margin. Missing gallery trials drop the target before matching.")
    print("Precision and abstention on enrolled queries. New and unknown count as abstentions.")
    print("Uncompressed 16 kHz, WeSpeaker ResNet34, one CPU thread, no gating, segmentation or ASR.")
    with tempfile.TemporaryDirectory() as directory:
        root = Path(directory)
        net = encoder(fetch_encoder(root, "wespeaker", True), threads=1)
        for label, shard in (("validation", 5), ("test", 2)):
            run(root, net, label, shard)


if __name__ == "__main__":
    main()
