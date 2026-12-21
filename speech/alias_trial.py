"""Measure review suggestions from longer observations after brief, interleaved registrations."""
from __future__ import annotations

import argparse
from collections import Counter, defaultdict
from itertools import combinations
from pathlib import Path
import tempfile
import time

from .alias_review import POLICIES, proposals, vote
from .anchor_robustness import reader_audio
from .anchor_waveform import encode, room_windows
from .anchor_windows import partition, timed
from .core import UNKNOWN, Turn, cosine, spans
from .embeddings import encoder, fetch_encoder
from .meetings import clips
from .mobile_stride import DIGEST, URL, assign
from .models import fetch
from .pulse import Segmenter
from .smoke import report


def register(engine, jar, prior, snippets):
    """The index has no access to scoring labels. Record all prior owners separately for scoring."""
    rows = prior+snippets
    vectors = encode(engine, jar, [pcm for _, pcm in rows])
    profiles, truth = [], []
    for i, ((actor, _), (sample, _)) in enumerate(zip(rows, vectors, strict=True)):
        if sample is None:
            continue
        if i < len(prior):
            profiles.append(sample)
            truth.append({actor})
            continue
        identity = assign(profiles, sample, set())
        if identity == UNKNOWN:
            continue
        if len(truth) < len(profiles):
            truth.append(set())
        truth[int(identity[1:])-1].add(actor)
    return profiles, truth


def observation(engine, segmenter, profiles, pcm, start):
    import numpy as np
    distribution = segmenter.posterior(pcm)
    # Require one dominant solo slot across the whole 3 s window.
    if float(distribution[:, 1:4].mean(axis=0).max()) < .50:
        return None
    overlap = distribution[:, 4:].sum(axis=1)
    # Five consecutive frames at 270 samples per step cover about 84 ms.
    risk = float(np.lib.stride_tricks.sliding_window_view(overlap, 5).min(axis=1).max())
    vector, _ = timed(engine, pcm)
    return vote(start, start+len(pcm)//16, [cosine(vector, p) for p in profiles],
                max(0., min(risk, 1.)))


def evaluate(models, prior, snippets, windows, concurrent=()):
    engine, jar, segmenter = models
    profiles, original = register(engine, jar, prior, snippets)
    true_pairs = {pair for pair in combinations(range(len(original)), 2)
                  if len(original[pair[0]] | original[pair[1]]) == 1}
    witnesses = []
    elapsed = 0.
    actual_overlap = set()
    for start, audio, shared in windows:
        before = time.perf_counter()
        evidence = observation(engine, segmenter, profiles, audio, start)
        elapsed += time.perf_counter()-before
        if evidence is not None:
            witnesses.append(evidence)
        if shared:
            actual_overlap.add(start)
    for policy in POLICIES:
        candidates = proposals("anonymous", 1, witnesses, concurrent, policy)
        values = Counter(sessions=1, profiles=len(profiles), opportunities=len(true_pairs),
                         windows=len(windows), votes=len(witnesses), suggestions=len(candidates),
                         overlap_windows=len(actual_overlap), review_s=elapsed)
        for candidate in candidates:
            valid = candidate.pair in true_pairs
            values["correct" if valid else "wrong"] += 1
            values["exposed"] += int(any(a in actual_overlap for a, _ in candidate.citations))
            values["last_evidence_ms"] += candidate.citations[-1][1]-windows[0][0]
        yield policy, values


def rooms(root, models, shard, start):
    import numpy as np
    for pcm, truth in clips(root, True, shard=shard, start_s=start, end_s=start+180):
        gallery, _ = room_windows(pcm, truth)
        prior = [(actor, np.concatenate(parts)) for actor, parts in gallery.items()]
        _, schedule = partition(truth)
        early = sorted(schedule["one"], key=lambda r: r[1])
        snippets = [(actor, pcm[a*16:b*16]) for actor, a, b in early if b <= 120_000]
        timeline = list(spans(Turn(a, b, actor) for a, b, actor in truth))
        windows = []
        for when in range(120_000, 180_000, 3000):
            simultaneous = sum(max(0, min(when+3000, b)-max(when, a))
                               for a, b, active in timeline if len(active) > 1)
            windows.append((when, pcm[when*16:(when+3000)*16], simultaneous >= 80))
        yield from evaluate(models, prior, snippets, windows)


def interleave(groups, models, *, interruption=False):
    import numpy as np
    def crop(pcm, width):
        start = (len(pcm)-width)//2
        return pcm[start:start+width]
    for offset in range(0, len(groups), 5):
        voices = groups[offset:offset+5]
        openings = [(i, crop(parts[take], 16000)) for take in range(2)
                    for i, parts in enumerate(voices)]
        windows = []
        for take in (2, 3):
            for i, parts in enumerate(voices):
                sample = crop(parts[take], 48000).copy()
                if interruption:
                    other = crop(voices[(i+1) % 5][take], 9600)
                    gain = .50*np.linalg.norm(sample[19200:28800])/max(1e-6, np.linalg.norm(other))
                    sample[19200:28800] += other*gain
                    sample = sample/max(1., float(np.max(np.abs(sample))))
                windows.append((10_000+3000*len(windows), sample, interruption))
        yield from evaluate(models, [], openings, windows)


def summarize(group, data):
    totals = defaultdict(Counter)
    for policy, values in data:
        totals[policy].update(values)
    for policy, row in totals.items():
        n, possible = row["suggestions"], row["opportunities"]
        report(f"alias_{group}_{policy}", dict(
            **row, precision=row["correct"]/n if n else None,
            recall=row["correct"]/possible if possible else None,
            delay_ms=row["last_evidence_ms"]/n if n else None, review_rtf=row["review_s"]/(3*row["windows"])))


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--allow-download", action="store_true", required=True)
    p.add_argument("--jar", required=True, type=Path)
    p.add_argument("--group", choices=("matched", "further", "heldout"), required=True)
    args = p.parse_args()
    print("AMI SDM and LibriSpeech validation, CC BY 4.0. Aggregate evaluation only.")
    print("Anonymous one-second registrations, then disjoint 3 s audio. No changes to original assignments.")
    print("Repeat uses two observations at least 1s apart. Cautious vetoes weaker overlap evidence too.")
    print("Exposure means at least 80ms of reference overlap in a cited window. No lexical claims.")
    with tempfile.TemporaryDirectory() as directory:
        root = Path(directory)
        engine = encoder(fetch_encoder(root, "wespeaker", True), threads=1)
        model = fetch(root/"segments.onnx", URL, 5992913, DIGEST, True)
        models = engine, args.jar.resolve(strict=True), Segmenter(model, threads=1)
        if args.group != "heldout":
            groups = reader_audio(root, further=args.group == "further")
            split = "clean" if args.group == "further" else "other"
            summarize(split, interleave(groups, models))
            summarize(split+"_intrusion", interleave(groups, models, interruption=True))
        start, sections = {
            "matched": (240, (("room_test", 2), ("room_validation", 3))),
            "further": (420, (("fresh_test", 1), ("fresh_validation", 4))),
            "heldout": (420, (("held_test", 2), ("held_validation", 5))),
        }[args.group]
        for label, shard in sections:
            print(f"{label} shard {shard%3}, first three sessions at {start}–{start+180}s.")
            summarize(label, rooms(root, models, shard, start))


if __name__ == "__main__":
    main()
