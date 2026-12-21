"""Phone-compatible overlap and word-level abstention after ordinary Kotlin attribution."""
from __future__ import annotations

import argparse
from collections import Counter, defaultdict
from pathlib import Path
import struct
from subprocess import run
import tempfile
import time

from .aac_profile_trial import prepare
from .aac_profiles import serialize
from .confidence_veto import WIDTH, review
from .core import Turn, spans
from .embeddings import encoder, fetch_encoder
from .mobile_stride import DIGEST, URL, processor
from .models import fetch
from .selective import confirm
from .selective_trial import compare, fresh, targets
from .slot_trial import register
from .smoke import report
from .window_trial import attempt

MODES = ("baseline", "ten", "selective", "one", "two", "majority", "joint")
GRID = {
    ("ami", 352): (1730, 1090, 37, 46, 371, 208),
    ("ami", 704): (1730, 1193, 32, 77, 372, 160),
    ("visitors", 352): (1407, 802, 47, 169, 42, 16),
    ("visitors", 704): (1419, 759, 20, 195, 42, 12),
    ("fresh_ami", 352): (2748, 1911, 42, 49, 197, 128),
    ("fresh_ami", 704): (2751, 2043, 9, 20, 196, 104),
    ("fresh_visitors", 352): (1406, 432, 33, 553, 43, 17),
    ("fresh_visitors", 704): (1412, 731, 53, 259, 44, 10),
}


def positions(size, multiple):
    if size <= WIDTH:
        return []
    distance = (size-WIDTH)//160
    steps = multiple*max(1, (distance+509)//510)
    return sorted({i*distance//steps*160 for i in range(steps+1)})


class Local:
    """Retain only local activity times from the first pass. Reuse those calls for every method."""
    def __init__(self, engine, samples):
        self.engine = engine
        self.samples = samples
        self.starts = iter(positions(len(samples), 1))
        self.active = {}

    def view(self, offset, pcm):
        import numpy as np
        if not np.array_equal(pcm, self.samples[offset:offset+WIDTH]):
            raise ValueError("Window offset mismatch")
        result = self.engine.process(pcm)
        turns = []
        for row in result.sort_by_start_time():
            start, end = max(0, int(row.start*16000)), min(WIDTH, int(row.end*16000))
            if start < end:
                turns.append((start, end, (row.speaker,)))
        self.active[offset] = turns
        return result

    def process(self, pcm):
        return self.view(next(self.starts), pcm)

    def complete(self):
        for offset in positions(len(self.samples), 2):
            if offset not in self.active:
                piece = self.samples[offset:offset+WIDTH].copy()
                try:
                    self.view(offset, piece)
                finally:
                    piece.fill(0.)


def add_spans(data, rows):
    data.extend(struct.pack(">i", len(rows)))
    for start, end, tags in rows:
        data.extend(struct.pack(">iii", start, end, len(tags)))
        for key in tags:
            data.extend(struct.pack(">i", key))


def observed(data, samples, rows, labels, model, counts, times):
    data.extend(struct.pack(">ii", len(samples), len(labels)))
    for key, name in labels.items():
        data.extend(struct.pack(">ii", key, int(name[1:])))
    add_spans(data, rows)
    local = Local(model, samples)
    checked = bool(labels) and len(samples) > WIDTH
    start, cpu = time.perf_counter(), time.process_time()
    ten, calls = review(local, samples, rows) if checked else ([], 0)
    elapsed, base_cpu = time.perf_counter()-start, time.process_time()-cpu
    if calls != len(local.active):
        raise ValueError("Unexpected sparse call count")
    start, cpu = time.perf_counter(), time.process_time()
    selected, extra = confirm(model, samples, rows, labels, ten)
    six_wall, six_cpu = time.perf_counter()-start, time.process_time()-cpu
    start, cpu = time.perf_counter(), time.process_time()
    if checked:
        local.complete()
    dense_wall, dense_cpu = time.perf_counter()-start, time.process_time()-cpu
    counts.update(files=1, checked=int(checked), sparse_calls=calls, six_calls=extra, dense_calls=len(local.active),
                  seconds=len(samples)/16000, ten_s=base_cpu, selective_s=base_cpu+six_cpu, dense_s=base_cpu+dense_cpu)
    times["ten"].append(elapsed*1000)
    times["selective"].append((elapsed+six_wall)*1000)
    times["dense"].append((elapsed+dense_wall)*1000)
    for intervals in (ten, selected):
        data.extend(struct.pack(">i", len(intervals)))
        for a, b in intervals:
            data.extend(struct.pack(">ii", a, b))
    data.extend(struct.pack(">i", len(local.active)))
    for start, turns in sorted(local.active.items()):
        data.extend(struct.pack(">i", start))
        add_spans(data, turns)


def trial(blocks, reference, model, extractor, jar, counts, timings):
    truth = list(spans(Turn(a, b, tag) for a, b, tag in reference))
    raw = serialize(blocks, reference, model, extractor)
    labels, owners, original = register(raw, blocks, truth, jar)
    counts["baseline_s"] += original["elapsed"]
    payload = bytearray(struct.pack(">i", len(blocks)))
    for i, (block, rows) in enumerate(zip(blocks, raw[2], strict=True)):
        local = {k: v for (file, k), v in labels.items() if file == i}
        observed(payload, block.samples, rows, local, model, counts, timings)
    result = run(["java", "-jar", str(jar.with_name("coactivity.jar"))], input=payload,
                 check=True, stdout=-1, timeout=90)
    predictions = defaultdict(list)
    offset = 0
    pattern = struct.Struct(">"+"i"*(2*len(MODES)+1))
    for block in blocks:
        counts["kotlin_ns"] += struct.unpack_from(">q", result.stdout, offset)[0]
        offset += 8
        for _ in range(len(block.samples)//3200):
            row = pattern.unpack_from(result.stdout, offset)
            offset += pattern.size
            for index, mode in enumerate(MODES):
                predictions[mode].append((row[index*2], row[index*2+1], row[-1]))
    if offset != len(result.stdout):
        raise ValueError("Unexpected runner output")
    expected = list(targets(blocks, truth))
    for name, claims in predictions.items():
        yield name, compare(predictions["baseline"], claims, expected, owners)


def main():
    import numpy as np
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--allow-download", required=True, action="store_true")
    parser.add_argument("--group", choices=("ami", "visitors", "fresh_ami", "fresh_visitors"), required=True)
    parser.add_argument("--jar", type=Path, required=True)
    args = parser.parse_args()
    print("Trial 57 AAC recordings and profiles. Public AMI SDM and LibriSpeech, CC BY 4.0.")
    print("No new data split. Ten-second views at 2.55s maximum spacing, files longer than ten seconds only.")
    print("Uniform 200ms probes through Kotlin who() and guardedAttribution(). No ASR or named speakers.")
    print("Decision-level abstentions require half-probe coverage and never add overlap or speaker IDs.")
    with tempfile.TemporaryDirectory() as directory:
        root = Path(directory)
        path = attempt(lambda: fetch_encoder(root, "wespeaker", True))
        segment = attempt(lambda: fetch(root/"segments.onnx", URL, 5992913, DIGEST, True))
        engine, extractor = processor(segment, path, .10), encoder(path, threads=1)
        items = attempt(lambda: list(fresh(root, args.group)))
        for frames in (352, 704):
            totals, counts, times = defaultdict(Counter), Counter(), defaultdict(list)
            for i, (samples, truth) in enumerate(items):
                _, blocks, corr = prepare(root, f"{frames}-{i}", samples, frames)
                report(f"source_{i}_{frames}", dict(correlation=corr))
                reference = [(a+43, b+43, k) for a, b, k in truth]
                for mode, values in trial(blocks, reference, engine, extractor, args.jar, counts, times):
                    totals[mode].update(values)
            prefix = f"{args.group}_{frames}"
            for mode, row in totals.items():
                report("probe_"+prefix+"_"+mode, dict(row))
                keys = ("solo", "guard_correct", "guard_foreign", "guard_ambiguous", "overlap", "guard_overlap")
                if mode == "baseline" and tuple(row[k] for k in keys) != GRID[args.group, frames]:
                    raise ValueError("Frozen Kotlin attribution counts changed")
            for mode in ("baseline", "ten", "selective", "dense"):
                counts[mode+"_rtf"] = counts[mode+"_s"]/counts["seconds"]
                if mode in times:
                    counts[mode+"_p95_ms"] = float(np.quantile(times[mode], .95))
            report("cpu_"+prefix, dict(counts))


if __name__ == "__main__":
    main()
