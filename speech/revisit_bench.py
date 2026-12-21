"""Test whether the next decision resolves an earlier unknown without additional inference."""
from __future__ import annotations

import argparse
from collections import Counter, defaultdict
from pathlib import Path
import tempfile
import time

from .adapter import Worker, windows
from .core import UNKNOWN
from .fast_trial import score, summary
from .live_slots import LiveSlots
from .metrics import diarization
from .models import SEGMENT
from .pulse import Segmenter
from .reader_manifest import FILES
from .reader_extra import FILES as ADDITIONAL
from .readers import render, sources
from .revisit import reconcile
from .smoke import report


def changed(reference, original, reviewed):
    """Keep the original permutation when assessing newly assigned duration."""
    _, mapping = diarization(reference, original)
    edges = sorted({k for a, b, _ in reference+original+reviewed for k in (a, b)})
    result = Counter()
    for a, b in zip(edges, edges[1:]):
        early = [tag for s, e, tag in original if s <= a < e]
        late = [tag for s, e, tag in reviewed if s <= a < e]
        if early == late:
            continue
        truth = [tag for s, e, tag in reference if s <= a < e]
        if late == [UNKNOWN]:
            result["withheld_ms"] += b-a
        elif len(truth) != 1:
            result["added_non_solo_ms"] += b-a
        elif mapping.get(late[0]) == truth[0]:
            result["added_correct_ms"] += b-a
        else:
            result["added_wrong_ms"] += b-a
    return result


def compare(net, worker, readers, path, name):
    import numpy as np
    totals = defaultdict(Counter)
    for i in range(0, len(readers), 4):
        for stress in (False, True):
            reference, _ = render(path, readers[i:i+4], stress)
            pcm = np.concatenate([x for _, x in windows(path)])
            engine = LiveSlots(net, worker)
            results = defaultdict(list)
            previous = []
            times = Counter()
            for k in range(0, len(pcm), engine.block):
                start = time.perf_counter()
                current = engine.push(pcm[k:k+engine.block])
                times["primary"] += time.perf_counter()-start
                results["primary"].extend(current)
                for policy in ("fill", "review"):
                    start = time.perf_counter()
                    revised = reconcile(previous, engine.previous_evidence,
                                        withhold_conflicts=policy == "review")
                    times[policy] += time.perf_counter()-start
                    results[policy].extend(revised)
                previous = current
            for policy in ("fill", "review"):
                results[policy].extend(previous)
            for policy, hypothesis in results.items():
                c = score(reference, hypothesis)
                c.update(changed(reference, results["primary"], hypothesis))
                cost = times["primary"] + (times[policy] if policy != "primary" else 0.)
                c.update(seconds=len(pcm)/16000, elapsed=cost, calls=engine.calls)
                totals[policy].update(c)
    for policy, c in totals.items():
        report(f"{name}_{policy}", dict(**summary(c), calls=c["calls"],
                                        added_correct_ms=c["added_correct_ms"],
                                        added_wrong_ms=c["added_wrong_ms"],
                                        added_non_solo_ms=c["added_non_solo_ms"],
                                        withheld_ms=c["withheld_ms"]))


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--allow-download", action="store_true", required=True)
    args = p.parse_args()
    print("LibriSpeech test-clean, Panayotov et al., CC BY 4.0. Two second rolling evidence.")
    print("All policies reuse identical encoder outputs. One additional block to finalize.")
    with tempfile.TemporaryDirectory() as folder:
        root = Path(folder)
        worker = Worker(root, mode="diarization-only", speaker_model="campplus",
                        allow_download=args.allow_download)
        net = Segmenter(root/f"{SEGMENT}-model.onnx")
        for name, files in (("first", FILES), ("additional", ADDITIONAL)):
            compare(net, worker, sources(root, files), root/"example.wav", name)


if __name__ == "__main__":
    main()
