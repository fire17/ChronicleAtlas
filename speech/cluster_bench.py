"""Blind end-to-end speaker clustering on a third, disjoint batch with fixed ASR timing."""
from __future__ import annotations

import argparse
from collections import Counter, defaultdict
from pathlib import Path
import tempfile
import time

from .adapter import Worker, windows
from .core import Registry, UNKNOWN, attribute
from .embeddings import OPTIONS
from .metrics import attributed_words, diarization
from .reader_third import FILES
from .readers import sources, render
from .smoke import report


def assess(observed, reference, words, tuned=False):
    registry = Registry(link=.32, margin=.20, novel=.30) if tuned else Registry()
    timeline, hypothesis, names = [], [], {}
    for offset, (turns, local, obs) in observed:
        labels = registry.assign(obs)
        for t in turns:
            names[offset, t.track] = labels.get(t.track, UNKNOWN)
            hypothesis.append((t.start_ms+offset, t.end_ms+offset, labels.get(t.track, UNKNOWN)))
        timeline.extend((a+offset, b+offset, tuple((offset, t) for t in active))
                        for a, b, active in local)
    metrics, mapping = diarization(reference, hypothesis)
    marked = [dict(w, **attribute(w["start_ms"], w["end_ms"], timeline, names)) for w in words]
    attributed = attributed_words(marked, reference, mapping)
    return Counter(speech_ms=metrics["reference_ms"], missed_ms=metrics["missed_ms"],
                   extra_ms=metrics["false_alarm_ms"], confusion_ms=metrics["confusion_ms"],
                   expected=len({speaker for _, _, speaker in reference}),
                   profiles=len(registry.profiles), eligible=attributed["scored_words"],
                   assigned=attributed["assigned_words"], correct=attributed["correct_words"])


def summary(counts):
    return dict(counts, der=(counts["missed_ms"]+counts["extra_ms"]+
                            counts["confusion_ms"])/counts["speech_ms"],
                wrong_assigned=1-counts["correct"]/counts["assigned"] if counts["assigned"] else None,
                coverage=counts["assigned"]/counts["eligible"] if counts["eligible"] else None,
                correct_fraction=counts["correct"]/counts["eligible"] if counts["eligible"] else None)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--allow-download", action="store_true", required=True)
    args = p.parse_args()
    print("LibriSpeech test-clean, Panayotov et al., CC BY 4.0. Estimated activity boundaries.")
    print("Three disjoint groups. ASR and all window boundaries fixed across speaker models.")
    with tempfile.TemporaryDirectory() as folder:
        root = Path(folder)
        readers = sources(root, FILES)
        path = root / "mixture.wav"
        asr = Worker(root, mode="asr-only", model="tiny", language="en", beam=1,
                     allow_download=args.allow_download)
        clips = []
        duration = 0.
        for i in range(0, 12, 4):
            for noisy in (False, True):
                reference, _ = render(path, readers[i:i+4], noisy)
                audio = list(windows(path, 24))
                words = []
                for offset, pcm in audio:
                    rows, _ = asr.block(pcm, "example", offset, Registry())
                    words.extend(w for row in rows for w in row["words"])
                    duration += len(pcm)/16000
                clips.append((audio, reference, words, "stress" if noisy else "clear"))
        for backend in OPTIONS:
            worker = Worker(root, mode="diarization-only", speaker_model=backend, allow_download=True)
            counts = defaultdict(Counter)
            seconds = 0.
            for audio, reference, words, kind in clips:
                start = time.perf_counter()
                observed = [(offset, worker.observe(pcm)) for offset, pcm in audio]
                seconds += time.perf_counter()-start
                for tuned in ([False, True] if backend == "campplus" else [False]):
                    outcome = assess(observed, reference, words, tuned)
                    name = backend + ("_calibrated" if tuned else "")
                    counts[name + "_all"].update(outcome)
                    counts[name + "_" + kind].update(outcome)
            for key, result in counts.items():
                report(key, dict(**summary(result), full_diarization_rtf=seconds/duration))
            del worker


if __name__ == "__main__":
    main()
