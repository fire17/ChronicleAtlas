"""Hold out AMI validation recordings to test lower-burst native configurations."""
from __future__ import annotations

import argparse
from collections import Counter, defaultdict
from pathlib import Path
import tempfile

from .fast_trial import score, summary
from .meetings import clips, overlap_metrics, simultaneous
from .nemotron import model_path
from .pulse_bench import score as overlap_score
from .room_stream import run
from .smoke import report
from .stream_abi import Library

# Center, future context and speaker cache are in 80 ms coarse encoder units.
PLANS = {
    "reference": (100, 1, 264),
    "half": (50, 1, 264),
    "compact": (50, 1, 128),
    "lookahead": (50, 4, 128),
}


def trial(lib, path, root, shard):
    import numpy as np
    recordings = list(clips(root, True, shard=shard))
    for name, (center, right, cache) in PLANS.items():
        measured = defaultdict(list)
        total, overlaps = Counter(), Counter()
        with lib.model(path, center, right_frames=right, cache_frames=cache) as model:
            for i, (pcm, truth) in enumerate(recordings):
                calls = []
                hyp, _, scheduled, elapsed, cpu = run(lib, model, pcm, bursts=calls)
                if len(calls) < 2:
                    raise ValueError("Expected multiple emissions")
                measured["initial"].append(calls[0])
                measured["repeated"].extend(calls[1:])
                measured["lag"].extend(scheduled)
                result = score(truth, hyp)
                result.update(seconds=len(pcm)/16000, elapsed=elapsed, cpu=cpu)
                total.update(result)
                overlaps.update(overlap_score(simultaneous(truth), simultaneous(hyp)))
                report(f"recording_{i+1}_{name}", summary(result))
        metrics = dict(**summary(total), **overlap_metrics(overlaps),
                       cpu_seconds_per_second=total["cpu"]/total["seconds"],
                       initial_ms=float(np.median(measured["initial"])),
                       p95_push_ms=float(np.quantile(measured["repeated"], .95)),
                       serial_p95_ms=float(np.quantile(measured["lag"], .95)))
        report("budget_"+name, metrics)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--allow-download", action="store_true", required=True)
    p.add_argument("--library", type=Path, required=True)
    p.add_argument("--shard", type=int, choices=(3, 4, 5), default=3)
    args = p.parse_args()
    print("AMI SDM, AMI Consortium, University of Edinburgh, CC BY 4.0.")
    print(f"Validation shard {args.shard-3}. First three sessions, 60–240 s. All overlap, no collar.")
    print("Linux C API single-stream CPU. 80 ms input pushes. Timings exclude model load.")
    print("Repeated p95 includes only nonfirst productive pushes and excludes the final flush.")
    print("Screen for reduced repeated p95, <=1pp DER and coverage cost, <=0.5pp wrong cost.")
    with tempfile.TemporaryDirectory() as folder:
        root = Path(folder)
        trial(Library(args.library), model_path(root, True), root, args.shard)


if __name__ == "__main__":
    main()
