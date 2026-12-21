"""Optional native Nemotron 3 diarization using a caller-installed NeMo-Speech.cpp CLI."""
from __future__ import annotations

import json
from pathlib import Path
import subprocess

from .core import Turn
from .models import fetch

REVISION = "52a432672732425e4c19765b9fec9b5810e6f4ba"
NAME = "Nemotron-3-Diarization.q8_0.gguf"
DIGEST = "08456d9e22cd9a323c0364d98375f3746d6e68507ebb705cd46438c534c7a3a1"


def model_path(cache, allow_download=False):
    url = f"https://huggingface.co/nvidia/Nemotron-3-Diarization/resolve/{REVISION}/{NAME}"
    return fetch(Path(cache).expanduser() / NAME, url, 107012128, DIGEST, allow_download)


def parse(document):
    turns = []
    for row in document["segments"]:
        a = max(0, round(row["start"] * 1000))
        b = round(row["end"] * 1000)
        speaker = row["speaker"]
        if type(speaker) is not int or not 1 <= speaker <= 8:
            raise ValueError("Unexpected speaker index from native diarizer")
        if a < b:
            turns.append(Turn(a, b, speaker))
    return turns


class Nemotron:
    def __init__(self, cli, cache, allow_download=False):
        self.cli = Path(cli).expanduser().resolve(strict=True)
        self.model = model_path(cache, allow_download).resolve()

    def predict(self, path, *, preset="v3-streaming", timeout=180):
        if preset not in {"v3-streaming", "v3-offline"}:
            raise ValueError("Unsupported streaming buffer preset")
        source = Path(path).resolve(strict=True)
        if source.suffix.lower() != ".wav" or not source.is_file():
            raise ValueError("Native diarizer expects a WAV file")
        cmd = [str(self.cli), "diarize", str(source), "--model", str(self.model),
               "--device", "cpu", "--format", "json", "--preset", preset]
        response = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
        if response.returncode:
            raise RuntimeError(f"Native diarizer failed with status {response.returncode}")
        return parse(json.loads(response.stdout))
