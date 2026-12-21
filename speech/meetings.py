"""Controlled real-room check on fixed excerpts from the public AMI SDM test split."""
from __future__ import annotations

import argparse
from collections import Counter, defaultdict
import io
from pathlib import Path
import tempfile
import time

from .core import Turn, UNKNOWN, spans
from .embeddings import encoder, fetch_encoder
from .fast_trial import score, summary
from .live_slots import LiveSlots
from .mobile_live_bench import Encoder
from .mobile_stride import URL, DIGEST, processor, recognize
from .models import fetch
from .pulse import Segmenter, Policy
from .pulse_bench import raw, score as overlap_score
from .revisit import reconcile
from .smoke import report

REVISION = "8cdaae2eaf968f3b000b6eb1204ab9b8db006ed0"
SOURCE = f"https://huggingface.co/datasets/diarizers-community/ami/resolve/{REVISION}/sdm"
PART = "test-00000-of-00003.parquet"
SHA256 = "36f277c695a47e4f28b8f73060df611d89fa32deb0a095aca79330eb5d58249c"
SHARDS = (
    (PART, 328468433, SHA256),
    ("test-00001-of-00003.parquet", 330816079,
     "dcc2f2ebc98e62ecd299c557cc754c222a799daee98e0a71466225da244ef56f"),
    ("test-00002-of-00003.parquet", 313385370,
     "871b177a5db00ab5df64149274c8f01832c9a26f944f65de446f7606501738a4"),
    ("validation-00000-of-00003.parquet", 384647871,
     "8bd964793301896acd08609f7ba194c6495f2e875284a7b4958409e989d7eb6e"),
    ("validation-00001-of-00003.parquet", 378664789,
     "70c8321356326dae6565cfa8ed0b83dcd9448f2770af55f00aaa146647e3bc05"),
    ("validation-00002-of-00003.parquet", 298753706,
     "f856a17799391045503038954b9770ae7d5677d62a3b68649ab4e467f4ffb2f3"),
)


def excerpt(contents, start_s, end_s):
    import av
    import numpy as np
    samples = []
    position = 0
    with av.open(io.BytesIO(contents)) as container:
        convert = av.AudioResampler(format="fltp", layout="mono", rate=16000)
        for frame in container.decode(audio=0):
            frame.pts = None
            for out in convert.resample(frame):
                data = out.to_ndarray().reshape(-1)
                a = max(0, start_s*16000-position)
                b = min(len(data), end_s*16000-position)
                if a < b:
                    samples.append(data[a:b].copy())
                position += len(data)
            if position >= end_s*16000:
                break
    if position < end_s*16000:
        raise ValueError("Short AMI excerpt")
    return np.concatenate(samples)


def clips(tmp, allow_download, count=3, start_s=60, end_s=240, *, shard=0):
    """One pinned shard. Never print or persist raw voice, text or speaker identifiers."""
    import pyarrow.parquet as pq
    part, size, digest = SHARDS[shard]
    path = fetch(tmp/part, f"{SOURCE}/{part}", size, digest, allow_download)
    reader = pq.ParquetFile(path)
    if reader.metadata.num_rows < count:
        raise ValueError("Insufficient AMI recordings")
    for i, batch in enumerate(reader.iter_batches(batch_size=1, use_threads=False)):
        if i >= count:
            break
        row = batch.to_pylist()[0]
        pcm = excerpt(row["audio"]["bytes"], start_s, end_s)
        truth = []
        mapping = {}
        for a, b, speaker in zip(row["timestamps_start"], row["timestamps_end"],
                                 row["speakers"], strict=True):
            left = round((max(a, start_s)-start_s)*1000)
            right = round((min(b, end_s)-start_s)*1000)
            if left < right:
                tag = mapping.setdefault(speaker, f"R{len(mapping)}")
                truth.append((left, right, tag))
        if not truth:
            raise ValueError("No matching AMI annotations in excerpt")
        del row
        yield pcm, truth


def simultaneous(rows):
    names = {}
    turns = []
    for i, (a, b, name) in enumerate(rows):
        key = ("unassigned", i) if name == UNKNOWN else name
        turns.append(Turn(a, b, names.setdefault(key, len(names))))
    output = []
    for a, b, labels in spans(turns):
        if len(labels) > 1:
            if output and output[-1][1] == a:
                output[-1] = (output[-1][0], b)
            else:
                output.append((a, b))
    return output


def candidate(net, worker, pcm, *, fast=False, calibrated=False, **options):
    live = LiveSlots(net, worker, block_ms=2000 if fast else 4000,
                     calibrated=calibrated, **options)
    previous, intervals = [], []
    for k in range(0, len(pcm), live.block):
        current = live.push(pcm[k:k+live.block])
        if fast:
            intervals.extend(reconcile(previous, live.previous_evidence, withhold_conflicts=True))
            previous = current
        else:
            intervals.extend(current)
    intervals.extend(previous)
    return intervals


def overlap_metrics(result):
    shared = result["shared_ms"]
    p = shared/result["detected_ms"] if result["detected_ms"] else 0.
    r = shared/result["reference_ms"] if result["reference_ms"] else 0.
    return dict(overlap_precision=p, overlap_recall=r,
                overlap_f1=2*p*r/(p+r) if p+r else 0.)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--allow-download", action="store_true", required=True)
    args = p.parse_args()
    print("AMI Meeting Corpus SDM, AMI Consortium, University of Edinburgh, CC BY 4.0.")
    print("First three rows of pinned test shard, seconds 60–240. No collar, overlap included.")
    print("Published annotations in excerpt. No UEM filter or full-benchmark claim.")
    print("One-thread Linux CPU. Loading, decoding, I/O and scoring excluded. No ASR.")
    with tempfile.TemporaryDirectory() as folder:
        root = Path(folder)
        path = fetch(root/"segments.onnx", URL, 5992913, DIGEST, args.allow_download)
        speaker = fetch_encoder(root, "wespeaker", True)
        native = processor(path, speaker, .10)
        primary = encoder(speaker, threads=1)
        net = Segmenter(path, threads=1)
        we = Encoder(speaker)
        cam = Encoder(fetch_encoder(root, "campplus", True))
        totals, overlaps = defaultdict(Counter), defaultdict(Counter)
        for i, (pcm, truth) in enumerate(clips(root, True)):
            source = simultaneous(truth)
            blocks = [(k//16, pcm[k:k+480000]) for k in range(0, len(pcm), 480000)]
            methods = {"native": lambda: recognize(native, primary, blocks),
                       "we4": lambda: candidate(net, we, pcm),
                       "cam4": lambda: candidate(net, cam, pcm, calibrated=True),
                       "review2": lambda: candidate(net, cam, pcm, fast=True)}
            for name, run_method in methods.items():
                start = time.perf_counter()
                hyp = run_method()
                elapsed = time.perf_counter()-start
                result = score(truth, hyp)
                result.update(seconds=len(pcm)/16000, elapsed=elapsed)
                totals[name].update(result)
                overlaps[name].update(overlap_score(source, simultaneous(hyp)))
                report(f"room_{i+1}_{name}", summary(result))
            start = time.perf_counter()
            detected, _ = raw(net, Policy(2000, 2000), pcm)
            totals["overlap_only"].update(elapsed=time.perf_counter()-start, seconds=len(pcm)/16000)
            overlaps["overlap_only"].update(overlap_score(source, detected))
        for name, counts in totals.items():
            result = summary(counts) if name != "overlap_only" else dict(rtf=counts["elapsed"]/counts["seconds"])
            report("meeting_all_"+name, dict(**result, **overlap_metrics(overlaps[name])))


if __name__ == "__main__":
    main()
