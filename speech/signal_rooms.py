"""One-encoder timing and profile support on fixed AMI single-distant-mic windows."""
from __future__ import annotations

import argparse
from collections import Counter, defaultdict
from pathlib import Path
import tempfile
import time

from .core import Turn, spans
from .embeddings import encoder, extract, fetch_encoder
from .meetings import clips
from .signal_study import kotlin
from .signal_validation import dictation, reader_checks
from .smoke import report


def label(truth, start, end):
    """Disjoint annotations including overlap. No inferred identity as ground truth."""
    duration = end-start
    if duration <= 0:
        raise ValueError("Empty evaluation window")
    talk = Counter()
    voiced = overlapped = 0
    for left, right, names in truth:
        length = max(0, min(end, right)-max(start, left))
        if length:
            voiced += length
            overlapped += length*(len(names)>1)
            for who in names:
                talk[who] += length
    if voiced <= 50:
        return "quiet", -1
    if overlapped*5 >= duration:
        return "overlap", -1
    if len(talk) == 1 and voiced*5 >= 4*duration:
        return "solo", next(iter(talk))
    return "mixed", -1


def evaluate(truth, samples, encoder_net, jar, seconds):
    import numpy as np
    width = seconds*16000
    pieces = [samples[i:i+width] for i in range(0, len(samples)-width+1, width)]
    timeline = list(spans(Turn(a, b, speaker) for a, b, speaker in truth))
    tags, ids = zip(*(label(timeline, k*seconds*1000, (k+1)*seconds*1000)
                      for k in range(len(pieces))))
    solo = np.array(tags) == "solo"
    rms = np.sqrt(np.mean(np.square(pieces), axis=1))
    quiet = solo & (rms <= np.quantile(rms[solo], .25)) if np.any(solo) else solo
    vectors, times = [], []
    for pcm in pieces:
        before = time.perf_counter()
        vector = extract(encoder_net, pcm)
        times.append(time.perf_counter()-before)
        if vector is None:
            raise ValueError("Unexpected speaker extractor abstention")
        vectors.append(vector)
    left, right = np.triu_indices(len(pieces), 1)
    comparable = solo[left] & solo[right]
    same = np.asarray(ids)[left] == np.asarray(ids)[right]
    scores = (np.asarray(vectors) @ np.asarray(vectors).T)[left, right]
    for policy in ("no_check", "signal", "relative"):
        if policy == "no_check":
            passes, elapsed = np.ones(len(pieces), dtype=bool), [0.]*len(pieces)
        else:
            passes, elapsed = kotlin(jar, pieces, variant=policy)
        pair = comparable & passes[left] & passes[right]
        matches = pair & (scores >= .55)
        result = Counter(windows=len(pieces), accepted=int(passes.sum()),
                         duration=len(pieces)*seconds, model_s=float(np.asarray(times)[passes].sum()),
                         guard_ms=sum(elapsed), low_solo=int(quiet.sum()),
                         low_accepted=int((passes & quiet).sum()), true_pairs=int((pair & same).sum()),
                         false_pairs=int((pair & ~same).sum()), same_hits=int((matches & same).sum()),
                         impostor_hits=int((matches & ~same).sum()))
        for group in ("solo", "mixed", "quiet", "overlap"):
            relevant = np.asarray(tags) == group
            result[group] = int(relevant.sum())
            result[group+"_accepted"] = int((passes & relevant).sum())
        yield policy, result, elapsed


def room_test(root, jar):
    import numpy as np
    net = encoder(fetch_encoder(root, "wespeaker", True), threads=1)
    totals, calls = defaultdict(Counter), defaultdict(list)
    for samples, truth in clips(root, True, start_s=420, end_s=600, shard=0):
        for seconds in (1, 3):
            for policy, stats, times in evaluate(truth, samples, net, jar, seconds):
                totals[seconds, policy].update(stats)
                calls[seconds, policy].extend(times)
    for key, result in totals.items():
        seconds, policy = key
        report(f"room_support_{seconds}s_{policy}", dict(
            **result, model_rtf=result["model_s"]/result["duration"],
            projected_rtf=(result["model_s"]+result["guard_ms"]*.001)/result["duration"],
            guard_p95_ms=float(np.quantile(calls[key], .95))))


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--allow-download", action="store_true", required=True)
    p.add_argument("--jar", type=Path, required=True)
    args = p.parse_args()
    print("AMI SDM, AMI Consortium, University of Edinburgh, CC BY 4.0.")
    print("Three test shard 0 sessions, 420–600s. Raw media at 16 kHz. No ASR.")
    print("Only WeSpeaker ResNet34. One thread, warm Linux CPU, fixed 1s and 3s windows.")
    print("Projected RTF sums retained model calls and the measured JVM filter, no IPC or loading.")
    print("Solo needs >=80% speech by one speaker. Overlap needs >=20% simultaneous speech.")
    print("Quiet has <=50ms speech. Remaining windows are mixed. Categories use annotation only.")
    print("Hey Lemon CC BY 4.0, signal-only on consented dictation. No embedding or transcription.")
    print("OpenSLR 12 LibriSpeech test-clean by Panayotov et al., CC BY 4.0. Additional noise shapes.")
    with tempfile.TemporaryDirectory() as directory:
        root, jar = Path(directory), args.jar.resolve(strict=True)
        dictation(root, jar, comparison="relative")
        reader_checks(root, jar, comparison="relative")
        room_test(root, jar)


if __name__ == "__main__":
    main()
