"""Matched AMI SDM clips for local and native Nemotron speaker hypotheses."""
from __future__ import annotations

import argparse
from collections import Counter, defaultdict
from pathlib import Path
import tempfile
import time
import wave

from .consensus import reconcile
from .core import UNKNOWN
from .embeddings import fetch_encoder
from .fast_trial import score, summary
from .meetings import candidate, clips, overlap_metrics, simultaneous
from .mobile_live_bench import Encoder
from .mobile_stride import URL, DIGEST
from .models import fetch
from .nemotron import Nemotron
from .pulse import Segmenter
from .pulse_bench import score as overlap_score
from .smoke import report


def disagreement_mask(primary, second):
    """Mask an unsupported single-label claim. The original DER and mapping stay fixed."""
    mapping, timeline = reconcile(primary, second)
    mask = []
    for start, end, name in primary:
        if name == UNKNOWN:
            continue
        cursor = start
        for a, b, labels in timeline:
            if a >= end:
                break
            if b <= start or len(labels) != 1 or mapping.get(labels[0]) != name:
                continue
            if cursor < a:
                mask.append((cursor, a))
            cursor = min(b, end)
        if cursor < end:
            mask.append((cursor, end))
    return mask


def wav(path, pcm):
    import numpy as np
    with wave.open(str(path), "wb") as output:
        output.setparams((1, 2, 16000, 0, "NONE", "not compressed"))
        output.writeframes((np.clip(pcm, -1, 1)*32767).astype("<i2").tobytes())


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--allow-download", action="store_true", required=True)
    p.add_argument("--cli", type=Path, required=True)
    args = p.parse_args()
    print("AMI Meeting Corpus SDM, AMI Consortium, University of Edinburgh, CC BY 4.0.")
    print("Three 180 s excerpts, no collar or UEM filter. Overlap included. Shared annotation clock.")
    print("CPU. Native includes process and model start, local uses warm single-thread ONNX.")
    print("Masks affect solo claims only. DER, speaker mapping and overlap F1 use original predictions.")
    with tempfile.TemporaryDirectory() as folder:
        root = Path(folder)
        path = fetch(root/"segments.onnx", URL, 5992913, DIGEST, args.allow_download)
        net = Segmenter(path, threads=1)
        cam = Encoder(fetch_encoder(root, "campplus", True))
        native = Nemotron(args.cli, root, allow_download=args.allow_download)
        totals, overlaps = defaultdict(Counter), defaultdict(Counter)
        for i, (pcm, truth) in enumerate(clips(root, True)):
            source = simultaneous(truth)
            path = root/f"room-{i}.wav"
            wav(path, pcm)
            start = time.perf_counter()
            rows = {"local": candidate(net, cam, pcm, fast=True)}
            elapsed = {"local": time.perf_counter()-start}
            native_turns = {}
            for preset in ("v3-streaming", "v3-offline"):
                start = time.perf_counter()
                turns = native.predict(path, preset=preset, timeout=300)
                elapsed[preset] = time.perf_counter()-start
                native_turns[preset] = turns
                rows[preset] = [(t.start_ms, t.end_ms, f"S{t.track}") for t in turns]
                if not turns:
                    raise ValueError("Native diarizer returned no speech")
            path.unlink()
            for primary, predictions in rows.items():
                options = [None, "v3-offline"] if primary != "v3-offline" else [None]
                for check in options:
                    name = primary
                    runtime = elapsed[primary]
                    mask = []
                    if check:
                        name += "_checked"
                        before = time.perf_counter()
                        mask = disagreement_mask(predictions, native_turns[check])
                        runtime += elapsed[check] + (time.perf_counter()-before)
                    result = score(truth, predictions, mask)
                    result.update(seconds=len(pcm)/16000, elapsed=runtime)
                    totals[name].update(result)
                    overlaps[name].update(overlap_score(source, simultaneous(predictions)))
                    report(f"room_{i+1}_{name}", summary(result))
        for name, total in totals.items():
            report("overall_"+name, dict(**summary(total), **overlap_metrics(overlaps[name])))


if __name__ == "__main__":
    main()
