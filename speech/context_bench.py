"""Decouple diarization context from immutable ASR windows and test quiet guests."""
from __future__ import annotations

import argparse
from collections import Counter, defaultdict
from pathlib import Path
import tempfile
import time

from .adapter import Worker, windows
from .cluster_bench import assess, summary
from .core import Registry
from .reader_manifest import FILES as INITIAL
from .reader_extra import FILES as ADDITIONAL
from .reader_third import FILES as THIRD
from .readers import render, sources
from .smoke import report


def groups(windows, count):
    """Bound the number of blocks retained in memory and preserve every sample."""
    group = []
    for block in windows:
        group.append(block)
        if len(group) == count:
            yield group
            group = []
    if group:
        yield group


def combined(windows, count):
    import numpy as np
    for group in groups(windows, count):
        yield group[0][0], np.concatenate([pcm for _, pcm in group])


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--allow-download", action="store_true", required=True)
    args = p.parse_args()
    print("LibriSpeech test-clean, Panayotov et al., CC BY 4.0. Estimated activity boundaries.")
    print("Same tiny ASR output, timing, and WeSpeaker weights. Vary only context and clustering.")
    with tempfile.TemporaryDirectory() as folder:
        root = Path(folder)
        path = root / "local.wav"
        worker = Worker(root, mode="diarization-only", allow_download=args.allow_download)
        asr = Worker(root, model="tiny", mode="asr-only", language="en", beam=1,
                     allow_download=args.allow_download)
        counts = defaultdict(Counter)
        work = Counter()
        duration = 0.
        for batch, files in enumerate((INITIAL, ADDITIONAL, THIRD)):
            readers = sources(root, files=files)
            for i in range(0, len(readers), 4):
                for stress in (False, True):
                    reference, _ = render(path, readers[i:i+4], stress)
                    audio = list(windows(path, 24))
                    words = []
                    for offset, pcm in audio:
                        rows, _ = asr.block(pcm, "example", offset, Registry())
                        words.extend(w for row in rows for w in row["words"])
                        duration += len(pcm)/16000
                    subset = "stress" if stress else "clear"
                    for count, threshold in ((1, .50), (2, .50), (3, .50), (3, .38), (3, .62)):
                        case = f"group{count}_cut{round(threshold*100)}"
                        start = time.perf_counter()
                        worker.set_threshold(threshold)
                        observed = [(offset, worker.observe(pcm)) for offset, pcm in combined(audio, count)]
                        work[case] += time.perf_counter() - start
                        outcome = assess(observed, reference, words)
                        counts[case, "all"].update(outcome)
                        counts[case, subset].update(outcome)
                        if stress:
                            report(f"stress_{batch}_{i//4}_{case}", summary(outcome))
        for (case, subset), result in counts.items():
            report(f"{case}_{subset}", dict(**summary(result), diarizer_rtf=work[case]/duration))


if __name__ == "__main__":
    main()
