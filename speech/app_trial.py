"""Controlled Linux approximation of Android 704-frame review and session VoiceIndex."""
from __future__ import annotations

import argparse
from collections import Counter, defaultdict
from pathlib import Path
import tempfile
import time

from .core import Turn, UNKNOWN
from .embeddings import encoder, extract, fetch_encoder
from .fast_trial import score, summary
from .meetings import clips
from .mobile_live_bench import decoded, rollovers
from .mobile_stride import DIGEST, URL, assign, disjoint, processor
from .models import fetch
from .nemotron import model_path
from .room_native import wav
from .smoke import report
from .stream_abi import Library


def overlay(base, primary, loose):
    """Sample boundaries for Android reviewSpans, including baseline-only unknowns."""
    edges = sorted({t for a, b, _ in base+primary+loose for t in (a, b)})
    rows = []
    for a, b in zip(edges, edges[1:]):
        original = next((labels for left, right, labels in base if left <= a < right), ())
        slots = tuple(sorted(s for left, right, s in primary if left <= a < right))
        alternate = {s for left, right, s in loose if left <= a < right}
        if not (original or slots or len(alternate) > 1):
            continue
        risk = len(original) > 1 or len(slots) > 1 or len(alternate) > 1
        if rows and rows[-1][1] == a and rows[-1][2:] == (slots, risk):
            rows[-1] = (rows[-1][0], b, slots, risk)
        else:
            rows.append((a, b, slots, risk))
    return rows


def primary_activity(segmenter, signal):
    turns = []
    for s in segmenter.process(signal).sort_by_start_time():
        a = max(0, int(s.start*16000))
        b = min(len(signal), int(s.end*16000))
        if a < b:
            turns.append(Turn(a, b, s.speaker))
    return disjoint(turns)


def review(lib, model, signal):
    import numpy as np
    pcm = np.clip(signal, -1., 1.)
    end = len(pcm)//16

    def sample_ranges(turns):
        return [(a*16, min(b, end)*16, tag) for a, b, tag in turns
                if min(b, end)-a >= 511]

    with lib.session(model) as stream:
        for i in range(0, len(pcm), 16000):
            lib.feed(stream, pcm[i:i+16000])
        if abs(lib.finish(stream)*10-end) > 100:
            raise ValueError("Mismatched native segment duration")
        return (sample_ranges(lib.intervals(stream)),
                sample_ranges(lib.intervals(stream, lower_by=.20)))


def identify(extractor, profiles, spans, signal, *, bound=None):
    """Up to 8 s of the longest unmasked solo spans, as in Android Inference.kt."""
    slots = defaultdict(list)
    for a, b, labels, risk in spans:
        if not risk and len(labels) == 1:
            slots[labels[0]].append((a, b))
    # The app baseline passes no prior. Only a verified uninterrupted native
    # stream can supply bindings, and unassigned slots are always retried.
    names = {} if bound is None else {k: v for k, v in bound.items() if v != UNKNOWN}
    for slot, regions in sorted(slots.items(), key=lambda r: -sum(b-a for a, b in r[1])):
        if slot in names or sum(b-a for a, b in regions) < 16000:
            continue
        import numpy as np
        ranked = sorted(regions, key=lambda r: r[0]-r[1])
        clean = np.concatenate([signal[a:b] for a, b in ranked])[:8*16000]
        names[slot] = assign(profiles, extract(extractor, clean), set(names.values()))
    return names


def add(out, spans, names, offset):
    for a, b, slots, risk in spans:
        if b//16 <= a//16:
            continue
        left, right = offset+a//16, offset+b//16
        if slots:
            out["tracks"].extend((left, right, names.get(slot, UNKNOWN)) for slot in slots)
        else:
            out["tracks"].append((left, right, UNKNOWN))
        if risk or len(slots) > 1:
            out["mask"].append((left, right))
        while a < b:
            stop = min(b, a+25*16000)
            if stop-a < 4800:
                out["short"].append((offset+a//16, offset+stop//16))
            else:
                out["decode"].append((offset+a//16, offset+stop//16))
            a = stop


def measurements(truth, out, seconds, elapsed):
    result = score(truth, out["tracks"], out["mask"])
    result.update(seconds=seconds, elapsed=elapsed, skipped=len(out["short"]),
                  decoded=len(out["decode"]),
                  skipped_ms=sum(b-a for a, b in out["short"]),
                  skipped_reference_ms=sum(max(0, min(d, b)-max(a, c))
                                           for a, b in out["short"] for c, d, _ in truth))
    return result


def evaluate(truth, blocks, baseline, extractor, lib, model):
    tracks, profiles = defaultdict(lambda: defaultdict(list)), defaultdict(list)
    timings = Counter()
    for offset, signal in blocks:
        if len(signal) < 3200 or max(abs(signal.min()), abs(signal.max())) <= .001:
            continue
        before = time.perf_counter()
        initial = primary_activity(baseline, signal)
        common = time.perf_counter()-before
        before = time.perf_counter()
        official, relaxed = review(lib, model, signal)
        native = time.perf_counter()-before
        for name in ("baseline", "app_review", "native_we"):
            start = time.perf_counter()
            if name == "baseline":
                spans = [(a, b, labels, len(labels)>1) for a, b, labels in initial]
            else:
                spans = overlay(initial if name == "app_review" else [], official, relaxed)
            names = identify(extractor, profiles[name], spans, signal)
            add(tracks[name], spans, names, offset)
            timings[name] += time.perf_counter()-start
            if name != "native_we":
                timings[name] += common
            if name != "baseline":
                timings[name] += native
    seconds = sum(len(signal) for _, signal in blocks)/16000
    for name, out in tracks.items():
        yield name, measurements(truth, out, seconds, timings[name])


def detail(counts):
    return dict(**summary(counts), decoder_regions=counts["decoded"], under_300ms=counts["skipped"],
                skipped_ms=counts["skipped_ms"], skipped_speaker_ms=counts["skipped_reference_ms"])


def recordings(root):
    import numpy as np
    seen = set()
    for i, (pcm, truth) in enumerate(clips(root, True, start_s=240, end_s=420)):
        # Leave headroom on high peaks before lossy AAC conversion.
        source = root/f"room-{i}.wav"
        gain = min(1., .70/max(float(np.max(np.abs(pcm))), 1e-6))
        wav(source, pcm*gain)
        audio, digest, corr = decoded(source, root/f"room-{i}.aac")
        if digest in seen:
            raise ValueError("Unexpected repeated recording")
        seen.add(digest)
        report(f"recording_{i+1}_audio", dict(gain=gain, correlation=corr))
        shifted = [(a+43, b+43, ref) for a, b, ref in truth]
        yield i+1, audio, shifted


def trial(root, lib):
    seg = fetch(root/"segments.onnx", URL, 5992913, DIGEST, True)
    speaker = fetch_encoder(root, "wespeaker", True)
    baseline = processor(seg, speaker, .10)
    extractor = encoder(speaker, threads=1)
    totals = defaultdict(Counter)
    with lib.model(model_path(root, True), chunk_frames=100) as model:
        for number, audio, shifted in recordings(root):
            blocks = rollovers(audio, 704)
            for name, counts in evaluate(shifted, blocks, baseline, extractor, lib, model):
                totals[name].update(counts)
                report(f"recording_{number}_{name}", detail(counts))
    for name, counts in totals.items():
        report("integrated_"+name, detail(counts))


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--library", type=Path, required=True)
    p.add_argument("--allow-download", action="store_true", required=True)
    args = p.parse_args()
    print("AMI SDM, AMI Consortium, University of Edinburgh, CC BY 4.0.")
    print("Test shard 0 first three sessions, new 240–420 s regions, 24 kHz mono 48 kbps ADTS.")
    print("Linux approximation of Android 58d39c2. No ASR. Single speaker claims honor overlap masks.")
    print("DER uses candidate tracks. Short fragments count even when no word decoder would be called.")
    print("Shared segmentation timing. Excludes loading, conversion, service IPC and storage.")
    with tempfile.TemporaryDirectory() as directory:
        trial(Path(directory), Library(args.library))


if __name__ == "__main__":
    main()
