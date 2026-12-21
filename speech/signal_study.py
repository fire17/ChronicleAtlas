"""Exercise the experimental Kotlin veto directly before phone profile assignment."""
from __future__ import annotations

import argparse
from pathlib import Path
import struct
from subprocess import run
import tempfile

from .embeddings import encoder, extract, fetch_encoder
from .reader_extra import FILES as EXTRA
from .readers import sources
from .smoke import report
from .speaker_geometry import examples


def conditions(readers):
    import numpy as np
    for name in ("clean", "quiet", "one", "short", "padded", "masked"):
        yield name, examples(readers, name)
    raw = examples(readers, "clean")
    short = examples(readers, "one")
    yield "quiet_one", [pcm*.01 for pcm in short]
    yield "limited", [np.tanh(pcm*12)*.08 for pcm in raw]
    yield "phone", [np.convolve(pcm, np.ones(4)/4, mode="same").astype("float32")*.5 for pcm in raw]
    noise = np.random.default_rng(703)
    yield "moderate_noise", [pcm+noise.normal(0, .004, len(pcm)).astype("float32") for pcm in raw]
    same = noise.normal(0, .04, 48_000)
    colored = np.convolve(same, np.ones(5)/5, mode="same")
    tone = .02*np.sin(2*np.pi*173*np.arange(48_000)/16_000)
    yield "common_filtered", [pcm*.01+colored[:len(pcm)].astype("float32") for pcm in raw]
    yield "common_tone", [pcm*.01+tone[:len(pcm)].astype("float32") for pcm in raw]
    yield "independent_noise", [pcm*.01+noise.normal(0, .02, len(pcm)).astype("float32") for pcm in raw]


def kotlin(jar, clips, *, variant="signal"):
    import numpy as np
    payload = bytearray()
    for pcm in clips:
        payload.extend(struct.pack(">I", len(pcm)))
        payload.extend(pcm.astype(">f4").tobytes())
    payload.extend(struct.pack(">I", 0))
    command = ["java", "-jar", str(jar)]
    if variant != "signal":
        if variant not in {"variation", "relative"}:
            raise ValueError("Unknown signal check")
        command.append("--"+variant)
    completed = run(command, input=payload, check=True, stdout=-1, timeout=90)
    results = [tuple(map(int, line.split())) for line in completed.stdout.splitlines()]
    if len(results) != len(clips) or any(k not in (0, 1) or t < 0 for k, t in results):
        raise ValueError("Invalid Kotlin output")
    return np.array([k == 1 for k, _ in results]), [t/1e6 for _, t in results]


def statistics(vectors, trusted):
    import numpy as np
    matrix = np.asarray(vectors, dtype="float64")
    left, right = np.triu_indices(len(vectors), 1)
    same = left//3 == right//3
    scores = (matrix @ matrix.T)[left, right]
    passed = trusted[left] & trusted[right]
    true = same & (scores >= .55)
    false = ~same & (scores >= .55)
    high = ~same & (scores >= .90)
    return dict(clips=len(vectors), accepted=int(sum(trusted)), impostors=int(sum(~same)),
                median_impostor=float(np.median(scores[~same])),
                impostor_055=int(sum(false)), after_055=int(sum(false & passed)),
                impostor_090=int(sum(high)), after_090=int(sum(high & passed)),
                same_055=int(sum(true)), retained_055=int(sum(true & passed)))


def trial(root, jar):
    import numpy as np
    net = encoder(fetch_encoder(root, "wespeaker", True), threads=1)
    all_calls = []
    for label, readers in (("first", sources(root)), ("additional", sources(root, EXTRA))):
        if any(len(group) != 3 for group in readers):
            raise ValueError("Expected three distinct utterances per reader")
        for name, clips in conditions(readers):
            accepted, elapsed = kotlin(jar, clips)
            # Score every clip, including those vetoed, to estimate the counterfactual.
            vectors = [extract(net, pcm) for pcm in clips]
            if any(v is None for v in vectors):
                raise ValueError("Missing speaker observation")
            report(f"{label}_{name}", dict(**statistics(vectors, accepted),
                                          jvm_p95_ms=float(np.quantile(elapsed, .95))))
            all_calls.extend(elapsed)
    report("signal_jvm", dict(calls=len(all_calls), p50_ms=float(np.median(all_calls)),
                              p95_ms=float(np.quantile(all_calls, .95)), max_ms=max(all_calls)))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--allow-download", action="store_true", required=True)
    parser.add_argument("--jar", type=Path, required=True)
    args = parser.parse_args()
    print("OpenSLR LibriSpeech test-clean by Panayotov et al., CC BY 4.0.")
    print("Eight repeated and twelve additional public readers, three utterances each.")
    print("Kotlin JVM on Linux, 16 kHz normalized floats. Class startup and data transfer excluded.")
    print("Each surviving pair requires two passes. Diagnostic cosine thresholds, no enrollment.")
    print("A real recording may contain changing noise, music and quiet speech at once.")
    with tempfile.TemporaryDirectory() as directory:
        trial(Path(directory), args.jar.resolve(strict=True))


if __name__ == "__main__":
    main()
