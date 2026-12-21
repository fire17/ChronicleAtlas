"""Compare local diarizers while holding ASR tokens, timestamps and scorer fixed."""
from __future__ import annotations

import argparse
from pathlib import Path
import tempfile
import time

from .adapter import Worker, windows
from .consensus import CrossCheck
from .core import Registry, spans, attribute
from .metrics import attributed_words, diarization
from .nemotron import Nemotron
from .readers import sources, render
from .reader_extra import FILES as EXTRA
from .smoke import report, synthesize, SCRIPT


def comparison(case, worker, nemo, path, reference):
    words, predicted = [], []
    registry = Registry()
    samples = 0
    for offset, audio in windows(path, 24):
        rows, turns = worker.block(audio, "benchmark", offset, registry)
        words.extend(w for row in rows for w in row["words"])
        predicted.extend((r["start_ms"], r["end_ms"], r["speaker"]) for r in turns)
        samples += len(audio)
    if not words:
        raise RuntimeError("No ASR words in evaluation")
    errors, mapping = diarization(reference, predicted)
    primary_mapping = mapping
    report(f"{case}_sherpa", dict(profiles=len(registry.profiles), **errors,
                                  **attributed_words(words, reference, mapping)))
    result = {"primary": attributed_words(words, reference, primary_mapping)}
    for preset in ("v3-streaming", "v3-offline"):
        begin = time.perf_counter()
        turns = nemo.predict(path, preset=preset)
        rtf = (time.perf_counter() - begin) * 16000 / samples
        if not turns:
            raise RuntimeError("Native model emitted no turns")
        timeline = list(spans(turns))
        labels = {turn.track: f"S{turn.track:03d}" for turn in turns}
        hyp = [(turn.start_ms, turn.end_ms, labels[turn.track]) for turn in turns]
        updated = [dict(w, **attribute(w["start_ms"], w["end_ms"], timeline, labels))
                   for w in words]
        checker = CrossCheck(predicted, turns)
        reviewed = [checker.word(w) for w in words]
        result[preset] = attributed_words(reviewed, reference, primary_mapping)
        report(f"{case}_{preset}_agreement", result[preset])
        errors, mapping = diarization(reference, hyp)
        report(f"{case}_{preset}", dict(native_diarizer_rtf=rtf, profiles=len(labels),
                                        **errors, **attributed_words(updated, reference, mapping)))

    return result


def totals(results):
    for method in ("primary", "v3-streaming", "v3-offline"):
        scored = sum(case[method]["scored_words"] for case in results)
        assigned = sum(case[method]["assigned_words"] for case in results)
        correct = sum(case[method]["correct_words"] for case in results)
        report("additional_" + method, dict(scored=scored, assigned=assigned, correct=correct,
                                           coverage=assigned/scored if scored else None,
                                           errors=assigned-correct,
                                           wrong_fraction=(assigned-correct)/assigned if assigned else None))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cli", required=True, type=Path)
    parser.add_argument("--cache", required=True, type=Path)
    parser.add_argument("--allow-download", required=True, action="store_true")
    args = parser.parse_args()
    print("English dialogue probes. Full WAV native streaming with two buffer presets.")
    print("Reference intervals are estimated from source clip boundaries. ASR held fixed.")
    print("LibriSpeech test-clean, Panayotov et al. CC BY 4.0, OpenSLR 12.")
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        path = root / "speech.wav"
        worker = Worker(args.cache, model="tiny", language="en", beam=1, allow_download=True)
        nemo = Nemotron(args.cli, args.cache, allow_download=True)
        for case, script in [("dialogue", SCRIPT), ("solo", [(SCRIPT[0][0], s) for _, s in SCRIPT])]:
            reference = synthesize(path, script)
            comparison(case, worker, nemo, path, reference)
        readers = sources(root)
        for i in (0, 4):
            for overlap in (False, True):
                case = f"group_{i // 4 + 1}_{'stress' if overlap else 'clean'}"
                reference, _ = render(path, readers[i:i+4], overlap)
                comparison(case, worker, nemo, path, reference)
        # Frozen policy. Three independent sets of four additional readers.
        extra = sources(root, EXTRA)
        results = []
        for i in (0, 4, 8):
            for overlap in (False, True):
                case = f"extra_{i // 4 + 1}_{'stress' if overlap else 'clean'}"
                reference, _ = render(path, extra[i:i+4], overlap)
                results.append(comparison(case, worker, nemo, path, reference))
        totals(results)


if __name__ == "__main__":
    main()
