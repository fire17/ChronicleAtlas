"""Stress speaker continuity across independent one-minute native inference epochs."""
from __future__ import annotations

import argparse
from collections import Counter, defaultdict
from pathlib import Path
import tempfile
import time

from .core import UNKNOWN
from .fast_trial import score, summary
from .handoff import Handoff, PREFIX
from .meetings import clips
from .metrics import diarization
from .nemotron import model_path
from .smoke import report
from .stream_abi import Library

EPOCH = 60_000


def returning(truth, hyp, duration_ms):
    """Score solo speakers previously heard but absent from the last 9 s at a boundary."""
    _, permutation = diarization(truth, hyp)
    extra = Counter()
    for k in range(EPOCH, duration_ms, EPOCH):
        end = min(duration_ms, k+EPOCH)
        past = {s for a, b, s in truth if a < k-PREFIX}
        recent = {s for a, b, s in truth if a < k and b > k-PREFIX}
        eligible = past - recent
        cuts = {t for a, b, _ in truth+hyp for t in (a, b) if k < t < end}
        points = sorted(cuts | {k, end})
        for start, stop in zip(points, points[1:]):
            current = {s for a, b, s in truth if a <= start < b}
            if len(current) != 1 or not current.issubset(eligible):
                continue
            extra["return_solo"] += stop-start
            observed = [s for a, b, s in hyp if a <= start < b]
            if len(observed) == 1 and observed[0] != UNKNOWN:
                extra["return_assigned"] += stop-start
                if permutation.get(observed[0]) in current:
                    extra["return_correct"] += stop-start
    return extra


def predict(lib, model, pcm, mode):
    import numpy as np
    link = Handoff(mode) if mode != "continuous" else None
    size = EPOCH*16 if link else len(pcm)
    turns = []
    retained = 0
    for start in range(0, len(pcm), size):
        chunk = pcm[start:start+size]
        prefix, labels = link.prefix() if link else (np.empty(0, dtype=np.float32), [])
        local = np.concatenate([prefix, chunk])
        lead = len(prefix)//16
        duration = len(chunk)//16
        with lib.session(model) as stream:
            for k in range(0, len(local), 16000):
                lib.feed(stream, local[k:k+16000])
            if abs(lib.finish(stream)*10-len(local)//16) > 100:
                raise ValueError("Invalid stream clock")
            original = lib.intervals(stream)
            if link:
                posterior = (lib.posterior(stream)[lead//10:(lead+duration)//10]
                             if mode == "exemplars" else None)
                tracks = [(a, b, int(s[1:])-1) for a, b, s in original]
                rows, mapping = link.assign(labels, tracks, lead, duration)
                link.remember(chunk, rows, mapping, posterior)
                retained = max(retained, link.retained_bytes)
            else:
                rows = [(a, min(b, duration), s) for a, b, s in original if a < duration]
        if any(a < 0 or b > duration or b <= a for a, b, _ in rows):
            raise ValueError("Out-of-bounds activity")
        turns.extend((a+start//16, b+start//16, s) for a, b, s in rows)
        # Never expose replay candidates as new turns or carry arbitrary previous waveform arrays.
        del local, prefix
        if link:
            del posterior
    extra = Counter()
    if link:
        extra.update(matches=link.matches, candidates=link.candidates, disputes=link.disputes)
    return turns, extra, retained


def diagnostics(c):
    return dict(**summary(c), matched=c["matches"], candidates=c["candidates"],
                disputes=c["disputes"], return_solo_ms=c["return_solo"],
                return_assigned_ms=c["return_assigned"], return_correct_ms=c["return_correct"])


def trial(lib, root):
    totals, peaks = defaultdict(Counter), Counter()
    modes = ["continuous", "tail", "exemplars"]
    with lib.model(model_path(root, True), chunk_frames=100) as model:
        for i, (pcm, truth) in enumerate(clips(root, True, shard=5)):
            for name in modes[i:]+modes[:i]:
                start = time.perf_counter()
                rows, counts, retained = predict(lib, model, pcm, name)
                counts.update(elapsed=time.perf_counter()-start, seconds=len(pcm)/16000)
                counts.update(score(truth, rows))
                counts.update(returning(truth, rows, len(pcm)//16))
                totals[name].update(counts)
                peaks[name] = max(peaks[name], retained)
                report(f"recording_{i+1}_{name}", diagnostics(counts))
    for name, total in totals.items():
        report("handoff_"+name, dict(**diagnostics(total), retained_audio_bytes=peaks[name]))


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--allow-download", action="store_true", required=True)
    p.add_argument("--library", type=Path, required=True)
    args = p.parse_args()
    print("AMI SDM, AMI Consortium, University of Edinburgh, CC BY 4.0.")
    print("Validation shard 2, first three sessions 60–240 s. Score one permutation per excerpt.")
    print("Linux CPU 100/1/264, fresh stream at each boundary. No prefix counts toward output time.")
    print("One 9 s prefix per boundary, in RAM only. Each recording starts with an empty bank.")
    with tempfile.TemporaryDirectory() as folder:
        trial(Library(args.library), Path(folder))


if __name__ == "__main__":
    main()
