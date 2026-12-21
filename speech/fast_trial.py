"""CPU comparison of FASTDIAR v0.1.0 and the local clustered speaker pipeline."""
from __future__ import annotations

import argparse
from collections import Counter, defaultdict
from pathlib import Path
import tempfile
import time

from .adapter import Worker, windows
from .core import Registry, UNKNOWN
from .metrics import diarization
from .models import SEGMENT, fetch
from .pulse import Segmenter, Policy
from .pulse_bench import raw
from .reader_fourth import FILES as FOURTH
from .reader_manifest import FILES
from .readers import render, sources
from .smoke import report

NAME = "fastdiar-small-90be5da5.pt"
URL = f"https://github.com/microsoft/fastdiar/releases/download/v0.1.0/{NAME}"
SHA256 = "90be5da5e86645c39eceaedfd9f05cc7d35734d9105691da3e69b3e4ec47fb2a"


def model(cache, allow_download=False):
    from fastdiar.encoder import load_streaming_model
    path = fetch(cache/NAME, URL, 10616074, SHA256, allow_download)
    # Upstream uses torch.load(..., weights_only=True) for a local checkpoint.
    return load_streaming_model(str(path), device="cpu")


def score(reference, predicted, mask=()):
    """Track DER separately from the risk of exposing a single-speaker claim."""
    errors, mapping = diarization(reference, predicted)
    counts = Counter(speech=errors["reference_ms"], missed=errors["missed_ms"],
                     confusion=errors["confusion_ms"], extra=errors["false_alarm_ms"],
                     expected=len({tag for _, _, tag in reference}),
                     profiles=len({tag for _, _, tag in predicted} - {UNKNOWN}))
    edges = {t for a, b, _ in reference+predicted for t in (a, b)}
    edges.update(t for a, b in mask for t in (a, b))
    points = sorted(edges)
    for start, end in zip(points, points[1:]):
        actual = {tag for a, b, tag in reference if a <= start < b}
        active = [tag for a, b, tag in predicted if a <= start < b]
        withheld = any(a <= start < b for a, b in mask)
        known = len(active) == 1 and active[0] != UNKNOWN and not withheld
        if len(actual) == 1:
            counts["solo"] += end-start
            if known:
                counts["assigned"] += end-start
                if mapping.get(active[0]) not in actual:
                    counts["wrong"] += end-start
        elif len(actual) > 1:
            counts["concurrent"] += end-start
            if known:
                counts["exposed"] += end-start
    return counts


def summary(c):
    return dict(der=(c["missed"]+c["confusion"]+c["extra"])/c["speech"],
                profiles=c["profiles"], expected=c["expected"], missed_ms=c["missed"],
                confusion_ms=c["confusion"], extra_ms=c["extra"],
                coverage=c["assigned"]/c["solo"] if c["solo"] else None,
                wrong_of_assigned=c["wrong"]/c["assigned"] if c["assigned"] else None,
                correct_of_solo=(c["assigned"]-c["wrong"])/c["solo"] if c["solo"] else None,
                overlap_exposed=c["exposed"]/c["concurrent"] if c["concurrent"] else None,
                rtf=c["elapsed"]/c["seconds"])


def native(worker, blocks):
    registry = Registry()
    intervals = []
    for offset, signal in blocks:
        _, turns = worker.block(signal, "example", offset, registry)
        intervals.extend((t["start_ms"], t["end_ms"], t["speaker"]) for t in turns)
    return intervals


def streaming(diarizer, pcm):
    import numpy as np
    lag = []
    seen = 0

    def report_frame(frame, label):
        lag.append(seen-round((frame+1)*1000*diarizer.frame_shift))

    diarizer.on_frame = report_frame
    diarizer.reset()
    turns = []
    for i in range(0, len(pcm), 5120):
        chunk = pcm[i:i+5120]
        seen = (i+len(chunk))//16
        turns.extend(diarizer.push(chunk))
    diarizer.on_frame = None
    turns.extend(diarizer.finish())
    stats = dict(frame_count=len(diarizer.online.embeddings),
                 retained_vector_bytes=diarizer.online.embeddings.nbytes,
                 frame_delay_median_ms=float(np.median(lag)) if lag else None,
                 frame_delay_p95_ms=float(np.quantile(lag, .95)) if lag else None)
    return [(round(a*1000), round(b*1000), f"S{tag}") for a, b, tag in turns], stats


def compare(worker, diarizer, net, path, readers, batch):
    import numpy as np
    totals = defaultdict(Counter)
    for i in range(0, len(readers), 4):
        for stress in (False, True):
            reference, _ = render(path, readers[i:i+4], stress)
            blocks = list(windows(path))
            pcm = np.concatenate([x for _, x in blocks])
            before = time.perf_counter()
            current = native(worker, blocks)
            primary_cost = time.perf_counter()-before
            before = time.perf_counter()
            fast, memory = streaming(diarizer, pcm)
            fast_cost = time.perf_counter()-before
            before = time.perf_counter()
            mask, _ = raw(net, Policy(2000, 2000), pcm)
            mask_cost = time.perf_counter()-before
            case = f"{batch}_{i//4}_{'stress' if stress else 'clear'}"
            report(case + "_frames", memory)
            for method, hyp, withheld, cost in (
                    ("native", current, (), primary_cost),
                    ("fast", fast, (), fast_cost),
                    ("fast_guard", fast, mask, fast_cost+mask_cost)):
                counts = score(reference, hyp, withheld)
                counts.update(elapsed=cost, seconds=len(pcm)/16000)
                report(case+"_"+method, summary(counts))
                totals[method].update(counts)
    for key, aggregate in totals.items():
        report(batch+"_all_"+key, summary(aggregate))


def main():
    import torch
    from fastdiar.diarizer import StreamingDiarizer
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--allow-download", action="store_true", required=True)
    args = p.parse_args()
    torch.set_num_threads(2)
    torch.set_num_interop_threads(1)
    print("FASTDIAR small v0.1.0, Microsoft. Official streaming defaults, 320 ms chunks.")
    print("LibriSpeech test-clean, Panayotov et al., CC BY 4.0. Simulated mixes, no ASR.")
    print("Overlap guard withholds a single-speaker claim. It does not add predicted speakers.")
    with tempfile.TemporaryDirectory() as folder, torch.inference_mode():
        root = Path(folder)
        worker = Worker(root, mode="diarization-only", allow_download=args.allow_download)
        diarizer = StreamingDiarizer(model(root, True), shift_sec=.32)
        net = Segmenter(root/f"{SEGMENT}-model.onnx")
        for batch, files in (("development", FILES), ("heldout", FOURTH)):
            compare(worker, diarizer, net, root/"mix.wav", sources(root, files), batch)


if __name__ == "__main__":
    main()
