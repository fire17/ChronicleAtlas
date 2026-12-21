"""One-parameter CPU trial mirroring the phone's diarizer and anonymous index settings."""
from __future__ import annotations

import argparse
from collections import Counter, defaultdict
from pathlib import Path
from subprocess import run
import tempfile
import time

from .core import UNKNOWN, Turn, cosine, spans, unit
from .embeddings import encoder, extract, fetch_encoder
from .fast_trial import score, summary
from .models import fetch
from .reader_manifest import FILES
from .reader_third import FILES as OTHER
from .readers import sources, render
from .smoke import report

REVISION = "9403a6902bb58e3d5ae8c7e77c3422de279db2e0"
URL = f"https://huggingface.co/csukuangfj/sherpa-onnx-pyannote-segmentation-3-0/resolve/{REVISION}/model.onnx"
DIGEST = "220ad67ca923bef2fa91f2390c786097bf305bceb5e261d4af67b38e938e1079"


def resample(pcm):
    """Mirror the Android 31-tap, two-phase interpolation after 24 kHz decoding."""
    import numpy as np
    indices = np.arange(31)
    windows = np.lib.stride_tricks.sliding_window_view(np.pad(pcm, (15, 15)), 31)
    output = np.empty(len(pcm)*2//3, dtype="float32")
    for phase in (0, 1):
        x = indices - 15 - phase*.5
        kernel = .62*np.sinc(.62*x)*(.54-.46*np.cos(2*np.pi*indices/30))
        kernel = (kernel/kernel.sum()).astype("float32")
        n = len(output[phase::2])
        output[phase::2] = windows[phase::3][:n] @ kernel
    return output


def chunks(path):
    import numpy as np
    encoded = run(["ffmpeg", "-v", "error", "-i", str(path), "-ar", "24000", "-ac", "1",
                   "-b:a", "48k", "-f", "adts", "pipe:1"], check=True, stdout=-1).stdout
    decoded = run(["ffmpeg", "-v", "error", "-f", "aac", "-i", "pipe:0", "-f", "s16le",
                   "pipe:1"], input=encoded, check=True, stdout=-1).stdout
    pcm = np.frombuffer(decoded, dtype="<i2").astype("float32")/32768.
    block = 704*1024
    return [(i*1000//24000, resample(pcm[i:i+block])) for i in range(0, len(pcm), block)]


def assign(profiles, sample, forbidden):
    """Anonymous IDs reproduce VoiceIndex thresholds and update rule."""
    if sample is None:
        return UNKNOWN
    v = unit(sample)
    ranked = sorted(((cosine(p, v), i) for i, p in enumerate(profiles)), key=lambda x: -x[0])
    if not ranked or ranked[0][0] < .32:
        if len(profiles) >= 32:
            return UNKNOWN
        profiles.append(v)
        return f"S{len(profiles)}"
    best, i = ranked[0]
    name = f"S{i+1}"
    if best < .55 or name in forbidden or best - (ranked[1][0] if len(ranked)>1 else -1.) < .08:
        return UNKNOWN
    if best > .67:
        profiles[i] = unit(.9*a + .1*b for a, b in zip(profiles[i], v))
    return name


def disjoint(turns):
    result = []
    for a, b, active in spans(turns):
        if result and result[-1][2] == active and a-result[-1][1] < 4000:
            result[-1] = (result[-1][0], b, active)
        else:
            result.append((a, b, active))
    return result


def recognize(diarizer, extractor, audio):
    import numpy as np
    profiles, intervals = [], []
    for offset, signal in audio:
        if len(signal) < 3200 or max(abs(signal.min()), abs(signal.max())) <= .001:
            continue
        turns = []
        for s in diarizer.process(signal).sort_by_start_time():
            a, b = max(0, int(s.start*16000)), min(len(signal), int(s.end*16000))
            if b > a:
                turns.append(Turn(a, b, s.speaker))
        timeline = disjoint(turns)
        slots = defaultdict(list)
        labels = {}
        for a, b, active in timeline:
            if len(active) == 1:
                slots[active[0]].append((a, b))
        for slot, ranges in sorted(slots.items(), key=lambda x: -sum(b-a for a, b in x[1])):
            if sum(b-a for a, b in ranges) < 16000:
                continue
            ranked = sorted(ranges, key=lambda r: r[0]-r[1])
            clean = np.concatenate([signal[a:b] for a, b in ranked])[:8*16000]
            labels[slot] = assign(profiles, extract(extractor, clean), set(labels.values()))
        intervals.extend((offset+a//16, offset+b//16, labels.get(slot, UNKNOWN))
                         for a, b, active in timeline for slot in active if b//16 > a//16)
    return intervals


def processor(segment, speaker, stride):
    import sherpa_onnx as sherpa
    config = sherpa.OfflineSpeakerDiarizationConfig(
        segmentation=sherpa.OfflineSpeakerSegmentationModelConfig(
            pyannote=sherpa.OfflineSpeakerSegmentationPyannoteModelConfig(
                model=str(segment), window_shift_ratio=stride), num_threads=1),
        embedding=sherpa.SpeakerEmbeddingExtractorConfig(model=speaker, num_threads=1),
        clustering=sherpa.FastClusteringConfig(num_clusters=-1, threshold=.5),
        min_duration_on=.20, min_duration_off=.50)
    if not config.validate():
        raise ValueError("Invalid mobile approximation")
    return sherpa.OfflineSpeakerDiarization(config)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--allow-download", action="store_true", required=True)
    p.add_argument("--additional", action="store_true")
    args = p.parse_args()
    print("LibriSpeech test-clean, Panayotov et al., CC BY 4.0. Phone-compatible pinned weights.")
    print("Linux CPU, one thread. FFmpeg 24 kHz 48 kbps ADTS. This is not an Android energy test.")
    with tempfile.TemporaryDirectory() as folder:
        root = Path(folder)
        segment = fetch(root/"segments.onnx", URL, 5992913, DIGEST, args.allow_download)
        speaker = fetch_encoder(root, "wespeaker", args.allow_download)
        extractor = encoder(speaker, threads=1)
        readers = sources(root, files=OTHER if args.additional else FILES)
        path = root/"sample.wav"
        recordings = []
        for i in range(0, len(readers), 4):
            for stress in (False, True):
                reference, _ = render(path, readers[i:i+4], stress)
                # Raw FFmpeg AAC output preserves the initial 1,024-sample encoder delay.
                delayed = [(a+43, b+43, tag) for a, b, tag in reference]
                recordings.append((delayed, chunks(path), "stress" if stress else "clear"))
        for stride in (.10, .25, .50, 1.0):
            diarizer = processor(segment, speaker, stride)
            totals = defaultdict(Counter)
            for reference, blocks, label in recordings:
                before = time.perf_counter()
                hypothesis = recognize(diarizer, extractor, blocks)
                elapsed = time.perf_counter()-before
                counts = score(reference, hypothesis)
                counts.update(elapsed=elapsed, seconds=sum(len(audio) for _, audio in blocks)/16000)
                totals["all"].update(counts)
                totals[label].update(counts)
            for label, c in totals.items():
                report(f"stride_{stride}_{label}", summary(c))


if __name__ == "__main__":
    main()
