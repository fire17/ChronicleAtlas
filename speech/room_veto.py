"""Test veto-only temporal agreement. No check may add, relabel or enroll a voice."""
from __future__ import annotations

import argparse
from collections import Counter, defaultdict
from pathlib import Path
import tempfile
import time

from .core import Turn, UNKNOWN
from .embeddings import encoder, fetch_encoder
from .entry_fixtures import PREVIOUS, SCHEDULE, SHARDS, mix, sources
from .epoch_policy import owner_counts
from .fast_trial import score
from .live_slots import slots
from .metrics import diarization
from .mobile_live_bench import decoded, rollovers
from .mobile_stride import DIGEST, URL, processor
from .models import fetch
from .nemotron import model_path
from .pulse import Segmenter
from .room_entries import measures, paths
from .room_native import disagreement_mask, wav
from .room_overlap import union
from .session_veto import Agreement
from .smoke import report
from .stream_abi import Library

SIDE = 750  # ms on each side of an AAC file boundary


def withheld(tracks, mask):
    """Unknowns retain the original multiplicity, including simultaneous tracks."""
    result = []
    for start, stop, name in tracks:
        at = start
        for a, b in mask:
            if b <= at or a >= stop:
                continue
            if at < a:
                result.append((at, a, name))
            at = min(stop, b)
            result.append((max(start, a), at, UNKNOWN))
        if at < stop:
            result.append((at, stop, name))
    return sorted(result)


def challenge(tracks, begin, end, auxiliary):
    """Align only inside the assessed region. No reference labels enter the check."""
    local = [(max(a, begin), min(b, end), tag) for a, b, tag in tracks
             if a < end and begin < b]
    other = [Turn(a, b, slot) for a, b, slot in auxiliary]
    return disagreement_mask(local, other)


def file_check(tracks, alternate, full):
    extra = []
    times = []
    for offset, duration, base, isolated, replay in alternate:
        start = time.perf_counter()
        if full:
            rows = [(a, b, ids) for a, b, ids, risk in isolated if not risk]
        else:
            rows = base
        auxiliary = [(offset+a//16, offset+b//16, ids[0]) for a, b, ids in rows
                     if b//16 > a//16 and len(ids) == 1]
        extra.extend(challenge(tracks, offset, offset+duration, auxiliary))
        times.append(time.perf_counter()-start + (replay if full else 0.))
    return union(extra), times, 0


def boundary_check(tracks, blocks, net):
    """Read a 1.5 s neighborhood of a known contiguous join. Never infer on a pause."""
    import numpy as np
    extra, timing, payload = [], [], 0
    for (at, left), (boundary, right) in zip(blocks, blocks[1:]):
        if abs(boundary-at-len(left)//16) > 1:
            raise ValueError("Non-contiguous media")
        start = time.perf_counter()
        before = min(SIDE, len(left)//16)
        after = min(SIDE, len(right)//16)
        if min(before, after) < 1 or before+after < 500:
            continue
        clip = np.concatenate([left[-before*16:], right[:after*16]])
        payload += clip.nbytes
        origin = boundary-before
        evidence = [(origin+a, origin+b, labels[0]) for a, b, labels in slots(net, clip)
                    if len(labels) == 1]
        extra.extend(challenge(tracks, origin, boundary+after, evidence))
        timing.append(time.perf_counter()-start)
    return union(extra), timing, payload


def history_checks(blocks, outputs, candidates, elapsed, full, alternate):
    witness = outputs["independent"]
    other = withheld(witness["tracks"], union(witness["mask"]))
    state = Agreement()
    disputed, strict, times = [], [], []
    for start, signal in blocks:
        before = time.perf_counter()
        veto, all_missing = state.observe(start, start+len(signal)//16, candidates, other)
        times.append(time.perf_counter()-before)
        disputed.extend(veto)
        strict.extend(all_missing)
    # Reuse the isolated native replay for local and session-wide agreement.
    # The second anonymous index and its embeddings also have a cost.
    replay = elapsed["isolated"]+elapsed["independent"]
    temporal = sum(full[1])-sum(item[-1] for item in alternate)
    return {
        "causal": (union(disputed), times, replay),
        "strict": (union(strict), times, replay),
        "joint": (union(full[0], disputed), times, replay+temporal),
    }


def compare(blocks, baseline, extractor, lib, model, net, delay, *, history=False):
    outputs, policies, elapsed, alternate = paths(blocks, baseline, extractor, lib, model, retain=True)
    raw = outputs["supported"]
    candidates = withheld(raw["tracks"], union(raw["mask"]))
    seconds = sum(len(signal) for _, signal in blocks)/16_000
    truth = [(a+delay, b+delay, role) for a, b, role in SCHEDULE]
    checks = {
        "independent": ([], [], 0),
        "supported": ([], [], 0),
        "full": file_check(candidates, alternate, True),
    }
    saved = {}
    if history:
        for name, (mask, times, replay) in history_checks(blocks, outputs, candidates, elapsed,
                                                         checks["full"], alternate).items():
            checks[name] = (mask, times, 0)
            saved[name] = replay
    else:
        checks["existing"] = file_check(candidates, alternate, False)
        checks["boundary"] = boundary_check(candidates, blocks, net)
    for name, (extra, times, pcm_bytes) in checks.items():
        primary = "independent" if name == "independent" else "supported"
        phase = "isolated" if name == "independent" else "continuous"
        out = outputs[primary]
        mask = union(out["mask"], extra)
        asserted = withheld(out["tracks"], mask)
        after, _ = diarization(truth, asserted)
        stats = score(truth, out["tracks"], mask)
        # Keep the same independent opening anchors for all veto variants. A
        # check cannot improve this metric by hiding those anchors at the start.
        future = [(max(a, 30_000+delay), b) for a, b in extra if b > 30_000+delay]
        stats.update(owner_counts(truth, out["tracks"], union(out["mask"], future), delay=delay))
        stats.update(policies[primary].stats)
        extra_time = sum(times)+saved.get(name, 0.)
        stats.update(asserted_errors=after["missed_ms"]+after["confusion_ms"]+after["false_alarm_ms"],
                     unknown_ms=sum(b-a for a, b, s in asserted if s == UNKNOWN),
                     pcm_bytes=pcm_bytes, extra_s=extra_time, seconds=seconds,
                     elapsed=elapsed["common"]+elapsed[phase]+elapsed[primary]+extra_time)
        yield name, stats, times


def details(counts, times):
    import numpy as np
    return dict(**measures(counts), assertion_der=counts["asserted_errors"]/counts["speech"],
                unknown_speaker_ms=counts["unknown_ms"], extra_s=counts["extra_s"],
                probe_pcm_bytes=counts["pcm_bytes"], calls=len(times),
                check_p95_ms=float(np.quantile(times, .95))*1000 if times else None)


def trial(root, lib, *, history=False):
    import numpy as np
    seg = fetch(root/"segments.onnx", URL, 5992913, DIGEST, True)
    speaker = fetch_encoder(root, "wespeaker", True)
    baseline = processor(seg, speaker, .10)
    extractor = encoder(speaker, threads=1)
    net = None if history else Segmenter(seg, threads=1)
    excluded, checksums = PREVIOUS.copy(), set()
    totals, times = defaultdict(Counter), defaultdict(list)
    with lib.model(model_path(root, True), chunk_frames=100) as model:
        for split in SHARDS:
            readers = sources(root, split, excluded, count=40 if history and split == "clean" else 32)
            for i in range(0, len(readers), 4):
                group = "paired" if i < 20 else "shifted"
                lead = 0 if i < 20 else 3270
                if i >= 32:
                    group, lead = "fresh", 6300
                case = f"{group}-{split}-{i//4+1}"
                signal = np.pad(mix(readers[i:i+4], seed=613+i), (lead*16, 0))
                source = root/f"{case}.wav"
                wav(source, signal)
                audio, digest, correlation = decoded(source, root/f"{case}.aac")
                if digest in checksums:
                    raise ValueError("Repeated recording")
                checksums.add(digest)
                blocks = rollovers(audio, 234)
                report(case+"_input", dict(correlation=correlation, files=len(blocks)))
                for name, counts, samples in compare(blocks, baseline, extractor, lib, model, net,
                                                     delay=43+lead, history=history):
                    totals[group, name].update(counts)
                    times[group, name].extend(samples)
                    report(case+"_"+name, details(counts, samples))
    for key, counts in totals.items():
        report(f"veto_{key[0]}_{key[1]}", details(counts, times[key]))


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--library", type=Path, required=True)
    p.add_argument("--allow-download", action="store_true", required=True)
    p.add_argument("--history", action="store_true")
    args = p.parse_args()
    print("OpenSLR 12 LibriSpeech, Panayotov et al., CC BY 4.0. Scripted 3 to 2 and entry.")
    print("Ten repeated sessions and six shifted by 3270 ms from 24 newly selected readers.")
    print("Masks only remove solo claims. Raw DER fixes the original unmasked candidate mapping.")
    print("Assertion DER treats all masked speakers as unknown and recomputes one ID permutation.")
    if args.history:
        print("Additional two clean sessions shifted 6300 ms from eight new public readers.")
        print("32x32 agreement table. Data through the current sealed file only.")
        print("Matrix policy p95 excludes independent inference. Wall RTF includes that inference.")
    else:
        print("Full replays, existing pyannote evidence or 1.5s pyannote audio per file join.")
    print("Linux CPU. Extra time includes temporal matching, excludes scoring and model startup.")
    with tempfile.TemporaryDirectory() as directory:
        trial(Path(directory), Library(args.library), history=args.history)


if __name__ == "__main__":
    main()
