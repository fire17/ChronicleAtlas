"""Frozen four-second rolling identity trial at three Android AAC rollover sizes."""
from __future__ import annotations

import argparse
from collections import Counter, defaultdict
import hashlib
from pathlib import Path
import tempfile
import time
import wave

from .archive_smoke import adts
from .embeddings import encoder, extract, fetch_encoder
from .fast_trial import score, summary
from .live_slots import LiveSlots
from .mobile_stride import URL, DIGEST, processor, recognize, resample
from .models import fetch
from .pulse import Segmenter
from .reader_third import FILES as THIRD
from .reader_fourth import FILES as FOURTH
from .readers import render, sources
from .smoke import report


def decoded(path, target):
    import av
    import numpy as np
    data, frames = adts(path, target)
    with av.open(str(target), format="aac") as recording:
        samples = []
        for frame in recording.decode(audio=0):
            if frame.sample_rate != 24000 or len(frame.layout.channels) != 1:
                raise ValueError("Unexpected AAC sample rate or channels")
            samples.append(frame.to_ndarray().reshape(-1))
        pcm = np.concatenate(samples)
    if len(pcm) != frames*1024:
        raise ValueError("AAC duration mismatch")
    if pcm.dtype != np.float32 or not np.isfinite(pcm).all() or not .01 < np.max(abs(pcm)) < 1.01:
        raise ValueError("Expected unclipped normalized speech")
    normalized = (np.clip(pcm, -1, 1)*32767).astype("int16").astype("float32")/32768.
    with wave.open(str(path), "rb") as source:
        reference = np.frombuffer(source.readframes(source.getnframes()), dtype="<i2")/32768.
    # FFmpeg ADTS starts with 1,024 encoder samples at 24 kHz and may end with padding.
    if not -1 <= len(pcm)-1024-round(len(reference)*1.5) <= 1024:
        raise ValueError("AAC duration is inconsistent with the current WAV")
    down = resample(normalized)
    aligned = down[683:683+len(reference)].astype("float64")
    if len(aligned) != len(reference):
        raise ValueError("Decoded audio truncated after delay compensation")
    rms_ratio = np.linalg.norm(aligned)/np.linalg.norm(reference)
    corr = float(np.corrcoef(aligned, reference)[0, 1])
    if not .75 <= rms_ratio <= 1.25 or not corr >= .90:
        raise ValueError("AAC gain or time alignment is inconsistent with the source")
    return normalized, hashlib.sha256(data).digest(), corr


def rollovers(pcm, frames):
    step = frames*1024
    return [(i*1000//24000, resample(pcm[i:i+step])) for i in range(0, len(pcm), step)]


class Encoder:
    def __init__(self, path):
        self.model = encoder(path, threads=1)

    def vector(self, pcm):
        return extract(self.model, pcm)


def stream(net, vectors, blocks, calibrated):
    import numpy as np
    engine = LiveSlots(net, vectors, block_ms=4000, calibrated=calibrated)
    turns, elapsed = [], []
    # Simulate rolling sample input. A file rollover does not reset the acoustic history.
    rest = np.empty(0, dtype="float32")
    for _, samples in blocks:
        pcm = np.concatenate([rest, samples])
        n = len(pcm)//engine.block
        for i in range(n):
            before = time.perf_counter()
            turns.extend(engine.push(pcm[i*engine.block:(i+1)*engine.block]))
            elapsed.append((time.perf_counter()-before)*1000)
        rest = pcm[n*engine.block:].copy()
    if len(rest):
        turns.extend(engine.push(rest))
    return turns, elapsed


def compare(readers, tmp, segment, wespeaker, campplus):
    import numpy as np
    baseline = processor(segment, wespeaker, .10)
    primary = encoder(wespeaker, threads=1)
    net = Segmenter(segment, threads=1)
    encoders = {"direct_we": Encoder(wespeaker), "direct_cam": Encoder(campplus)}
    totals, timing = defaultdict(Counter), defaultdict(list)
    correlations = {}
    disagreements = 0
    for i in range(0, len(readers), 4):
        for stress in (False, True):
            case = f"group-{i//4}-stress-{int(stress)}"
            wav = tmp/(case+".wav")
            reference, _ = render(wav, readers[i:i+4], stress)
            reference = [(a+43, b+43, tag) for a, b, tag in reference]
            pcm, checksum, corr = decoded(wav, tmp/(case+".aac"))
            if checksum in correlations:
                raise ValueError("Two distinct source mixtures returned the same AAC bytes")
            correlations[checksum] = corr
            probe = resample(pcm[12000:84000])
            x, y = [voice.vector(probe) for voice in encoders.values()]
            if x is None or y is None or (len(x) == len(y) and np.allclose(x, y)):
                raise ValueError("Missing or identical speaker encoder outputs")
            for frames in (234, 352, 704):
                blocks = rollovers(pcm, frames)
                signature = [hashlib.sha256(signal).digest() for _, signal in blocks]
                seconds = sum(len(signal) for _, signal in blocks)/16000
                previous = None
                for name in ("native", *encoders):
                    start = time.perf_counter()
                    if name == "native":
                        turns = recognize(baseline, primary, blocks)
                    else:
                        turns, samples = stream(net, encoders[name], blocks, name == "direct_cam")
                        timing[frames, name].extend(samples)
                    elapsed = time.perf_counter()-start
                    if signature != [hashlib.sha256(signal).digest() for _, signal in blocks]:
                        raise ValueError("A model changed the shared input samples")
                    if name == "direct_we":
                        previous = turns
                    elif name == "direct_cam":
                        disagreements += turns != previous
                    outcome = score(reference, turns)
                    outcome.update(seconds=seconds, elapsed=elapsed)
                    for label in ("all", "stress" if stress else "clear"):
                        totals[frames, name, label].update(outcome)
    if not disagreements or len(correlations) != len(readers)//2:
        raise ValueError("Insufficient independent source or encoder variation")
    report("validation", dict(unique_aac=len(correlations), min_source_correlation=min(correlations.values()),
                              distinct_encoder_timelines=disagreements))
    for (frames, name, label), counts in totals.items():
        samples = timing[frames, name]
        report(f"frames{frames}_{name}_{label}", dict(
            **summary(counts),
            overall_block_p95_ms=float(np.quantile(samples, .95)) if samples else None))


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--allow-download", action="store_true", required=True)
    args = p.parse_args()
    print("LibriSpeech test-clean, Panayotov et al., CC BY 4.0. Twenty public readers.")
    print("First direct-slot evaluation of these readers. Scripted mixtures, estimated activity.")
    print("FFmpeg 24 kHz 48 kbps mono AAC. Same recordings repeated at each rollover.")
    print("Linux CPU, one thread for each model. Timings exclude codec, initialization and I/O.")
    with tempfile.TemporaryDirectory() as folder:
        root = Path(folder)
        segment = fetch(root/"segments.onnx", URL, 5992913, DIGEST, args.allow_download)
        we = fetch_encoder(root, "wespeaker", True)
        cam = fetch_encoder(root, "campplus", True)
        readers = sources(root, files=THIRD) + sources(root, files=FOURTH)
        compare(readers, root, segment, we, cam)


if __name__ == "__main__":
    main()
