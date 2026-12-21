"""CPU native streaming trial. Vary only the center chunk within a fixed V3 preset."""
from __future__ import annotations

import argparse
from collections import Counter, defaultdict
from pathlib import Path
import tempfile
import time

from .fast_trial import score, summary
from .meetings import clips, overlap_metrics, simultaneous
from .nemotron import model_path
from .pulse_bench import score as overlap_score
from .smoke import report
from .stream_abi import Library


def advance(delays, count, samples):
    """Raw frame delay in audio ms, measured at push return, excluding compute time."""
    elapsed = samples//16
    if count < len(delays) or count*10 > elapsed+100:
        raise ValueError("Invalid native frame clock")
    delays.extend(max(0, elapsed-(k+1)*10) for k in range(len(delays), count))


def run(lib, model, pcm, *, bursts=None):
    import numpy as np
    delays, scheduled = [], []
    # An 80 ms push is the native coarse encoder cadence. Simulate real-time arrivals
    # with one serial, non-dropping consumer and include any work queued before a push.
    available_ms = 0.
    wall, cpu = time.perf_counter(), time.process_time()
    with lib.session(model) as stream:
        for k in range(0, len(pcm), 1280):
            block = pcm[k:k+1280]
            start = time.perf_counter()
            count = lib.feed(stream, block)
            end_ms = (k+len(block))/16
            elapsed_ms = (time.perf_counter()-start)*1000
            available_ms = max(available_ms, end_ms)+elapsed_ms
            if bursts is not None and count > len(delays):
                bursts.append(elapsed_ms)
            advance(delays, count, k+len(block))
            scheduled.extend(max(0, available_ms-(i+1)*10) for i in range(len(scheduled), count))
        before = time.perf_counter()
        count = lib.finish(stream)
        available_ms += (time.perf_counter()-before)*1000
        advance(delays, count, len(pcm))
        scheduled.extend(max(0, available_ms-(i+1)*10) for i in range(len(scheduled), count))
        turns = lib.intervals(stream)
    wall, cpu = time.perf_counter()-wall, time.process_time()-cpu
    if abs(count*10-len(pcm)/16) > 100 or not turns:
        raise ValueError("Native diarization did not cover the input")
    return turns, np.asarray(delays), np.asarray(scheduled), wall, cpu


def trial(lib, path, root, shard):
    import numpy as np
    totals, overlap = defaultdict(Counter), defaultdict(Counter)
    delays, scheduled = defaultdict(list), defaultdict(list)
    configs = [("preset", 0), ("medium", 100), ("short", 50)]
    # One model at a time. Do not retain other sessions or share the native speaker cache.
    for model_name, chunks in configs:
        with lib.model(path, chunk_frames=chunks) as model:
            for i, (pcm, truth) in enumerate(clips(root, True, shard=shard)):
                hyp, lag, dispatch, elapsed, cpu = run(lib, model, pcm)
                result = score(truth, hyp)
                result.update(seconds=len(pcm)/16000, elapsed=elapsed, cpu=cpu)
                totals[model_name].update(result)
                delays[model_name].append(lag)
                scheduled[model_name].append(dispatch)
                overlap[model_name].update(overlap_score(simultaneous(truth), simultaneous(hyp)))
                report(f"excerpt_{i+1}_{model_name}", summary(result))
    for name, result in totals.items():
        lag, simulated = np.concatenate(delays[name]), np.concatenate(scheduled[name])
        report("overall_"+name, dict(**summary(result), **overlap_metrics(overlap[name]),
                                     cpu_seconds_per_second=result["cpu"]/result["seconds"],
                                     raw_lag_p50_ms=float(np.quantile(lag, .5)),
                                     raw_lag_p95_ms=float(np.quantile(lag, .95)),
                                     serial_p95_ms=float(np.quantile(simulated, .95))))


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--allow-download", action="store_true", required=True)
    p.add_argument("--library", type=Path, required=True)
    p.add_argument("--shard", choices=(0, 1, 2), type=int, default=2)
    args = p.parse_args()
    print("AMI SDM, AMI Consortium, University of Edinburgh, CC BY 4.0.")
    print(f"Zero-based shard {args.shard}. First three 180 s excerpts at 60 s. All overlap, no collar.")
    print("Native CPU with stateful 80 ms pushes. Model load excluded, CPU seconds include all threads.")
    print("Delays describe availability of raw frames. Final segments scored after flushing.")
    with tempfile.TemporaryDirectory() as folder:
        root = Path(folder)
        lib = Library(args.library)
        trial(lib, model_path(root, True), root, args.shard)


if __name__ == "__main__":
    main()
