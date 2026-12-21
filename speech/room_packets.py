"""Keep AOSC and model context fixed. Vary only caller packet boundaries."""
from __future__ import annotations

import argparse
from collections import Counter, defaultdict
from pathlib import Path
import tempfile
import time

from .fast_trial import score, summary
from .meetings import clips
from .nemotron import model_path
from .smoke import report
from .stream_abi import Library

METHODS = ("packet80", "packet640", "aligned")


def chunks(samples, method):
    """A 160 ms primer then 1 s packets hits the observed 8.16 s release boundary."""
    size = {"packet80": 1280, "packet640": 10240, "aligned": 16000}[method]
    start = 0
    while start < samples:
        end = min(samples, start+(2560 if method == "aligned" and not start else size))
        yield start, end
        start = end


def measure(lib, model, pcm, method):
    ready = []
    busy = []
    queue = 0.
    calls = 0
    wall_start, cpu_start = time.perf_counter(), time.process_time()
    with lib.session(model) as stream:
        for start, end in chunks(len(pcm), method):
            before = time.perf_counter()
            count = lib.feed(stream, pcm[start:end])
            ms = (time.perf_counter()-before)*1000
            calls += 1
            queue = max(queue, end/16) + ms
            if count > len(ready):
                busy.append(ms)
            ready.extend(max(0, queue-(i+1)*10) for i in range(len(ready), count))
        before = time.perf_counter()
        count = lib.finish(stream)
        queue += (time.perf_counter()-before)*1000
        ready.extend(max(0, queue-(i+1)*10) for i in range(len(ready), count))
        wall, cpu = time.perf_counter()-wall_start, time.process_time()-cpu_start
        turns = lib.intervals(stream)
        flags = lib.intervals(stream, lower_by=.20)
        posterior = lib.posterior(stream)
    if abs(count*10-len(pcm)/16) > 100 or len(busy) < 2:
        raise ValueError("Unsupported stream cadence")
    costs = Counter(elapsed=wall, cpu=cpu, seconds=len(pcm)/16000, calls=calls)
    return turns, flags, posterior, costs, busy[1:], ready


def trial(lib, root):
    import numpy as np
    totals, bursts, queued = defaultdict(Counter), defaultdict(list), defaultdict(list)
    maximum = defaultdict(float)
    differences = Counter()
    with lib.model(model_path(root, True), chunk_frames=100) as model:
        for i, (pcm, truth) in enumerate(clips(root, True, shard=4)):
            results = {}
            for method in METHODS[i:]+METHODS[:i]:
                results[method] = measure(lib, model, pcm, method)
            expected, flags, scores = results["packet80"][:3]
            for name, (turns, loose, p, timing, costs, ready) in results.items():
                if p.shape != scores.shape:
                    raise ValueError("Mismatched native frame count")
                errors = np.abs(p-scores)
                maximum[name] = max(maximum[name], float(errors.max()))
                differences[name] += int(turns != expected or loose != flags)
                timing.update(drift=float(errors.sum()), values=p.size)
                totals[name].update(timing)
                totals[name].update(score(truth, turns))
                bursts[name].extend(costs)
                queued[name].extend(ready)
    for name, result in totals.items():
        report("packets_"+name, dict(**summary(result), compared=result["values"], calls=result["calls"],
                                     max_abs=maximum[name], mean_abs=result["drift"]/result["values"],
                                     different_timelines=differences[name],
                                     cpu_seconds_per_second=result["cpu"]/result["seconds"],
                                     repeated_p95_ms=float(np.quantile(bursts[name], .95)),
                                     serial_p95_ms=float(np.quantile(queued[name], .95))))


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--allow-download", action="store_true", required=True)
    p.add_argument("--library", type=Path, required=True)
    args = p.parse_args()
    print("AMI SDM, AMI Consortium, University of Edinburgh, CC BY 4.0.")
    print("Validation shard 1. First three sessions, 60–240 s. All overlap, no collar.")
    print("100 center, one right, 264 cache. Fresh stream per recording and method.")
    print("Linux CPU, rotated method order. Compare every score and both segmentation thresholds.")
    with tempfile.TemporaryDirectory() as folder:
        trial(Library(args.library), Path(folder))


if __name__ == "__main__":
    main()
