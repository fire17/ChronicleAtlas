"""Runner-only LibriSpeech reader mixes. No data, text or voiceprints in reports."""
from __future__ import annotations

import argparse
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
import json
import os
from pathlib import Path
import tempfile
import wave

from .adapter import Worker, windows, RATE
from .models import fetch
from .reader_manifest import FILES, REVISION
from .smoke import report, trial

ROOT = ("https://huggingface.co/datasets/JinchuanTian/librispeech-test-clean-plain-tts"
        f"/resolve/{REVISION}")


def sources(tmp, files=FILES):
    import numpy as np

    path = fetch(tmp / "references.jsonl", f"{ROOT}/dialogues.jsonl", 3404014,
                 "c17266326df760424651f4b40f07c782a8b17039", True)
    references = {}
    with path.open(encoding="utf8") as file:
        for line in file:
            data = json.loads(line)["metadata"]
            references[data["utt_id"]] = data["text"]

    def retrieve(name):
        return fetch(tmp / Path(name).name, f"{ROOT}/{name}", *files[name], True)

    voices = defaultdict(list)
    with ThreadPoolExecutor(max_workers=4) as pool:
        for audio in pool.map(retrieve, files):
            pcm = np.concatenate([buf for _, buf in windows(audio)])
            # An estimated utterance boundary, not hand-annotated speech activity.
            audible = np.flatnonzero(np.abs(pcm) >= np.max(np.abs(pcm)) * .012)
            pcm = pcm[audible[0]:audible[-1] + 1]
            pcm *= .38 / max(.01, np.max(np.abs(pcm)))
            voices[audio.stem.split("-")[0]].append((pcm, references[audio.stem]))
    return list(voices.values())


def render(path, readers, overlap=False):
    """Three readers become two. The stress case adds a quiet fourth voice and overlap."""
    import numpy as np

    sequence = [(0, 0), (1, 0), (2, 0), (1, 1), (0, 1), (2, 1), (0, 2), (1, 2)]
    if overlap:
        sequence.insert(4, (3, 0))
    tracks, reference, script = [], [], []
    cursor = 0
    for i, (person, take) in enumerate(sequence):
        signal, text = readers[person][take]
        gap = -650 if overlap and i in {2, 4, 5, 8} else 350
        start = cursor + gap * 16
        if person == 3:
            # A crude narrower-band channel for the extra voice.
            signal = np.convolve(signal, np.ones(4) / 4, mode="same") * .45
        tracks.append((start, signal))
        cursor = start + len(signal)
        reference.append((start // 16, cursor // 16, f"reader{person}"))
        script.append((person, text))
    mix = np.zeros(cursor + 16000, dtype=np.float32)
    for start, signal in tracks:
        mix[start:start + len(signal)] += signal
    if overlap:
        mix += np.random.default_rng(17).normal(0, .003, len(mix))
    with wave.open(str(path), "wb") as stream:
        stream.setparams((1, 2, RATE, 0, "NONE", "not compressed"))
        stream.writeframes((np.clip(mix, -1, 1) * 32767).astype("<i2").tobytes())
    return reference, script


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--allow-download", action="store_true", required=True,
                   help="Fetch models and pinned licensed samples on this runner")
    p.add_argument("--cache", default=os.environ.get("ATLAS_CACHE", "~/.cache/chronicle-atlas"))
    args = p.parse_args()
    print("LibriSpeech test-clean, Panayotov et al. CC BY 4.0, OpenSLR 12.")
    print("Synthetic English reader mixes, approximate utterance boundaries.")
    print("No names or transcripts logged. WER for overlaps uses serial reference order.")
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        readers = sources(root)
        worker = Worker(args.cache, model="tiny", language="en", beam=1,
                        allow_download=args.allow_download)
        for i in (0, 4):
            for overlap in (False, True):
                case = f"group_{i // 4 + 1}_{'stress' if overlap else 'clean'}"
                path = root / "sample.wav"
                reference, script = render(path, readers[i:i+4], overlap)
                for size in (12, 24):
                    results = trial(worker, path, reference, script, size)
                    report(f"{case}_window{size}", results)
                    if not results["words"] or not results["turns"]:
                        raise RuntimeError("No speech output")


if __name__ == "__main__":
    main()
