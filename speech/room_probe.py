"""Hold the acoustic model fixed and diagnose room-specific anonymous linking failures."""
from __future__ import annotations

import argparse
from collections import Counter, defaultdict
from pathlib import Path
import tempfile
import time

from .core import Registry, UNKNOWN, cosine, unit
from .fast_trial import score, summary
from .embeddings import fetch_encoder
from .live_slots import LiveSlots
from .meetings import clips
from .mobile_live_bench import Encoder
from .mobile_stride import URL, DIGEST
from .models import fetch
from .pulse import Segmenter
from .reserve import Reserve
from .revisit import reconcile
from .smoke import report


class Collector:
    """Test harness only. Keep temporary local slots separate for a paired replay."""

    def assign(self, observations):
        self.latest = observations
        return {t: f"T{t}" for t in observations}


def capture(net, encoder, pcm):
    engine = LiveSlots(net, encoder)
    recorder = Collector()
    engine.registry = recorder
    blocks = []
    for start in range(0, len(pcm), engine.block):
        current = engine.push(pcm[start:start+engine.block])
        blocks.append((recorder.latest, current, engine.previous_evidence))
    return blocks


def replay(registry, blocks):
    outputs, previous = [], []
    counts = Counter()
    for observations, rows, evidence in blocks:
        labels = {f"T{t}": label for t, label in registry.assign(observations).items()}
        counts.update(observations=len(labels),
                      unresolved=sum(label == UNKNOWN for label in labels.values()))
        mapped = [(a, b, labels.get(name, UNKNOWN)) for a, b, name in evidence]
        outputs.extend(reconcile(previous, mapped, withhold_conflicts=True))
        previous = [(a, b, labels.get(tag, UNKNOWN)) for a, b, tag in rows]
    outputs.extend(previous)
    return outputs, counts


def distribution(blocks, truth):
    """Oracle labels for diagnostics only. Require a mostly pure in-block observation."""
    import numpy as np
    items = []
    for i, (obs, spans, _) in enumerate(blocks):
        for track, (x, _) in obs.items():
            support = Counter()
            duration = 0
            for a, b, label in spans:
                if label != f"T{track}":
                    continue
                duration += b-a
                for c, d, ref in truth:
                    if min(d, b) > max(a, c):
                        support[ref] += min(d, b)-max(a, c)
            if duration < 650 or not support:
                continue
            ref, best = support.most_common(1)[0]
            if best >= .85*duration and sum(support.values())-best < .10*duration:
                items.append((i, ref, unit(x)))
    scores = {True: [], False: []}
    for i, (block, tag, v) in enumerate(items):
        for prior, other, w in items[:i]:
            if block-prior >= 2:
                scores[tag == other].append(cosine(v, w))
    result = dict(total_clean=len(items))
    for same, values in scores.items():
        if values:
            name = "within" if same else "between"
            result[name+"_pairs"] = len(values)
            result[name+"_q10_q50_q90"] = [round(float(x), 3) for x in np.quantile(values, [.1,.5,.9])]
    return result


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--allow-download", action="store_true", required=True)
    args = p.parse_args()
    print("AMI Meeting Corpus SDM, AMI Consortium, University of Edinburgh, CC BY 4.0.")
    print("Same three 180 s excerpts used for diagnosis. Shared observations. No external enrollment.")
    with tempfile.TemporaryDirectory() as folder:
        root = Path(folder)
        path = fetch(root/"segments.onnx", URL, 5992913, DIGEST, args.allow_download)
        net = Segmenter(path, threads=1)
        cam = Encoder(fetch_encoder(root, "campplus", True))
        totals = defaultdict(Counter)
        for i, (pcm, truth) in enumerate(clips(root, True)):
            start = time.perf_counter()
            observed = capture(net, cam, pcm)
            elapsed = time.perf_counter()-start
            report(f"room_{i+1}_geometry", distribution(observed, truth))
            for name, registry in (("original", Registry()), ("reserve", Reserve()),
                                   ("narrow_margin", Registry(margin=.04)),
                                   ("more_novel", Registry(novel=.44))):
                before = time.perf_counter()
                turns, counter = replay(registry, observed)
                counter.update(seconds=len(pcm)/16000, elapsed=elapsed+time.perf_counter()-before,
                               recovered=getattr(registry, "recovered", 0))
                counter.update(score(truth, turns))
                totals[name].update(counter)
                report(f"room_{i+1}_{name}", dict(**summary(counter), observations=counter["observations"],
                                                 unresolved=counter["unresolved"],
                                                 recovered=counter["recovered"]))
        for name, totals_ in totals.items():
            report("overall_"+name, summary(totals_))


if __name__ == "__main__":
    main()
