"""Compare bounded speaker memory to the official FASTDIAR streaming pipeline."""
from __future__ import annotations

import argparse
from collections import Counter, defaultdict
from pathlib import Path
import tempfile
import time

from .adapter import windows
from .fast_bank import BoundedDiarizer, FrameBank, turns
from .fast_trial import model, score, streaming, summary
from .reader_manifest import FILES
from .reader_fourth import FILES as FOURTH
from .readers import render, sources
from .smoke import report


def compare(official, bounded, readers, path, batch):
    import numpy as np
    totals = defaultdict(Counter)
    for i in range(0, len(readers), 4):
        for stress in (False, True):
            reference, _ = render(path, readers[i:i+4], stress)
            pcm = np.concatenate([x for _, x in windows(path)])
            start = time.perf_counter()
            base, details = streaming(official, pcm)
            base_cost = time.perf_counter()-start
            start = time.perf_counter()
            bounded.reset()
            emitted = []
            for k in range(0, len(pcm), 5120):
                emitted.extend(bounded.push(pcm[k:k+5120]))
            emitted.extend(bounded.finish())
            trial = turns(emitted)
            trial_cost = time.perf_counter()-start
            assert len(emitted) == details["frame_count"]
            assert all(index == n for n, (index, _) in enumerate(emitted))
            # Independently replay the exact upstream causal observations.
            replay = FrameBank()
            labels = [row for x, v in zip(official.online.embeddings, official.online.vad_labels)
                      if (row := replay.push(x, v)) is not None]
            labels.extend(replay.finish())
            assert labels == emitted, "Streaming features or VAD diverged from upstream"
            case = f"{batch}_{i//4}_{'stress' if stress else 'clear'}"
            report(case+"_vectors", dict(official_bytes=details["retained_vector_bytes"],
                                         bounded_peak_bytes=bounded.peak, frames=len(labels)))
            for name, hypothesis, cost in (("official", base, base_cost), ("bounded", trial, trial_cost)):
                counts = score(reference, hypothesis)
                counts.update(elapsed=cost, seconds=len(pcm)/16000)
                report(case+"_"+name, summary(counts))
                totals[name].update(counts)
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
    print("FASTDIAR small v0.1.0, Microsoft. Shared causal encoder, VAD and 320 ms cadence.")
    print("LibriSpeech test-clean, Panayotov et al., CC BY 4.0. Controlled mixtures.")
    print("Vector bytes only, excludes Python storage, model weights and runtime allocations.")
    with tempfile.TemporaryDirectory() as folder, torch.inference_mode():
        root = Path(folder)
        net = model(root, args.allow_download)
        official = StreamingDiarizer(net, shift_sec=.32)
        bounded = BoundedDiarizer(net)
        for batch, files in (("initial", FILES), ("additional", FOURTH)):
            compare(official, bounded, sources(root, files), root/"stream.wav", batch)


if __name__ == "__main__":
    main()
