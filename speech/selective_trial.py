"""Check risk of selective disagreement on actual app attribution functions and fresh recordings."""
from __future__ import annotations

import argparse
from collections import Counter, defaultdict
from itertools import islice
from pathlib import Path
import struct
from subprocess import run
import tempfile
import time

from .aac_profile_trial import prepare
from .aac_profiles import serialize
from .confidence_trial import REFERENCE
from .confidence_veto import review
from .core import Turn, spans
from .embeddings import encoder, fetch_encoder
from .entry_fixtures import BASE, PREVIOUS, SCHEDULE, mix, speech
from .fast_trial import summary
from .meetings import clips
from .mobile_stride import DIGEST, URL, processor
from .models import fetch
from .selective import confirm
from .slot_disagreement import mark
from .slot_trial import KEYS, fixtures, measure, register
from .smoke import report
from .window_trial import attempt, audit_claims

READERS = (481204796, "011cb76e296b2650bab3ea54044c57d10293dadb05e9e96605b37c88e4bc89bd")


def fresh(root, group):
    import numpy as np
    import pyarrow.parquet as pq
    if group in ("ami", "visitors"):
        yield from fixtures(root, group)
        return
    if group == "fresh_ami":
        for shard in (3, 4):
            rows = clips(root, True, count=5, shard=shard, start_s=60, end_s=240)
            yield from islice(rows, 3, 5)
        return
    path = fetch(root/"readers.parquet", f"{BASE}/clean/train.100/0001.parquet", *READERS, True)
    groups, sizes = defaultdict(list), Counter()
    for batch in pq.ParquetFile(path).iter_batches(batch_size=16, use_threads=False,
                                                columns=["speaker_id", "audio"]):
        for item in batch.to_pylist():
            person = item["speaker_id"]
            if person in PREVIOUS or sizes[person] >= 50*16000:
                continue
            pcm = speech(item["audio"]["bytes"])
            groups[person].append(pcm)
            sizes[person] += len(pcm)
        if sum(n >= 50*16000 for n in sizes.values()) >= 12:
            break
    people = [np.concatenate(rows) for person, rows in groups.items() if sizes[person] >= 50*16000][:12]
    if len(people) != 12:
        raise ValueError("Need twelve additional readers")
    for i in range(0, 12, 4):
        shift = 730*(i//4)
        samples = mix(people[i:i+4], 915+i)
        yield np.pad(samples, (16*shift, 0)), [(a+shift, b+shift, k) for a, b, k in SCHEDULE]


def grid(blocks, timelines, labels, jar):
    """The frozen Kotlin scorer receives no new overlap markers and never sees ground truth."""
    data = bytearray(struct.pack(">i", len(blocks)))
    for i, (block, rows) in enumerate(zip(blocks, timelines, strict=True)):
        ids = [(key, int(name[1:])) for (file, key), name in labels.items() if file == i]
        data.extend(struct.pack(">ii", len(block.samples), len(ids)))
        for key, value in ids:
            data.extend(struct.pack(">ii", key, value))
        data.extend(struct.pack(">i", len(rows)))
        for a, b, tags, masked in rows:
            kept = () if masked else tags
            data.extend(struct.pack(">iii", a, b, len(kept)))
            for label in kept:
                data.extend(struct.pack(">i", label))
    result = run(["java", "-jar", str(jar)], input=data, check=True, stdout=-1, timeout=90)
    return list(struct.iter_unpack(">iii", result.stdout))


def targets(blocks, truth):
    """A clean opportunity needs 160ms of the same sole reference on a 200ms grid."""
    for block in blocks:
        for i in range(len(block.samples)//3200):
            begin = block.start+200*i
            active, shared = Counter(), False
            for a, b, who in truth:
                n = min(b, begin+200)-max(a, begin)
                if n <= 0:
                    continue
                if len(who) == 1:
                    active[who[0]] += n
                else:
                    shared = True
            if shared:
                yield "overlap", None
            elif len(active) > 1:
                yield "change", None
            elif active and sum(active.values()) >= 160:
                yield "solo", next(iter(active))
            else:
                yield "partial", None


def compare(original, claims, reference, owners):
    values = Counter()
    for before, after, (category, actor) in zip(original, claims, reference, strict=True):
        if after[2] != before[2]:
            raise ValueError("An abstention introduced overlap")
        values[category] += 1
        for i, mode in enumerate(("direct", "guard")):
            tag = after[i]
            if tag < 0:
                continue
            if tag != before[i]:
                raise ValueError("An abstention introduced an identity")
            if category != "solo":
                values[mode+"_"+category] += 1
                continue
            owner = owners[f"S{tag}"]
            kind = "ambiguous" if owner is None else "correct" if owner == actor else "foreign"
            values[mode+"_"+kind] += 1
    return values


def session(blocks, reference, model, extractor, jar, times):
    truth = list(spans(Turn(a, b, tag) for a, b, tag in reference))
    raw = serialize(blocks, reference, model, extractor)
    registered = register(raw, blocks, truth, jar)
    labels, owners, _ = registered
    variants, costs = defaultdict(list), defaultdict(Counter)
    for i, (block, timeline) in enumerate(zip(blocks, raw[2], strict=True)):
        local = {k: v for (file, k), v in labels.items() if file == i}
        variants["baseline"].append(list(mark(timeline, [])))
        start, cpu = time.perf_counter(), time.process_time()
        masks, calls = review(model, block.samples, timeline) if local else ([], 0)
        variants["ten"].append(list(mark(timeline, masks)))
        elapsed, used = time.perf_counter()-start, time.process_time()-cpu
        start, cpu = time.perf_counter(), time.process_time()
        confirmed, extra = confirm(model, block.samples, timeline, local, masks)
        variants["selective"].append(list(mark(timeline, confirmed)))
        extra_wall, extra_cpu = time.perf_counter()-start, time.process_time()-cpu
        for kind, duration, process in (("ten", elapsed, used), ("selective", elapsed+extra_wall, used+extra_cpu)):
            times[kind].append(duration*1000)
            costs[kind].update(wall_s=duration, cpu_s=process, ten_calls=calls,
                               six_calls=extra if kind == "selective" else 0,
                               checked_files=int(calls > 0), masked_files=int(any(x[3] for x in variants[kind][-1])))
            audit_claims(costs[kind], block, variants[kind][-1], truth, local, owners)
    word_jar = jar.with_name("words.jar")
    original = grid(blocks, variants["baseline"], labels, word_jar)
    reference_grid = list(targets(blocks, truth))
    for kind, rows in variants.items():
        values = measure(blocks, reference, truth, rows, registered, costs[kind]["wall_s"])
        values.update(costs[kind])
        outcome = original if kind == "baseline" else grid(blocks, rows, labels, word_jar)
        yield kind, values, compare(original, outcome, reference_grid, owners)


def main():
    import numpy as np
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--allow-download", required=True, action="store_true")
    parser.add_argument("--group", choices=("ami", "visitors", "fresh_ami", "fresh_visitors"), required=True)
    parser.add_argument("--jar", type=Path, required=True)
    args = parser.parse_args()
    print("AMI Consortium and Panayotov et al., CC BY 4.0. No ASR or voice names.")
    print("AMI SDM test 2 at 240–420s and validation 0/1, rows 3 and 4 at 60–240s.")
    print("LibriSpeech validation-other and clean train.100 part 1, 12 readers each.")
    print("Ten-second review on >10s, then up to three contradiction-centered six-second views per file.")
    print("Uniform 200ms probe grid scored through Kotlin who() and guardedAttribution(). No word decoding.")
    with tempfile.TemporaryDirectory() as directory:
        root = Path(directory)
        path = attempt(lambda: fetch_encoder(root, "wespeaker", True))
        segment = attempt(lambda: fetch(root/"segments.onnx", URL, 5992913, DIGEST, True))
        engine, extractor = processor(segment, path, .10), encoder(path, threads=1)
        items = attempt(lambda: list(fresh(root, args.group)))
        for frames in (352, 704):
            totals, timings, grids = defaultdict(Counter), defaultdict(list), defaultdict(Counter)
            for i, (samples, truth) in enumerate(items):
                _, blocks, corr = prepare(root, f"{frames}-{i}", samples, frames)
                report(f"source_{i}_{frames}", dict(correlation=corr))
                reference = [(a+43, b+43, k) for a, b, k in truth]
                for method, values, grid_counts in session(blocks, reference, engine, extractor, args.jar, timings):
                    totals[method].update(values)
                    grids[method].update(grid_counts)
            prefix = f"{args.group}_{frames}"
            expected = REFERENCE.get((args.group, frames))
            for method, values in totals.items():
                if method == "baseline" and expected is not None and tuple(values[k] for k in KEYS) != expected:
                    raise ValueError("Frozen counts changed")
                report("review_"+prefix+"_"+method, summary(values))
                report("detail_"+prefix+"_"+method, dict(**values, cpu_rtf=values["cpu_s"]/values["seconds"],
                       p95_ms=float(np.quantile(timings[method], .95)) if timings[method] else None))
                report("grid_"+prefix+"_"+method, dict(grids[method]))


if __name__ == "__main__":
    main()
