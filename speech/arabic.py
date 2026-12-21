"""Arabic-only research comparison on additional public FLEURS development readings."""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import tempfile

from .models import fetch, prepare_asr
from .multilingual import examples, score
from .smoke import report

MODELS = {
    "ar-small": ("whisper-small-arabic-ct2-int8", "b17777cd7a2e5c50dc432c3b64990394d76a827d", {
        "config.json": (2370, "e5047537059bd8f182d9ca64c470201585015187"),
        "model.bin": (244612629, "30fcc8136c1d4f3812bbdc6c666cc85697d49220801bebcb61270e7d5e528f86"),
        "processor_config.json": (409, "8f4a2ece16dab84436c57d685719ddd2e6a9927c"),
        "tokenizer.json": (3930494, "7e30a8ca85fc59e4ce975a4e6d488771714891fb"),
        "vocabulary.json": (1068103, "4f1403081291fea94e565ed322786d6e7d89246d"),
    }),
    "ar-turbo": ("whisper-large-v3-turbo-arabic-ct2-int8", "873028c03839f1a84a883a1e7e536f0041873154", {
        "config.json": (2263, "0351d1d6870005e865747b781b5d7c23ea0459cd"),
        "model.bin": (814054531, "efa94de178f110f53be1c951f6cfdd81b6aab2681adbbee1f18b77ca2e47f248"),
        "processor_config.json": (410, "22755f693c72f1a96070a4fa82465ca007d5ab91"),
        "tokenizer.json": (3930645, "33c8354828689f5daef89956ad477df739eccd16"),
        "vocabulary.json": (1068114, "0adcd01e7c237205d593b707e66dd5d7bc785d2d"),
    }),
}


def variant(tmp, model):
    repo, revision, files = MODELS[model]
    directory = tmp / model
    for name, (size, digest) in files.items():
        url = f"https://huggingface.co/Omar10lfc/{repo}/resolve/{revision}/{name}"
        fetch(directory/name, url, size, digest, True)
    # This conversion stores the feature extractor inside processor_config.
    # faster-whisper expects it as a top-level object in preprocessor_config.
    settings = json.loads((directory / "processor_config.json").read_text())["feature_extractor"]
    (directory / "preprocessor_config.json").write_text(json.dumps(settings))
    return str(directory)


def main():
    from faster_whisper import WhisperModel

    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--allow-download", action="store_true", required=True)
    p.add_argument("--offset", type=int, default=18)
    args = p.parse_args()
    print("Google FLEURS dev, Conneau et al., CC BY 4.0. No speaker matching.")
    print(f"Arabic readings at offset {args.offset}. Same forced language for all decoders.")
    with tempfile.TemporaryDirectory() as folder:
        root = Path(folder)
        samples = [(text, audio, "ar") for text, audio in examples(root, "ar_eg", args.offset, 12)]
        for name in ("small", "ar-small", "ar-turbo", "turbo"):
            path = variant(root, name) if name in MODELS else prepare_asr(root, name, True)
            model = WhisperModel(path, device="cpu", compute_type="int8", cpu_threads=2,
                                 local_files_only=True)
            report("arabic_" + name, score(model, samples, "whole", forced="ar"))
            del model


if __name__ == "__main__":
    main()
