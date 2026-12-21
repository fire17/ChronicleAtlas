"""Natural background interference with and without phone-like speech selection."""
from __future__ import annotations

import argparse
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import tempfile
import time

from .adapter import windows
from .core import UNKNOWN, Turn
from .embeddings import encoder, extract, fetch_encoder
from .environment_manifest import FILES, REVISION
from .mobile_stride import DIGEST, URL, assign, disjoint, processor
from .models import fetch
from .reader_fourth import FILES as FOURTH
from .reader_third import FILES as THIRD
from .readers import sources
from .signal_study import kotlin
from .smoke import report
from .speaker_geometry import examples

ROOT = f"https://huggingface.co/datasets/bilguun/musan-noise/resolve/{REVISION}/noise/free-sound"


def schedule(count):
    """Every reader receives two different backgrounds. No two clips reuse noise samples."""
    if count < 2:
        raise ValueError("Need distinct backgrounds")
    return [(reader, take, (reader+take) % count) for take in range(2) for reader in range(count)]


def background(root):
    import numpy as np

    def load(name):
        wav = fetch(root/name, f"{ROOT}/{name}", *FILES[name], True)
        signal = np.concatenate([pcm for _, pcm in windows(wav)])
        if len(signal) < 160_000:
            raise ValueError("Short background")
        return signal
    with ThreadPoolExecutor(max_workers=4) as pool:
        return list(pool.map(load, FILES))


def active_part(pcm, width):
    """Use one full, non-silent piece nearest the middle of this half of the file."""
    import numpy as np
    steps = len(pcm)//width
    pieces = pcm[(len(pcm)-steps*width)//2:][:steps*width].reshape(-1, width)
    for index in sorted(range(steps), key=lambda x: abs(2*x-(steps-1))):
        if np.std(pieces[index]) > 1e-5:
            return pieces[index]
    raise ValueError("No audible background in this half")


def conditions(readers, noises):
    import numpy as np

    def normalize(matrix):
        matrix = matrix - matrix.mean(axis=1, keepdims=True)
        scale = np.sqrt((matrix**2).mean(axis=1, keepdims=True))
        if np.any(scale < 1e-6):
            raise ValueError("Invalid source energy")
        return matrix/scale

    raw = examples(readers, "clean")
    width = min(map(len, raw))
    plan = schedule(len(readers))
    speech = normalize(np.stack([raw[reader*3+take+1][:width] for reader, take, _ in plan]))
    ambient = normalize(np.stack([active_part(np.array_split(noises[src], 2)[take], width)
                                  for _, take, src in plan]))
    for name, mixed in (("clean", speech), ("plus10", speech*10**.5+ambient),
                        ("equal", speech+ambient), ("minus12", speech*10**(-.6)+ambient),
                        ("background", ambient)):
        pcm = .65*mixed/np.max(np.abs(mixed), axis=1, keepdims=True)
        yield name, np.ascontiguousarray(pcm, dtype="float32")


def dominant(turns):
    """Longest eligible solo group, respecting the phone's one-second minimum."""
    groups = defaultdict(list)
    for start, stop, slots in disjoint(turns):
        if len(slots) == 1:
            groups[slots[0]].append((start, stop))
    eligible = [parts for parts in groups.values() if sum(b-a for a, b in parts) >= 16000]
    if not eligible:
        return [], 0
    intervals = max(eligible, key=lambda t: sum(b-a for a, b in t))
    return sorted(intervals, key=lambda pair: pair[0]-pair[1]), len(eligible)


def selected(diar, clips):
    """One query per clip for comparison. Additional eligible local slots are counted."""
    import numpy as np
    rows, extra = [], 0
    for i, pcm in enumerate(clips):
        turns = []
        for s in diar.process(pcm).sort_by_start_time():
            a, b = max(0, int(s.start*16000)), min(len(pcm), int(s.end*16000))
            if b > a:
                turns.append(Turn(a, b, s.speaker))
        spans, count = dominant(turns)
        if spans:
            extra += count-1
            rows.append((i, np.concatenate([pcm[a:b] for a, b in spans])[:128000]))
    return rows, extra


def trace(initial, vectors, roles, accepted):
    """Follow the anonymous app thresholds and count false claims including new IDs."""
    profiles = list(initial)
    owners = list(range(len(initial)))
    counts = Counter(accepted=0, new=0, confirmed=0, wrong=0, unknown=0)
    for role, vector, keep in zip(roles, vectors, accepted, strict=True):
        if not keep:
            continue
        counts["accepted"] += 1
        before = len(profiles)
        tag = assign(profiles, vector, set())
        if tag == UNKNOWN:
            counts["unknown"] += 1
        elif len(profiles) > before:
            counts["new"] += 1
            owners.append(role)
        elif role is not None and owners[int(tag[1:])-1] == role:
            counts["confirmed"] += 1
        else:
            counts["wrong"] += 1
    return dict(counts)


def study(root, jar):
    import numpy as np
    readers = sources(root, THIRD)+sources(root, FOURTH)
    noises = background(root)
    if len(readers) != len(noises) or any(len(group) != 3 for group in readers):
        raise ValueError("Expected one ambience per reader and three utterances each")
    plan = schedule(len(readers))
    path = fetch_encoder(root, "wespeaker", True)
    model = encoder(path, threads=1)
    diar = processor(fetch(root/"segment.onnx", URL, 5992913, DIGEST, True), path, .10)
    references = [extract(model, pcm) for pcm in examples(readers, "clean")[::3]]
    if any(x is None for x in references):
        raise ValueError("Missing reference")
    for name, clips in conditions(readers, noises):
        seconds = clips.size/16000
        for strategy in ("raw", "selected"):
            start = time.perf_counter()
            rows, extra = (selected(diar, clips) if strategy == "selected"
                           else (list(enumerate(clips)), 0))
            segmentation = time.perf_counter()-start
            pieces = [pcm for _, pcm in rows]
            ids = [plan[i][0] if name != "background" else None for i, _ in rows]
            sources_used = [plan[i][2] for i, _ in rows]
            vectors = [extract(model, pcm) for pcm in pieces]
            if any(x is None for x in vectors):
                raise ValueError("Missing evidence")
            pairs = [(i, j) for i in range(len(rows)) for j in range(i)
                     if ids[i] is None or ids[i] != ids[j]]
            high = [(i, j) for i, j in pairs if np.dot(vectors[i], vectors[j]) >= .55]
            for mode in ("none", "signal", "relative"):
                keep, _ = (kotlin(jar, pieces, variant=mode) if mode != "none" and pieces
                           else ([True]*len(rows), []))
                hits = [(i, j) for i, j in high if keep[i] and keep[j]]
                report(f"environment_{name}_{strategy}_{mode}", dict(
                    queries=len(clips), duration=seconds, eligible=len(rows), extra_slots=extra,
                    frontend_rtf=segmentation/seconds if strategy == "selected" else None,
                    different_pairs=len(pairs), high_pairs=len(hits),
                    high_same_source=sum(sources_used[i] == sources_used[j] for i, j in hits),
                    **trace(references, vectors, ids, keep)))


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--allow-download", action="store_true", required=True)
    p.add_argument("--jar", type=Path, required=True)
    args = p.parse_args()
    print("MUSAN by Snyder, Chen and Povey, CC BY 4.0. FreeSound ambient subset.")
    print("LibriSpeech by Panayotov et al., CC BY 4.0. 20 readers, one prior + two queries each.")
    print("All noise excerpts are disjoint. Each source has two different intended readers.")
    print("Relative RMS +10, 0 and -12 dB before joint peak scaling. Background has no target.")
    print("Raw or dominant solo proposal from sherpa diarization, 16kHz Linux CPU, no ASR.")
    print("Profile sequence starts with 20 clean references. All background links count as wrong.")
    print("High pairs >=.55 are diagnostic and include all pairs on the background control.")
    with tempfile.TemporaryDirectory() as directory:
        study(Path(directory), args.jar.resolve(strict=True))


if __name__ == "__main__":
    main()
