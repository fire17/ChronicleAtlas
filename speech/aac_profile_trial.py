"""App-style independent AAC file replay, crossing waveform and segmentation conditions."""
from __future__ import annotations

import argparse
from collections import Counter, defaultdict
import io
import os
from pathlib import Path
from subprocess import run
import tempfile

from .aac_profiles import Segment, analyze
from .archive_smoke import adts
from .embeddings import encoder, fetch_encoder
from .entry_fixtures import PREVIOUS, SCHEDULE, mix, sources
from .fast_trial import summary
from .meetings import clips
from .mobile_stride import DIGEST, URL, processor, resample
from .models import fetch
from .room_native import wav
from .smoke import report


def packets(data):
    offset = 0
    while offset < len(data):
        head = data[offset:offset+7]
        if len(head) != 7 or head[0] != 255 or head[1] & 240 != 240:
            raise ValueError("Invalid ADTS header")
        size = (head[3] & 3)*2048+head[4]*8+(head[5] >> 5)
        if size < 8 or offset+size > len(data):
            raise ValueError("Invalid ADTS packet length")
        yield data[offset:offset+size]
        offset += size


def decode(group):
    import av
    import numpy as np
    with av.open(io.BytesIO(b"".join(group)), format="aac") as recording:
        pcm = []
        for frame in recording.decode(audio=0):
            if frame.sample_rate != 24000 or len(frame.layout.channels) != 1:
                raise ValueError("Unexpected AAC shape")
            pcm.append(frame.to_ndarray().reshape(-1))
    audio = np.concatenate(pcm)
    if len(audio) != len(group)*1024 or not np.isfinite(audio).all():
        raise ValueError("Unexpected AAC duration or missing samples")
    return (np.clip(audio, -1., 1.)*32767).astype("int16").astype("float32")/32768.


def prepare(root, number, samples, frames):
    import numpy as np
    source = root/f"public-{number}.wav"
    amplitude = min(1., .70/max(np.max(np.abs(samples)), .0001))
    wav(source, samples*amplitude)
    env = os.environ.copy()
    env.pop("LD_LIBRARY_PATH", None)
    raw = run(["ffmpeg", "-nostdin", "-v", "error", "-i", str(source), "-ar", "24000",
               "-ac", "1", "-f", "s16le", "pipe:1"], env=env, check=True, stdout=-1).stdout
    original = np.frombuffer(raw, dtype="<i2").astype("float32")/32768.
    data, count = adts(source, root/f"public-{number}.aac")
    parts = list(packets(data))
    tail = count*1024-1024-len(original)
    if not 0 <= tail < 1024 or len(parts) != count:
        raise ValueError("Unexpected encoder padding")
    # This FFmpeg configuration adds one 1,024-sample leading frame. The same
    # offset is used for both arms, never estimated separately per utterance.
    reference = np.pad(original, (1024, tail))
    compressed, linear = [], []
    for i in range(0, count, frames):
        group = parts[i:i+frames]
        begin, end = i*1024, (i+len(group))*1024
        start_ms, stop_ms = begin*1000//24000, end*1000//24000
        compressed.append(Segment(start_ms, stop_ms, resample(decode(group))))
        linear.append(Segment(start_ms, stop_ms, resample(reference[begin:end])))
    baseline = np.concatenate([s.samples for s in linear])
    restored = np.concatenate([s.samples for s in compressed])
    correlation = float(np.corrcoef(baseline, restored)[0, 1])
    if not .90 <= correlation <= 1.:
        raise ValueError("Unreliable timing or low coding correlation")
    return linear, compressed, correlation


def recordings(root, group):
    if group == "ami":
        yield from clips(root, True, shard=2, start_s=240, end_s=420)
    else:
        readers = sources(root, "other", set(PREVIOUS), count=12)
        for i in range(0, len(readers), 4):
            yield mix(readers[i:i+4], 719+i), list(SCHEDULE)


def main():
    import numpy as np
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--allow-download", required=True, action="store_true")
    p.add_argument("--frames", type=int, choices=(234, 352, 704), required=True)
    p.add_argument("--group", choices=("ami", "visitors"), required=True)
    p.add_argument("--jar", type=Path, required=True)
    args = p.parse_args()
    print("AMI SDM test shard 2, first three 240–420s segments, AMI Consortium, CC BY 4.0.")
    print("LibriSpeech validation-other by Panayotov et al., CC BY 4.0. Scripted 3 to 2 and phone entrant.")
    print("48kbps FFmpeg AAC-LC. File-local decoder reset. One fixed 43 ms annotation offset.")
    print("App VoiceIndex, disjoint and sufficientVoice in Kotlin. No native review, no ASR.")
    print("RTF for diarization, applicable embedding, gate and index. No decode, startup or transfer.")
    with tempfile.TemporaryDirectory() as directory:
        root, jar = Path(directory), args.jar.resolve(strict=True)
        path = fetch_encoder(root, "wespeaker", True)
        model = processor(fetch(root/"segment.onnx", URL, 5992913, DIGEST, True), path, .10)
        extractor = encoder(path, threads=1)
        totals = defaultdict(Counter)
        delays, costs = defaultdict(list), defaultdict(list)
        for i, (samples, truth) in enumerate(recordings(root, args.group)):
            pcm, aac, corr = prepare(root, i, samples, args.frames)
            report(f"source_{i}", dict(frames=args.frames, files=len(pcm), correlation=corr))
            reference = [(a+43, b+43, role) for a, b, role in truth]
            for name, audio in (("pcm", pcm), ("aac", aac)):
                for source, worker in (("ref", None), ("detected", model)):
                    values, first, elapsed = analyze(audio, reference, worker, extractor, jar)
                    key = f"{args.group}_{args.frames}_{name}_{source}"
                    totals[key].update(values)
                    delays[key].extend(first)
                    costs[key].extend(elapsed)
        for key, values in totals.items():
            report("registration_"+key, summary(values))
            report("counts_"+key, dict(**values, first_p50_ms=float(np.median(delays[key])) if delays[key] else None,
                                       first_p95_ms=float(np.quantile(delays[key], .95)) if delays[key] else None,
                                       file_p95_ms=float(np.quantile(costs[key], .95))))


if __name__ == "__main__":
    main()
