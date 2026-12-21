"""Can likely overlap suppress incorrect solo claims with a small loss in coverage?"""
from __future__ import annotations

import argparse
from collections import Counter, defaultdict
from pathlib import Path
import tempfile
import time

from .fast_trial import score, summary
from .meetings import clips, overlap_metrics, simultaneous
from .mobile_stride import URL, DIGEST
from .models import fetch
from .nemotron import model_path
from .pulse import Policy, Segmenter
from .pulse_bench import raw, score as overlap_score
from .smoke import report
from .stream_abi import Library


def union(*ranges):
    """Union in media milliseconds. Every moment counts at most once."""
    result = []
    for start, end in sorted(interval for group in ranges for interval in group):
        if end <= start or start < 0:
            raise ValueError("Invalid overlap interval")
        if result and result[-1][1] >= start:
            result[-1] = (result[-1][0], max(end, result[-1][1]))
        else:
            result.append((start, end))
    return result


def native(lib, model, pcm):
    before = time.perf_counter()
    with lib.session(model) as stream:
        for k in range(0, len(pcm), 1280):
            lib.feed(stream, pcm[k:k+1280])
        if abs(lib.finish(stream)*10-len(pcm)/16) > 100:
            raise ValueError("Unexpected native clock")
        primary = lib.intervals(stream)
        initial = time.perf_counter()-before
        relaxed = lib.intervals(stream, lower_by=.20)
        elapsed = time.perf_counter()-before
    return primary, relaxed, initial, elapsed


def trial(lib, model, net, root):
    totals, overlap = defaultdict(Counter), defaultdict(Counter)
    for i, (pcm, truth) in enumerate(clips(root, True, count=5)):
        primary, relaxed, initial, elapsed = native(lib, model, pcm)
        source = simultaneous(truth)
        start = time.perf_counter()
        local, _ = raw(net, Policy(2000, 2000), pcm)
        duration = time.perf_counter()-start
        for name, turns, mask, clock in (
                ("baseline", primary, [], initial), ("relaxed", relaxed, [], elapsed),
                ("relaxed_mask", primary, simultaneous(relaxed), elapsed),
                ("local_mask", primary, local, initial+duration)):
            result = score(truth, turns, mask)
            result.update(seconds=len(pcm)/16000, elapsed=clock)
            group = "initial" if i < 3 else "additional"
            totals[group, name].update(result)
            flags = union(simultaneous(turns), mask)
            overlap[group, name].update(overlap_score(source, flags))
            report(f"excerpt_{i+1}_{name}", summary(result))
    for (group, name), result in totals.items():
        stats = overlap_metrics(overlap[group, name])
        report(f"{group}_{name}", dict(**summary(result), **stats,
                                        solo_ms=result["solo"], concurrent_ms=result["concurrent"],
                                        wrong_ms=result["wrong"], exposed_ms=result["exposed"]))


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--allow-download", action="store_true", required=True)
    p.add_argument("--library", type=Path, required=True)
    args = p.parse_args()
    print("AMI SDM, AMI Consortium, University of Edinburgh, CC BY 4.0.")
    print("Test shard 0, 60–240 s. First three excerpts previously measured, two additional.")
    print("All overlap, no collar. Masks suppress solo claims only. DER stays fixed for masks.")
    print("Overlap F1 measures the union of actual predicted overlap and any mask.")
    with tempfile.TemporaryDirectory() as folder:
        root = Path(folder)
        lib = Library(args.library)
        path = fetch(root/"segments.onnx", URL, 5992913, DIGEST, args.allow_download)
        net = Segmenter(path, threads=1)
        with lib.model(model_path(root, True)) as model:
            trial(lib, model, net, root)


if __name__ == "__main__":
    main()
