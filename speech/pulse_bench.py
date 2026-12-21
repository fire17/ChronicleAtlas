"""Timed study of early overlap evidence before any identity or transcription decision."""
from __future__ import annotations

import argparse
from collections import Counter
from pathlib import Path
import tempfile
import time

from .adapter import Worker
from .core import Turn, spans
from .models import SEGMENT
from .reader_extra import FILES as ADDITIONAL
from .readers import sources
from .short_bench import excerpt
from .smoke import report
from .pulse import Policy, Segmenter, Stream, activity


def scene(readers, quiet):
    import numpy as np
    rng = np.random.default_rng(735)
    blocks, events = [], []
    cursor = 0
    for i, person in enumerate(readers):
        other = readers[(i+1) % len(readers)]
        for duration in (0, 320, 650, 1100, 2000):
            target = excerpt(person[0][0], 4000).copy()
            if duration:
                sample = excerpt(other[1][0], duration)
                start = int(rng.integers(250*16, len(target)-len(sample)-250*16))
                if quiet:
                    sample = np.convolve(sample, np.ones(4)/4, mode="same")*.45
                target[start:start+len(sample)] += sample
                events.append(((cursor+start)//16, (cursor+start+len(sample))//16))
            if quiet:
                target += rng.normal(0, .0025, len(target))
            gap = np.zeros(16*int(rng.integers(200, 500)), dtype="float32")
            blocks.extend((target, gap))
            cursor += len(target) + len(gap)
    return np.concatenate(blocks), events


def controls(readers):
    import numpy as np
    rng = np.random.default_rng(731)
    clips = [person[2][0] for person in readers]
    clips.extend([np.zeros(4*16000, dtype="float32"),
                  rng.normal(0, .015, 4*16000).astype("float32"),
                  (.035*np.sin(np.arange(4*16000)*2*np.pi*440/16000)).astype("float32")])
    return np.concatenate(clips), []


def score(reference, predicted):
    # Both lists consist of disjoint, half-open intervals.
    counts = Counter(events=len(reference), hypotheses=len(predicted),
                     reference_ms=sum(b-a for a, b in reference),
                     detected_ms=sum(b-a for a, b in predicted))
    for a, b in reference:
        overlap = sum(max(0, min(b, d)-max(a, c)) for c, d in predicted)
        counts["shared_ms"] += overlap
        counts["recovered"] += int(overlap >= .5*(b-a))
    counts["false_events"] = sum(not any(min(b, d) > max(a, c) for a, b in reference)
                                 for c, d in predicted)
    return counts


def summary(c):
    p = c["shared_ms"]/c["detected_ms"] if c["detected_ms"] else 0.
    r = c["shared_ms"]/c["reference_ms"] if c["reference_ms"] else 0.
    return dict(events=c["events"], recovered=c["recovered"], false_events=c["false_events"],
                extra_ms=c["detected_ms"]-c["shared_ms"], precision=p, recall=r,
                f1=2*p*r/(p+r) if p+r else 0., rtf=c["elapsed"]/c["seconds"],
                analyzed_ratio=c["analyzed"]/16000/c["seconds"] if c["analyzed"] else None,
                blocks=c["blocks"], second_looks=c["second_looks"])


def native(worker, audio):
    turns = []
    size = 24*16000
    for start in range(0, len(audio), size):
        pcm = audio[start:start+size]
        if len(pcm) < 2560:
            continue
        for t in worker.diarizer.process(pcm).sort_by_start_time():
            a, b = max(0, round(t.start*1000)), min(len(pcm)//16, round(t.end*1000))
            if b > a:
                turns.append(Turn(start//16+a, start//16+b, t.speaker))
    # Strip IDs. Apply the same gap closure and minimum duration to both sources.
    scores = bytearray(len(audio)//160)
    for a, b, tracks in spans(turns):
        if len(tracks) > 1:
            for frame in range(a//10, min(b//10, len(scores))):
                scores[frame] = 1
    return activity(scores), Counter(blocks=(len(audio)+size-1)//size)


def raw(net, policy, audio):
    stream = Stream(net, policy)
    scores = []
    n = policy.block_ms*16
    for start in range(0, len(audio), n):
        scores.extend(stream.push(audio[start:start+n]))
    return activity(scores), Counter(blocks=stream.blocks, second_looks=stream.rechecks,
                                     analyzed=stream.samples_processed)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--allow-download", action="store_true", required=True)
    p.add_argument("--additional", action="store_true")
    args = p.parse_args()
    print("LibriSpeech test-clean, Panayotov et al., CC BY 4.0. Estimated source activity.")
    print("Direct model measures only overlap. Full diarizer also clusters speakers.")
    print("CPU inference timing excludes imports, loading, fixture creation and ASR.")
    with tempfile.TemporaryDirectory() as folder:
        root = Path(folder)
        readers = sources(root, ADDITIONAL) if args.additional else sources(root)
        print("Distinct readers", len(readers))
        worker = Worker(root, mode="diarization-only", allow_download=args.allow_download)
        net = Segmenter(root/f"{SEGMENT}-model.onnx")
        conditions = dict(clear=scene(readers, False), quiet=scene(readers, True),
                          control=controls(readers))
        policies = dict(full=None, direct10=Policy(10000), direct2=Policy(2000),
                        rolling2=Policy(2000, 2000), selective=Policy(2000, 4000, True))
        for name, policy in policies.items():
            totals = Counter()
            for kind, (audio, truth) in conditions.items():
                start = time.perf_counter()
                intervals, stats = raw(net, policy, audio) if policy else native(worker, audio)
                stats.update(elapsed=time.perf_counter()-start, seconds=len(audio)/16000)
                stats.update(score(truth, intervals))
                totals.update(stats)
                report(name+"_"+kind, summary(stats))
            report(name+"_all", summary(totals))


if __name__ == "__main__":
    main()
