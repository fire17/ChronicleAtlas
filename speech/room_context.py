"""Keep the two-second cadence and isolate the cost and effect of older observations."""
from __future__ import annotations

import argparse
from collections import Counter, defaultdict
from pathlib import Path
import tempfile
import time

from .embeddings import fetch_encoder
from .fast_trial import score, summary
from .live_slots import LiveSlots
from .meetings import clips, overlap_metrics, simultaneous
from .mobile_live_bench import Encoder
from .mobile_stride import URL, DIGEST
from .models import fetch
from .pulse import Segmenter
from .pulse_bench import score as overlap_score
from .revisit import reconcile
from .smoke import report


def stream(engine, pcm):
    history_limit = engine.history_samples * 4
    previous, rows, elapsed = [], [], []
    for k in range(0, len(pcm), engine.block):
        start = time.perf_counter()
        current = engine.push(pcm[k:k+engine.block])
        rows.extend(reconcile(previous, engine.previous_evidence, withhold_conflicts=True))
        previous = current
        elapsed.append(time.perf_counter()-start)
        if engine.history.nbytes > history_limit:
            raise ValueError("Unbounded history")
        if any(a < engine.elapsed-4000 or b > engine.elapsed-2000
               for a, b, _ in engine.previous_evidence):
            raise ValueError("Attempted to revise outside the prior 2 s block")
    rows.extend(previous)
    return rows, elapsed


def trial(net, cam, root, shard):
    import numpy as np
    totals, overlap, costs = defaultdict(Counter), defaultdict(Counter), defaultdict(list)
    timings = [("short", 2000, 2400), ("long", 8000, 2400), ("long_clean", 8000, 6000)]
    for i, (pcm, truth) in enumerate(clips(root, True, shard=shard)):
        source = simultaneous(truth)
        # Rotate first position so one policy does not always initialize the models.
        for name, history, clean in timings[i:]+timings[:i]:
            live = LiveSlots(net, cam, history_ms=history, clean_ms=clean)
            hyp, elapsed = stream(live, pcm)
            result = score(truth, hyp)
            result.update(seconds=len(pcm)/16000, elapsed=sum(elapsed), calls=live.calls,
                          samples=live.samples)
            totals[name].update(result)
            costs[name].extend(elapsed)
            overlap[name].update(overlap_score(source, simultaneous(hyp)))
            report(f"excerpt_{i+1}_{name}", summary(result))
    for name, result in totals.items():
        report("overall_"+name, dict(**summary(result), **overlap_metrics(overlap[name]),
                                     calls=result["calls"], evidence_s=result["samples"]/16000,
                                     block_p95_ms=float(np.quantile(costs[name], .95))*1000))


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--allow-download", action="store_true", required=True)
    p.add_argument("--shard", choices=(0, 1, 2), type=int, default=1)
    args = p.parse_args()
    print("AMI Meeting Corpus SDM, AMI Consortium, University of Edinburgh, CC BY 4.0.")
    print(f"Zero-based shard {args.shard}, first three 180 s excerpts at 60 s, all overlap, no collar.")
    print("Linux single-thread ONNX. Session-local speaker IDs. Same output cadence and revision.")
    with tempfile.TemporaryDirectory() as folder:
        root = Path(folder)
        path = fetch(root/"segments.onnx", URL, 5992913, DIGEST, args.allow_download)
        net = Segmenter(path, threads=1)
        cam = Encoder(fetch_encoder(root, "campplus", True))
        trial(net, cam, root, args.shard)


if __name__ == "__main__":
    main()
