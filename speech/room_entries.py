"""Held-out reader challenge for departures, interruptions and session ID drift."""
from __future__ import annotations

import argparse
from collections import Counter, defaultdict
from pathlib import Path
import tempfile
import time

from .app_trial import add, overlay, primary_activity, review
from .embeddings import encoder, extract, fetch_encoder
from .entry_fixtures import PREVIOUS, SCHEDULE, SHARDS, mix, sources
from .epoch_policy import EpochIndex, owner_counts
from .fast_trial import score, summary
from .mobile_live_bench import decoded, rollovers
from .mobile_stride import DIGEST, URL, processor
from .models import fetch
from .nemotron import model_path
from .room_epochs import continuous, groups
from .room_native import wav
from .smoke import report
from .stream_abi import Library


def observations(extractor, spans, signal):
    """As in app_trial.identify, but let all policies see exactly the same observations."""
    import numpy as np
    regions = defaultdict(list)
    for a, b, slots, risk in spans:
        if not risk and len(slots) == 1:
            regions[slots[0]].append((a, b))
    result = []
    for slot, pieces in sorted(regions.items(), key=lambda r: -sum(b-a for a, b in r[1])):
        if sum(b-a for a, b in pieces) < 16_000:
            continue
        parts = sorted(pieces, key=lambda r: r[0]-r[1])
        clean = np.concatenate([signal[a:b] for a, b in parts])[:8*16_000]
        result.append((slot, extract(extractor, clean)))
    return result


def paths(blocks, baseline, extractor, lib, model, *, retain=False):
    policy = {"independent": EpochIndex("per_file"), "per_file": EpochIndex("per_file"),
              "pinned": EpochIndex("pinned"), "supported": EpochIndex("supported")}
    tracks = defaultdict(lambda: defaultdict(list))
    elapsed = Counter()
    alternate = []
    for epoch in groups([len(s) for _, s in blocks]):
        for index in policy.values():
            index.reset()
        start = time.perf_counter()
        linked, _, _ = continuous(lib, model, [blocks[i][1] for i in epoch])
        elapsed["continuous"] += time.perf_counter()-start
        for i, native in zip(epoch, linked, strict=True):
            offset, signal = blocks[i]
            if len(signal) < 3200 or max(abs(signal.min()), abs(signal.max())) <= .001:
                continue
            start = time.perf_counter()
            base = primary_activity(baseline, signal)
            elapsed["common"] += time.perf_counter()-start
            start = time.perf_counter()
            isolated = overlay(base, *review(lib, model, signal))
            if retain:
                alternate.append((offset, len(signal)//16, base, isolated, time.perf_counter()-start))
            separate = observations(extractor, isolated, signal)
            policy["independent"].reset()
            elapsed["isolated"] += time.perf_counter()-start
            start = time.perf_counter()
            carried = overlay(base, *native)
            shared = observations(extractor, carried, signal)
            elapsed["continuous"] += time.perf_counter()-start
            for name, index in policy.items():
                start = time.perf_counter()
                spans, obs = (isolated, separate) if name == "independent" else (carried, shared)
                ids = index.accept(obs)
                add(tracks[name], spans, ids, offset)
                elapsed[name] += time.perf_counter()-start
    return tracks, policy, elapsed, alternate


def compare(blocks, baseline, extractor, lib, model):
    tracks, policy, elapsed, _ = paths(blocks, baseline, extractor, lib, model)
    seconds = sum(len(signal) for _, signal in blocks)/16000
    reference = [(a+43, b+43, role) for a, b, role in SCHEDULE]
    for name, out in tracks.items():
        stats = score(reference, out["tracks"], out["mask"])
        stats.update(owner_counts(reference, out["tracks"], out["mask"]))
        stats.update(policy[name].stats)
        mode = "isolated" if name == "independent" else "continuous"
        stats.update(seconds=seconds, elapsed=elapsed["common"]+elapsed[mode]+elapsed[name])
        yield name, stats


def measures(c):
    return dict(**summary(c), sessions=c["sessions"], opening_owners=c["trusted"],
                slot_drift=c["drift"], reused_id=c["reuse"], veto=c["veto"],
                entrant_ms=c["entrant"], entrant_claim_ms=c["entrant_claim"],
                entrant_prior_ms=c["entrant_prior"], contaminated_sessions=c["any_merge"],
                short_ms=c["short"], short_prior_ms=c["short_prior"],
                interruption_overlap_ms=c["interrupt_overlap"], interruption_exposed_ms=c["interrupt_exposed"],
                departed_ghost_ms=c["ghost"], absent_solo_ms=c["away"],
                continuing_ms=c["continuing"], same_owner_ms=c["continuity"],
                return_ms=c["return"], return_correct_ms=c["return_correct"],
                return_wrong_prior_ms=c["return_wrong"])


def trial(root, lib):
    seg = fetch(root/"segments.onnx", URL, 5992913, DIGEST, True)
    speaker = fetch_encoder(root, "wespeaker", True)
    baseline = processor(seg, speaker, .10)
    extractor = encoder(speaker, threads=1)
    excluded = PREVIOUS.copy()
    checksums = set()
    with lib.model(model_path(root, True), chunk_frames=100) as model:
        for split in SHARDS:
            readers = sources(root, split, excluded)
            totals = defaultdict(Counter)
            for i in range(0, len(readers), 4):
                case = f"{split}-{i//4+1}"
                signal = mix(readers[i:i+4], seed=613+i)
                source = root/f"{case}.wav"
                wav(source, signal)
                audio, digest, correlation = decoded(source, root/f"{case}.aac")
                if digest in checksums:
                    raise ValueError("Repeated recording")
                checksums.add(digest)
                blocks = rollovers(audio, 234)
                report(case+"_input", dict(correlation=correlation, files=len(blocks)))
                for name, counts in compare(blocks, baseline, extractor, lib, model):
                    totals[name].update(counts)
                    report(case+"_"+name, measures(counts))
            for name, counts in totals.items():
                report(f"entry_{split}_{name}", measures(counts))


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--library", type=Path, required=True)
    p.add_argument("--allow-download", action="store_true", required=True)
    args = p.parse_args()
    print("OpenSLR 12 LibriSpeech, Panayotov et al., CC BY 4.0. New validation readers.")
    print("Twenty clean and twenty other. Scripted 110 s mixtures. Approximate speech boundaries.")
    print("Three voices, one departure, four brief/mixed entrances, a newcomer, then the returnee.")
    print("234 frames per 24 kHz AAC file. 95 s cap. One whole-recording mapping for DER.")
    print("Separate contamination counts use >=1s and >=80% agreement during only the first 30 s.")
    print("All continuous policies share identical features. Timings include those features, no ASR.")
    with tempfile.TemporaryDirectory() as directory:
        trial(Path(directory), Library(args.library))


if __name__ == "__main__":
    main()
