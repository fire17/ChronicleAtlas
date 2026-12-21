"""Pinned optional speaker backends and unit-norm score fusion."""
from __future__ import annotations

from pathlib import Path

from .core import unit
from .models import EMBED, EMBED_HASH, RELEASE, fetch

URL = f"{RELEASE}/speaker-recongition-models"
ALT = ("https://huggingface.co/csukuangfj/speaker-embedding-models"
       "/resolve/7829dca2f727a909e19d85983779c16db91a8f98")
BACKENDS = {
    "wespeaker": (EMBED, URL, 26534404, EMBED_HASH),
    "campplus": ("3dspeaker_speech_campplus_sv_zh_en_16k-common_advanced.onnx", URL,
                 28281165, "53cab20ba8f2eb2f6e2d89ecc18e88ef3222169b61b4419cbc13666744a4574b"),
    "titanet": ("nemo_en_titanet_small.onnx", ALT, 40257283,
                "ad4a1802485d8b34c722d2a9d04249662f2ece5d28a7a039063ca22f515a789e"),
}
OPTIONS = (*BACKENDS, "wespeaker+campplus", "wespeaker+campplus+titanet")


def profile_key(choice):
    if choice not in OPTIONS:
        raise ValueError("Unsupported speaker model")
    return "+".join(BACKENDS[name][3] for name in choice.split("+"))


def fetch_encoder(cache, name, allow_download):
    filename, base, size, sha256 = BACKENDS[name]
    return str(fetch(Path(cache).expanduser()/filename, f"{base}/{filename}",
                     size, sha256, allow_download))


def encoder(path, threads=2):
    import sherpa_onnx as sherpa
    config = sherpa.SpeakerEmbeddingExtractorConfig(model=path, num_threads=threads)
    return sherpa.SpeakerEmbeddingExtractor(config)


def extract(model, audio):
    stream = model.create_stream()
    stream.accept_waveform(sample_rate=16000, waveform=audio)
    stream.input_finished()
    if not model.is_ready(stream):
        return None
    try:
        return unit(model.compute(stream))
    except ValueError:
        return None


def fuse(vectors):
    """Equal-weight mean of per-encoder cosines via concatenated unit vectors."""
    if not vectors or any(v is None for v in vectors):
        return None
    return unit(value for vector in vectors for value in unit(vector))
