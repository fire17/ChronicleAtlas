"""Matched anonymous-index replay using identical eligibility and sample budgets."""
from __future__ import annotations

import argparse
from collections import Counter, defaultdict
from pathlib import Path
import struct
import tempfile
import time
import zlib

from .aac_profile_trial import prepare
from .aac_profiles import Support, serialize
from .coactivity_trial import GRID
from .confidence_trial import ObservedVectors
from .core import Turn, spans
from .embeddings import encoder, fetch_encoder
from .fast_trial import summary
from .interior import METHODS, purity, selected
from .mobile_stride import DIGEST, URL, processor
from .models import fetch
from .selective_trial import compare, fresh, grid, targets
from .slot_disagreement import mark
from .slot_trial import measure, register
from .smoke import report
from .window_trial import attempt


def encode(extractor, samples):
    start = time.perf_counter()
    stream = extractor.create_stream()
    stream.accept_waveform(sample_rate=16000, waveform=samples)
    stream.input_finished()
    if not extractor.is_ready(stream):
        raise ValueError("Cannot encode selected region")
    result = extractor.compute(stream)
    return result, time.perf_counter()-start


def replace(method, blocks, raw, cache, truth, extractor):
    import numpy as np
    data = bytearray(struct.pack(">ii", METHODS.index(method), len(blocks)))
    records = []
    counters = Counter()
    for file, (block, rows) in enumerate(zip(blocks, raw[2], strict=True)):
        data.extend(struct.pack(">i", len(block.samples)))
        data.extend(block.samples.astype(">f4").tobytes())
        data.extend(struct.pack(">i", len(rows)))
        for a, b, tags in rows:
            data.extend(struct.pack(">iii", a, b, len(tags)))
            for key in tags:
                data.extend(struct.pack(">i", key))
        count = 0
        for original in raw[1]:
            if original.file != file:
                continue
            count += 1
            key = original.key
            regions = [(a, b) for a, b, labels in rows if labels == (key,)]
            if original.source != selected(regions, "leading"):
                raise ValueError("Original selection mismatch")
            chosen = selected(regions, method)
            samples = np.concatenate([block.samples[a:b] for a, b in chosen])
            if len(samples) != sum(b-a for a, b in original.source):
                raise ValueError("Selected duration changed")
            counters.update(groups=1, changed=int(chosen != original.source),
                            over_budget=int(sum(b-a for a, b in regions) > 128000),
                            joins=len(chosen)-1)
            counters.update(purity(chosen, block.start, truth))
            crc = zlib.crc32(samples.astype(">f4").tobytes())
            if (file, key, chosen) not in cache:
                cache[file, key, chosen] = encode(extractor, samples)
            vector, elapsed = cache[file, key, chosen]
            records.append(Support(file, key, chosen, elapsed))
            data.extend(struct.pack(">ii", key, len(chosen)))
            for a, b in chosen:
                data.extend(struct.pack(">ii", a, b))
            data.extend(struct.pack(">I", crc))
            vector = np.asarray(vector, dtype=">f4")
            if vector.shape != (256,) or not np.isfinite(vector).all():
                raise ValueError("Unexpected speaker vector")
            data.extend(vector.tobytes())
        data.extend(struct.pack(">i", count))
    return (data, records, raw[2], raw[3]), counters


def trial(blocks, reference, engine, extractor, jar):
    truth = list(spans(Turn(a, b, name) for a, b, name in reference))
    capture = ObservedVectors(extractor)
    raw = serialize(blocks, reference, engine, capture)
    prior = register(raw, blocks, truth, jar)
    expected = list(targets(blocks, truth))
    original = [list(mark(rows, [])) for rows in raw[2]]
    cached = {(row.file, row.key, row.source): (vector, row.elapsed)
              for row, vector in zip(raw[1], capture.vectors, strict=True)}
    grid_path = jar.with_name("words.jar")
    control = grid(blocks, original, prior[0], grid_path)
    control_keys = ("new", "duplicate", "eligible", "ambiguous_new", "unseen")
    for method in METHODS:
        inputs, counters = replace(method, blocks, raw, cached, truth, extractor)
        state = register(inputs, blocks, truth, jar.with_name("interior.jar"))
        scores = measure(blocks, reference, truth, original, state, 0.)
        labels, owners, counts = state
        if method == "leading":
            if state[:2] != prior[:2] or any(counts[key] != prior[2][key] for key in control_keys):
                raise ValueError("Index replay mismatch")
            candidate = control
        else:
            candidate = grid(blocks, original, labels, grid_path)
        probes = compare(candidate, candidate, expected, owners)
        for (base, step, actor) in zip(control, candidate, expected, strict=True):
            if base[2] != step[2]:
                raise ValueError("Enrollment changed activity")
            if actor[0] != "solo":
                continue
            def result(tag, source):
                if tag < 0:
                    return "unknown"
                owner = source[f"S{tag}"]
                return "ambiguous" if owner is None else "correct" if owner == actor[1] else "foreign"
            before, after = result(base[1], prior[1]), result(step[1], owners)
            if before != after:
                probes[before+"_to_"+after] += 1
        yield method, scores, counters, probes


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--allow-download", required=True, action="store_true")
    parser.add_argument("--group", choices=("ami", "visitors", "fresh_ami", "fresh_visitors"), required=True)
    parser.add_argument("--jar", type=Path, required=True)
    args = parser.parse_args()
    print("Trial 57 matched AMI SDM and LibriSpeech inputs, CC BY 4.0. No new holdout.")
    print("Exactly the same selected sample count per eligible slot. New waveform can change gate decisions.")
    print("Leading, center of the final partial crop, and furthest from interval edges.")
    print("Unchanged reference onset, transcript windows and activity. Uniform 200ms attribution probes only.")
    with tempfile.TemporaryDirectory() as directory:
        root = Path(directory)
        path = attempt(lambda: fetch_encoder(root, "wespeaker", True))
        segment = attempt(lambda: fetch(root/"segments.onnx", URL, 5992913, DIGEST, True))
        engine, extractor = processor(segment, path, .10), encoder(path, threads=1)
        items = attempt(lambda: list(fresh(root, args.group)))
        for frames in (352, 704):
            scores, purity_stats, grids = defaultdict(Counter), defaultdict(Counter), defaultdict(Counter)
            for i, (samples, truth) in enumerate(items):
                _, blocks, corr = prepare(root, f"{frames}-{i}", samples, frames)
                report(f"source_{i}_{frames}", dict(correlation=corr))
                reference = [(a+43, b+43, k) for a, b, k in truth]
                for method, result, evidence, probes in trial(blocks, reference, engine, extractor, args.jar):
                    scores[method].update(result)
                    purity_stats[method].update(evidence)
                    grids[method].update(probes)
            for method, values in scores.items():
                prefix = f"{args.group}_{frames}_{method}"
                report("review_"+prefix, summary(values))
                report("detail_"+prefix, dict(values))
                report("purity_"+prefix, dict(purity_stats[method]))
                report("grid_"+prefix, dict(grids[method]))
                if method == "leading":
                    keys = ("solo", "guard_correct", "guard_foreign", "guard_ambiguous", "overlap", "guard_overlap")
                    if tuple(grids[method][k] for k in keys) != GRID[args.group, frames]:
                        raise ValueError("Original Kotlin attribution counts changed")


if __name__ == "__main__":
    main()
