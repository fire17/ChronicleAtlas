"""Fetch only explicitly requested model assets and verify local copies on load."""
from __future__ import annotations

import hashlib
import os
import ssl
import tarfile
import tempfile
import urllib.request
from pathlib import Path

from .versions import REPOSITORIES, WHISPER

RELEASE = "https://github.com/k2-fsa/sherpa-onnx/releases/download"
SEGMENT = "sherpa-onnx-pyannote-segmentation-3-0"
EMBED = "wespeaker_en_voxceleb_resnet34.onnx"
SEG_HASH = "24615ee884c897d9d2ba09bb4d30da6bb1b15e685065962db5b02e76e4996488"
EMBED_HASH = "6928c40c3b5c695352998c261cb6f2250c4e52a991e324c0f63c2e10fe7c31f8"


def verified(path, size, oid):
    if not path.is_file() or path.stat().st_size != size:
        return False
    # The small JSON and vocabulary files use Hugging Face's published git blob IDs.
    digest = (hashlib.sha256() if len(oid) == 64 else
              hashlib.sha1(f"blob {size}\0".encode(), usedforsecurity=False))
    with path.open("rb") as f:
        for block in iter(lambda: f.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest() == oid


def fetch(path, url, size, oid, allow_download):
    if verified(path, size, oid):
        return path
    if not allow_download:
        raise FileNotFoundError(f"Missing or damaged {path.name}. Run 'python -m speech fetch' "
                                "with the same model and cache, then retry.")
    import certifi
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    context = ssl.create_default_context(cafile=certifi.where())
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as out:
        temp = Path(out.name)
    try:
        with urllib.request.urlopen(url, timeout=90, context=context) as response, temp.open("wb") as out:
            while block := response.read(1024 * 1024):
                if out.tell() + len(block) > size:
                    raise ValueError(f"Oversize response for {path.name}")
                out.write(block)
        if not verified(temp, size, oid):
            raise ValueError(f"Integrity check failed for {path.name}")
        os.replace(temp, path)
    finally:
        temp.unlink(missing_ok=True)
    return path


MODES = ("combined", "asr-only", "diarization-only")


def prepare(cache, model="small", allow_download=False, *, mode="combined",
            speaker_model="wespeaker"):
    if mode not in MODES:
        raise ValueError("Invalid speech mode")
    segment, embedding = (prepare_speakers(cache, allow_download, speaker_model=speaker_model)
                          if mode != "asr-only" else (None, None))
    asr = prepare_asr(cache, model, allow_download) if mode != "diarization-only" else None
    return segment, embedding, asr


def prepare_speakers(cache, allow_download=False, *, speaker_model="wespeaker"):
    from .embeddings import fetch_encoder
    cache = Path(cache).expanduser()
    archive = fetch(cache / f"{SEGMENT}.tar.bz2",
                    f"{RELEASE}/speaker-segmentation-models/{SEGMENT}.tar.bz2",
                    6958444, SEG_HASH, allow_download)
    embedding = fetch_encoder(cache, speaker_model, allow_download)
    # Fixed members only. Never extract paths, links or directories from a tar file.
    with tarfile.open(archive, "r:bz2") as tf:
        for name in ("model.onnx", "LICENSE"):
            member = tf.getmember(f"{SEGMENT}/{name}")
            if not member.isfile() or not 0 < member.size < 8_000_000:
                raise ValueError("Unexpected segmentation archive")
            data = tf.extractfile(member).read()
            target = cache / f"{SEGMENT}-{name}"
            if not verified(target, len(data), hashlib.sha256(data).hexdigest()):
                with tempfile.NamedTemporaryFile(dir=cache, delete=False) as out:
                    out.write(data)
                os.replace(out.name, target)
    return str(cache / f"{SEGMENT}-model.onnx"), str(embedding)


def prepare_asr(cache, model, allow_download=False):
    cache = Path(cache).expanduser()
    revision, files = WHISPER[model]
    repo = REPOSITORIES.get(model, f"Systran/faster-whisper-{model}")
    directory = cache / f"whisper-{model}-{revision[:10]}"
    for name, (size, oid) in files.items():
        url = f"https://huggingface.co/{repo}/resolve/{revision}/{name}"
        fetch(directory / name, url, size, oid, allow_download)
    return str(directory)
