"""ASR language-identification timing probe with quiet joins and background noise."""
from __future__ import annotations

import argparse
from collections import Counter
from pathlib import Path
import tempfile
import time

from .models import prepare_asr
from .multilingual import FILES, examples
from .route_bench import cases, count_coverage
from .routing import dispatch
from .smoke import report
from .transitions import transitions


def boundaries(times, parts, tolerance=180*16):
    """At most one observed language cut earns credit for each reference change."""
    truth = [(left[1]+right[0])//2 for left, right in zip(times, times[1:])]
    proposed = [b for _, b, _ in parts[:-1]]
    remaining = set(truth)
    matched = 0
    for cut in proposed:
        if remaining:
            closest = min(remaining, key=lambda t: abs(cut-t))
            if abs(closest-cut) <= tolerance:
                matched += 1
                remaining.remove(closest)
    return Counter(changes=len(truth), cuts=len(proposed), matched=matched)


def evaluate(model, samples, mode):
    mapping = {"he": "ivrit-turbo", "ar": "large-v3", "en": "small"}
    counts = Counter()
    start = time.perf_counter()
    for _, audio, times in samples:
        counts["samples"] += len(audio)
        if mode == "acoustic":
            parts = list(transitions(audio, model, "small", mapping))
        else:
            parts = list(dispatch(audio, model, "small", mapping, mode=mode))
        counts.update(boundaries(times, parts))
        counts["decodes"] += len(parts)
        for a, b, decision in parts:
            counts.update(count_coverage(times, a, b, decision.requested))
    return dict(joins=counts["changes"], scheduled_calls=counts["decodes"], cuts=counts["cuts"],
                matched=counts["matched"], model_rtf=(time.perf_counter()-start)*16000/counts["samples"],
                requested_rate=counts["forced"]/counts["speech"],
                correct_requested=(counts["forced"]-counts["wrong"])/counts["speech"],
                wrong_among_requested=counts["wrong"]/counts["forced"] if counts["forced"] else None)


def main():
    import numpy as np
    from faster_whisper import WhisperModel

    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--allow-download", action="store_true", required=True)
    p.add_argument("--offset", type=int, default=0)
    args = p.parse_args()
    print("Google FLEURS dev, Conneau et al., CC BY 4.0. Language timing only.")
    print(f"Offset {args.offset}, six new 6.5–9 s utterances per language. No speaker matching.")
    print("All clips include fixed random noise. Cuts within 180 ms of a join count once.")
    with tempfile.TemporaryDirectory() as folder:
        root = Path(folder)
        model = WhisperModel(prepare_asr(root, "small", True), device="cpu", compute_type="int8",
                             cpu_threads=2, local_files_only=True)
        clips = {locale.split("_")[0]: examples(root, locale, args.offset, 6, longer=True)
                 for locale in FILES}
        mono = [(text, pcm, [(0, len(pcm), code)]) for code in clips for text, pcm in clips[code]]
        for gap in (600, 120, 0, None):
            samples = mono if gap is None else list(cases(clips, gap))
            rng = np.random.default_rng(115)
            noisy = [(text, audio + rng.normal(0, .0015, len(audio)).astype("float32"), times)
                     for text, audio, times in samples]
            for mode in ("rapid", "acoustic"):
                report(f"gap_{gap}_{mode}", evaluate(model, noisy, mode))


if __name__ == "__main__":
    main()
