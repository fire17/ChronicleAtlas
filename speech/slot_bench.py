"""Compare native full clustering to single-pass local slots with bounded identity state."""
from __future__ import annotations

import argparse
from collections import Counter, defaultdict
import json
from pathlib import Path
import tempfile
import time

from .adapter import Worker, windows
from .fast_trial import native, score, summary
from .live_slots import LiveSlots
from .models import SEGMENT, EMBED, verified
from .pulse import Segmenter
from .reader_manifest import FILES
from .reader_extra import FILES as ADDITIONAL
from .readers import render, sources
from .smoke import report


def identify(net, worker, audio, options):
    engine = LiveSlots(net, worker, **options)
    turns = []
    for i in range(0, len(audio), engine.block):
        turns.extend(engine.push(audio[i:i+engine.block]))
    return turns, Counter(embedding_audio=engine.samples/16000, calls=engine.calls,
                          reuses=engine.reuses, blocks=engine.blocks)


def main():
    import numpy as np
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--allow-download", action="store_true", required=True)
    p.add_argument("--additional", action="store_true")
    args = p.parse_args()
    print("LibriSpeech test-clean, Panayotov et al., CC BY 4.0. Anonymous speaker intervals.")
    print("Full 24 s native vs direct short blocks with 2 s past context. No ASR.")
    with tempfile.TemporaryDirectory() as folder:
        root = Path(folder)
        readers = sources(root, files=ADDITIONAL if args.additional else FILES)
        path = root/"stream.wav"
        wespeaker = Worker(root, mode="diarization-only", allow_download=args.allow_download)
        camp = Worker(root, mode="diarization-only", speaker_model="campplus", allow_download=True)
        net = Segmenter(root/f"{SEGMENT}-model.onnx")
        app = Path(__file__).resolve().parents[1]/"android/app/src/main/assets/voicepack.json"
        files = {"segments.onnx": root/f"{SEGMENT}-model.onnx", "speaker.onnx": root/EMBED}
        if app.is_file():
            report("android_weight_match", {name: verified(files[name], size, sha)
                                             for name, size, sha, _ in json.loads(app.read_text())
                                             if name in files})
        methods = {"native": (wespeaker, None), "direct_we": (wespeaker, {}),
                   "direct_cam": (camp, {}), "calibrated": (camp, dict(calibrated=True)),
                   "longer": (camp, dict(calibrated=True, block_ms=4000)),
                   "continuity": (camp, dict(calibrated=True, carry=True))}
        totals = defaultdict(Counter)
        for i in range(0, len(readers), 4):
            for stress in (False, True):
                reference, _ = render(path, readers[i:i+4], stress)
                blocks = list(windows(path))
                pcm = np.concatenate([signal for _, signal in blocks])
                for name, (worker, options) in methods.items():
                    before = time.perf_counter()
                    if options is None:
                        turns, stats = native(worker, blocks), Counter()
                    else:
                        turns, stats = identify(net, worker, pcm, options)
                    stats.update(elapsed=time.perf_counter()-before, seconds=len(pcm)/16000)
                    stats.update(score(reference, turns))
                    totals[name].update(stats)
                    subset = "stress" if stress else "clear"
                    report(f"{name}_{i//4}_{subset}", summary(stats))
        for name, stats in totals.items():
            report(name + "_all", dict(**summary(stats), calls=stats["calls"], blocks=stats["blocks"],
                                      reuses=stats["reuses"],
                                      embedding_fraction=stats["embedding_audio"]/stats["seconds"]))


if __name__ == "__main__":
    main()
