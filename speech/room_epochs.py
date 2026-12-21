"""Bounded native epochs over consecutive Android-sized AAC files. Research only."""
from __future__ import annotations

import argparse
from collections import Counter, defaultdict
from pathlib import Path
import tempfile
import time

from .app_trial import (add, detail, identify, measurements, overlay, primary_activity,
                        recordings, review)
from .embeddings import encoder, fetch_encoder
from .mobile_live_bench import rollovers
from .mobile_stride import DIGEST, URL, processor
from .models import fetch
from .nemotron import model_path
from .smoke import report
from .stream_abi import Library

CAP = 95 * 16000
# Onset pad 229 ms, merge gap 296 ms, minimum duration 511 ms, offset pad 79 ms.
# Keep a conservative 1120 ms of produced scores beyond the requested cut.
GUARD = 1120 * 16


def groups(lengths, *, breaks=()):
    """Group file indices. The caller supplies starts after known wall or media gaps."""
    begin = samples = 0
    for i, n in enumerate(lengths):
        if not 0 < n <= CAP:
            raise ValueError("Invalid review input length")
        if samples and (i in breaks or samples+n > CAP):
            yield range(begin, i)
            begin, samples = i, 0
        samples += n
    if samples:
        yield range(begin, len(lengths))


def cut(turns, begin, end, limit):
    """Drop short events at epoch scope, then preserve their partial file edges."""
    result = []
    for a, b, slot in turns:
        x, y = a*16, min(limit, b*16)
        left, right = max(begin, x), min(end, y)
        if y-x >= 511*16 and left < right:
            result.append((left-begin, right-begin, slot))
    return sorted(result)


def continuous(lib, model, signals):
    """Return sealed intervals, input lag pairs and largest pending file count."""
    import numpy as np
    bounds = [0]
    for signal in signals:
        bounds.append(bounds[-1]+len(signal))
    if not 0 < bounds[-1] <= CAP:
        raise ValueError("Native stream would exceed its bounded lifetime")
    results = []
    lag = []
    waiting = 0
    with lib.session(model) as stream:
        def timeline():
            return lib.intervals(stream), lib.intervals(stream, lower_by=.20)

        def slice_at(i, turns):
            return tuple(cut(rows, bounds[i], bounds[i+1], bounds[-1]) for rows in turns)

        for i, signal in enumerate(signals):
            pcm = np.clip(signal, -1., 1.)
            for k in range(0, len(pcm), 16000):
                packet = pcm[k:k+16000]
                emitted = lib.feed(stream, packet)*160  # 10 ms scores
                seen = bounds[i]+k+len(packet)
                while len(results) < i and emitted-GUARD >= bounds[len(results)+1]:
                    j = len(results)
                    results.append(slice_at(j, timeline()))
                    lag.append((seen-bounds[j+1], bounds[i+1]-bounds[j+1]))
            if i+1 < len(signals):
                waiting = max(waiting, i+1-len(results))
                if waiting > 1:
                    raise ValueError("More than one prior file pending at the next boundary")
        if abs(lib.finish(stream)*160-bounds[-1]) > 1600:
            raise ValueError("Mismatched epoch length")
        final = timeline()
        for j in range(len(signals)):
            stable = slice_at(j, final)
            if j < len(results):
                if results[j] != stable:
                    raise ValueError("Previously sealed intervals changed during finalization")
            else:
                results.append(stable)
                wait = bounds[-1]-bounds[j+1]
                lag.append((wait, wait))
    return results, lag, waiting


def compare(truth, blocks, baseline, extractor, lib, model, *, breaks=()):
    import numpy as np
    tracks, profiles = defaultdict(lambda: defaultdict(list)), defaultdict(list)
    all_lags = defaultdict(list)
    shared = Counter()
    elapsed = Counter()
    epochs = list(groups([len(s) for _, s in blocks], breaks=breaks))
    for epoch in epochs:
        signals = [blocks[i][1] for i in epoch]
        before = time.perf_counter()
        analyses, lag, waiting = continuous(lib, model, signals)
        shared["continuous"] += time.perf_counter()-before
        all_lags["pending_files"].append(waiting)
        all_lags["epoch_samples"].append(sum(map(len, signals)))
        all_lags["packet_samples"].extend(a for a, _ in lag)
        all_lags["file_samples"].extend(b for _, b in lag)
        pinned = {}
        pooled, slices, start = [], [], 0
        for index, check in zip(epoch, analyses, strict=True):
            offset, signal = blocks[index]
            if len(signal) >= 3200 and max(abs(signal.min()), abs(signal.max())) > .001:
                before = time.perf_counter()
                initial = primary_activity(baseline, signal)
                shared["baseline"] += time.perf_counter()-before
                before = time.perf_counter()
                isolated = overlay(initial, *review(lib, model, signal))
                shared["independent"] += time.perf_counter()-before
                before = time.perf_counter()
                linked = overlay(initial, *check)
                shared["continuous"] += time.perf_counter()-before
                for name, spans in (("app_review", isolated), ("continuous_we", linked),
                                    ("pinned_slot", linked)):
                    before = time.perf_counter()
                    ids = identify(extractor, profiles[name], spans, signal,
                                   bound=pinned if name == "pinned_slot" else None)
                    if name == "pinned_slot":
                        pinned = ids
                    add(tracks[name], spans, ids, offset)
                    elapsed[name] += time.perf_counter()-before
                before = time.perf_counter()
                pooled.extend((a+start, b+start, labels, risk) for a, b, labels, risk in linked)
                slices.append((offset, linked))
                elapsed["backlog"] += time.perf_counter()-before
            start += len(signal)
        # Diagnostic upper context for already-sealed files. This policy waits
        # for the end of each entire bounded epoch before reporting identities.
        before = time.perf_counter()
        ids = identify(extractor, profiles["backlog"], pooled, np.concatenate(signals))
        for offset, spans in slices:
            add(tracks["backlog"], spans, ids, offset)
        elapsed["backlog"] += time.perf_counter()-before
    seconds = sum(len(signal) for _, signal in blocks)/16000
    results = {}
    for name, out in tracks.items():
        phase = "independent" if name == "app_review" else "continuous"
        cost = elapsed[name]+shared["baseline"]+shared[phase]
        results[name] = measurements(truth, out, seconds, cost)
    return results, all_lags


def trial(root, lib):
    import numpy as np
    seg = fetch(root/"segments.onnx", URL, 5992913, DIGEST, True)
    speaker = fetch_encoder(root, "wespeaker", True)
    baseline = processor(seg, speaker, .10)
    extractor = encoder(speaker, threads=1)
    totals = defaultdict(Counter)
    timings = defaultdict(lambda: defaultdict(list))
    with lib.model(model_path(root, True), chunk_frames=100) as model:
        for number, audio, truth in recordings(root):
            for size in (704, 234, 352):
                blocks = rollovers(audio, size)
                results, lags = compare(truth, blocks, baseline, extractor, lib, model)
                for name, counts in results.items():
                    totals[size, name].update(counts)
                    report(f"recording_{number}_{size}_{name}", detail(counts))
                for metric, values in lags.items():
                    timings[size][metric].extend(values)
    for (size, name), counts in totals.items():
        report(f"epochs_{size}_{name}", detail(counts))
    for size, rows in timings.items():
        report(f"bounds_{size}", dict(
            epochs=len(rows["epoch_samples"]), files=len(rows["file_samples"]),
            max_epoch_ms=max(rows["epoch_samples"])/16,
            max_pending=max(rows["pending_files"]),
            p95_packet_ms=float(np.quantile(rows["packet_samples"], .95))/16,
            max_packet_ms=max(rows["packet_samples"])/16,
            max_file_ms=max(rows["file_samples"])/16,
            changed_after_sealing=0))


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--library", type=Path, required=True)
    p.add_argument("--allow-download", action="store_true", required=True)
    args = p.parse_args()
    print("AMI SDM, AMI Consortium, University of Edinburgh, CC BY 4.0.")
    print("Repeat audit of app_trial, 240–420 s, first three test shard 0 recordings.")
    print("Linux CPU. Shared components timed once. No decoding, service latency or battery claim.")
    print("Lag is additional media after a file ends, in 1 s packets or complete sealed files.")
    print("Pinned slots persist only within one epoch. Backlog waits for a whole epoch.")
    with tempfile.TemporaryDirectory() as directory:
        trial(Path(directory), Library(args.library))


if __name__ == "__main__":
    main()
