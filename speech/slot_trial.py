"""Matched display and profile ablations on sealed Android-style public AAC files."""
from __future__ import annotations

import argparse
from collections import Counter, defaultdict
from pathlib import Path
from subprocess import run
from types import SimpleNamespace
import tempfile
import time

from .aac_profile_trial import prepare, recordings
from .aac_profiles import arrivals, attributions, serialize
from .core import UNKNOWN, Turn, spans
from .embeddings import encoder, fetch_encoder
from .entry_fixtures import PREVIOUS, SCHEDULE, mix, sources
from .fast_trial import score, summary
from .meetings import clips
from .mobile_stride import DIGEST, URL, processor
from .models import fetch
from .pulse import Segmenter
from .slot_disagreement import inspect, mark
from .smoke import report

BASELINE = {
    ("ami", 234): (15, 1, 65, 363440, 266442, 5756, 63800, 23169, 0, 0, 0, 0, 5, 2),
    ("ami", 352): (12, 0, 46, 363440, 244355, 10450, 63800, 38139, 0, 0, 0, 0, 4, 3),
    ("visitors", 234): (9, 0, 74, 293520, 170557, 19447, 6420, 2324, 4260, 3903, 27660, 8034, 2, 5),
    ("visitors", 352): (10, 0, 50, 293520, 213342, 25712, 6420, 2773, 4260, 2060, 27660, 6661, 3, 5),
}
KEYS = ("new", "duplicate", "eligible", "solo", "assigned", "wrong", "concurrent", "exposed",
        "brief_ms", "brief_foreign_ms", "entrant_ms", "entrant_foreign_ms", "ambiguous_new", "unseen")


class KeptIntervals:
    """Reuse the frozen serializer and index with a supplied, explicitly verified list of turns."""
    def __init__(self, blocks, retained):
        self.files = {id(block.samples): timeline for block, timeline in zip(blocks, retained, strict=True)}

    def process(self, pcm):
        # The frozen adapter floors seconds*16000. Use a quarter-sample offset
        # inside each originating sample cell to avoid a floating-point off-by-one.
        rows = [SimpleNamespace(start=(a+.25)/16000, end=(b+.25)/16000, speaker=key)
                for a, b, labels in self.files[id(pcm)] for key in labels]
        return SimpleNamespace(sort_by_start_time=lambda: rows)


def register(raw, blocks, truth, jar):
    payload, records, _, times = raw
    result = run(["java", "-jar", str(jar)], input=payload, stdout=-1, check=True, timeout=90)
    rows = [tuple(map(int, line.split())) for line in result.stdout.splitlines()]
    costs = list(times)
    labels, owners, first, values = arrivals(blocks, records, rows, truth, costs)
    values.update(seconds=blocks[-1].end/1000, elapsed=sum(costs)/1000, anchored=len(first))
    return labels, owners, values


def measure(blocks, reference, truth, marked, registration, extra_s):
    labels, owners, counts = registration
    result = counts.copy()
    tracks, single, overlap = [], [], []
    for i, (block, timeline) in enumerate(zip(blocks, marked, strict=True)):
        for a, b, keys, risk in timeline:
            left, right = block.start+a//16, block.start+b//16
            if left >= right:
                continue
            if len(keys) > 1:
                overlap.append((left, right))
            for key in keys:
                name = UNKNOWN if risk else labels.get((i, key), UNKNOWN)
                tracks.append((left, right, name))
                if len(keys) == 1:
                    single.append((left, right, name))
            if risk:
                result["masked_ms"] += right-left
    for a, b, actors in truth:
        if "D" in actors and len(actors) > 1:
            result["concurrent_entrant_ms"] += b-a
            result["concurrent_exposed_ms"] += sum(max(0, min(b, y)-max(a, x))
                                                   for x, y, k in single if k != UNKNOWN)
    result.update(score(reference, tracks, overlap))
    result.update(attributions(truth, single, owners))
    result.update(elapsed=extra_s, mask_s=extra_s)
    return result


def trial(blocks, reference, diar, net, extractor, jar):
    truth = list(spans(Turn(a, b, tag) for a, b, tag in reference))
    raw = serialize(blocks, reference, diar, extractor)
    original = register(raw, blocks, truth, jar)
    timeline = raw[2]
    baseline = [list(mark(rows, [])) for rows in timeline]
    yield "baseline", measure(blocks, reference, truth, baseline, original, 0.)
    start = time.perf_counter()
    audited = [list(mark(rows, inspect(net, block.samples, rows)))
               for block, rows in zip(blocks, timeline, strict=True)]
    cost = time.perf_counter()-start
    yield "display", measure(blocks, reference, truth, audited, original, cost)
    retained = [[(a, b, keys) for a, b, keys, risk in rows if not risk] for rows in audited]
    revised = serialize(blocks, reference, KeptIntervals(blocks, retained), extractor)
    if retained != revised[2]:
        raise ValueError("Unexpected interval rejoin during projection")
    # Charge the original diarization cost once and the recomputed retained embeddings.
    revised[3][:] = raw[3]
    replacement = register(revised, blocks, truth, jar)
    yield "profile", measure(blocks, reference, truth, audited, replacement, cost)


def fixtures(root, group):
    if group in {"ami", "visitors"}:
        yield from recordings(root, group)
    elif group == "held_ami":
        yield from clips(root, True, shard=1, start_s=420, end_s=600)
    else:
        readers = sources(root, "clean", set(PREVIOUS), count=12)
        for i in range(0, len(readers), 4):
            yield mix(readers[i:i+4], 509+i), list(SCHEDULE)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--allow-download", action="store_true", required=True)
    p.add_argument("--jar", type=Path, required=True)
    p.add_argument("--group", choices=("ami", "visitors", "held_ami", "held_visitors"), required=True)
    args = p.parse_args()
    print("AMI SDM and LibriSpeech validation, CC BY 4.0. Public acoustic hypothesis check only.")
    print("AMI test shard 2 240–420s, held test shard 1 420–600s. LibriSpeech other and clean.")
    print("Baseline matches 50752981770. 10ms nearest centers, .65 local solo and 2:1 dominant slot.")
    print("Veto needs >=160ms conflicting positions with no opposing view. The display rule only removes IDs.")
    print("Display withholds the ID. Profile also excludes suspect voice evidence before indexing.")
    with tempfile.TemporaryDirectory() as directory:
        root = Path(directory)
        path = fetch_encoder(root, "wespeaker", True)
        segment = fetch(root/"segments.onnx", URL, 5992913, DIGEST, True)
        engine = processor(segment, path, .10)
        net, extractor = Segmenter(segment, threads=1), encoder(path, threads=1)
        totals = defaultdict(Counter)
        for i, (pcm, truth) in enumerate(fixtures(root, args.group)):
            for frames in (234, 352):
                _, aac, corr = prepare(root, f"{frames}-{i}", pcm, frames)
                report(f"source_{i}_{frames}", dict(correlation=corr))
                reference = [(a+43, b+43, k) for a, b, k in truth]
                for method, values in trial(aac, reference, engine, net, extractor, args.jar):
                    totals[frames, method].update(values)
        for (frames, method), values in totals.items():
            if method == "baseline" and (args.group, frames) in BASELINE:
                if BASELINE[args.group, frames] != tuple(values[k] for k in KEYS):
                    raise ValueError("Frozen app counts changed")
            prefix = f"{args.group}_{frames}_{method}"
            report("slot_"+prefix, summary(values))
            report("detail_"+prefix, dict(values))


if __name__ == "__main__":
    main()
