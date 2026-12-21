"""Probe two-speaker recovery on known simultaneous public read-speech mixtures."""
from __future__ import annotations

import argparse
from pathlib import Path
import tempfile
import time

from .adapter import Worker
from .multilingual import edits, tokens
from .overlap import Separator, assignments, decode_voice, usable
from .probes import embedding
from .readers import sources
from .smoke import report


def error(references, hypotheses):
    """Minimum error under both source permutations. Does not reward knowing names."""
    r0, r1 = [tokens(s) for s in references]
    a, b = [tokens(s) for s in hypotheses]
    return min(edits(r0, a) + edits(r1, b), edits(r0, b) + edits(r1, a)), len(r0) + len(r1)


def quality(reference, signal):
    """Scale-invariant signal-to-distortion ratio, measured in dB."""
    import numpy as np
    ref = reference.astype("float64") - reference.mean()
    estimate = signal.astype("float64") - signal.mean()
    target = ref * (np.dot(ref, estimate) / max(1e-12, np.dot(ref, ref)))
    residue = estimate - target
    return 10 * np.log10(max(1e-12, np.dot(target, target)) / max(1e-12, np.dot(residue, residue)))


def main():
    import numpy as np

    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--allow-download", action="store_true", required=True)
    args = p.parse_args()
    print("LibriSpeech test-clean, Panayotov et al., CC BY 4.0. Simulated complete overlap.")
    print("Oracle windows. Scoring both source permutations separately from speaker labeling.")
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        readers = sources(root)
        worker = Worker(root, model="tiny", language="en", beam=1, allow_download=args.allow_download)
        separator = Separator(root, allow_download=True)
        base_err = improved_err = ref_words = assigned = right = solo_false = 0

        def recognize(audio):
            return " ".join(s.text for s in decode_voice(worker, audio))

        for i in range(4):
            left, other = readers[i], readers[i + 4]
            a, ar = left[0]
            b, br = other[0]
            n = max(len(a), len(b))
            assert n <= 160000
            a = np.pad(a, (0, n - len(a)))
            b = np.pad(b, (0, n - len(b)))
            mixture = a + b
            before = time.perf_counter()
            channels = separator.separate(mixture)
            rtf = (time.perf_counter() - before) * 16000 / n
            base, count = error([ar, br], [recognize(mixture), ""])
            tracks = [recognize(channel) for channel in channels] if usable(channels) else ["", ""]
            after, _ = error([ar, br], tracks)
            base_err += base
            improved_err += after
            ref_words += count
            base_sdr = .5 * (quality(a, mixture) + quality(b, mixture))
            best_sdr, truth = max((.5 * (quality(a, x) + quality(b, y)), order) for x, y, order in
                                  [(channels[0], channels[1], ["A", "B"]),
                                   (channels[1], channels[0], ["B", "A"])])
            prototypes = {"A": embedding(worker, left[1][0]), "B": embedding(worker, other[1][0])}
            labels = assignments(prototypes, [embedding(worker, c) for c in channels])
            assigned += sum(tag != "unknown" for tag in labels)
            right += sum(tag == actual for tag, actual in zip(labels, truth))
            solo_false += int(usable(separator.separate(left[2][0])))
            report(f"pair_{i + 1}", dict(words=count, mixture_cpwer=base/count,
                                        separated_cpwer=after/count, separator_rtf=rtf,
                                        improvement_si_sdr_db=best_sdr - base_sdr))
        report("summary", dict(words=ref_words, mixture_cpwer=base_err/ref_words,
                               separated_cpwer=improved_err/ref_words,
                               assigned_channels=assigned, correct_channels=right,
                               single_voice_false_splits=solo_false, single_voice_controls=4))


if __name__ == "__main__":
    main()
