"""Matched PCM/AAC profile observations and assignment diagnostics. No person names."""
from __future__ import annotations

from collections import Counter, defaultdict
from dataclasses import dataclass
import struct
from subprocess import run
import time
import zlib

from .core import UNKNOWN, Turn, spans
from .fast_trial import score
from .mobile_stride import disjoint


@dataclass
class Segment:
    start: int
    end: int
    samples: object


@dataclass
class Support:
    file: int
    key: int
    source: tuple
    elapsed: float


def intervals(timeline):
    groups = defaultdict(list)
    for a, b, labels in timeline:
        if len(labels) == 1:
            groups[labels[0]].append((a, b))
    for key, regions in sorted(groups.items(), key=lambda r: -sum(b-a for a, b in r[1])):
        if sum(b-a for a, b in regions) < 16000:
            continue
        remaining, chosen = 128000, []
        for a, b in sorted(regions, key=lambda r: r[0]-r[1]):
            length = min(remaining, b-a)
            chosen.append((a, a+length))
            remaining -= length
            if not remaining:
                break
        yield key, tuple(chosen)


def turns(block, reference, model):
    import numpy as np
    audio = block.samples
    if len(audio) < 3200 or not np.any(np.abs(audio) > .001):
        return []
    if model is None:
        keys = {actor: i for i, actor in enumerate(sorted({c for _, _, c in reference}))}
        raw = ((16*(a-block.start), 16*(b-block.start), keys[k]) for a, b, k in reference)
    else:
        raw = ((int(s.start*16000), int(s.end*16000), s.speaker)
               for s in model.process(audio).sort_by_start_time())
    return [Turn(max(0, a), min(len(audio), b), k) for a, b, k in raw
            if max(a, 0) < min(len(audio), b)]


def serialize(blocks, reference, model, extractor):
    """Mirror grouping and compare its exact intervals and PCM digest in the actual Kotlin index."""
    import numpy as np
    data = bytearray(struct.pack(">i", len(blocks)))
    records, predictions, milliseconds = [], [], []
    for i, block in enumerate(blocks):
        data.extend(struct.pack(">i", len(block.samples)))
        data.extend(block.samples.astype(">f4").tobytes())
        start = time.perf_counter()
        chunks = turns(block, reference, model)
        milliseconds.append((time.perf_counter()-start)*1000 if model is not None else 0.)
        data.extend(struct.pack(">i", len(chunks)))
        for item in chunks:
            data.extend(struct.pack(">iii", item.start_ms, item.end_ms, item.track))
        timeline = disjoint(chunks)
        predictions.append(timeline)
        data.extend(struct.pack(">i", len(timeline)))
        for a, b, slots in timeline:
            data.extend(struct.pack(">iii", a, b, len(slots)))
            for slot in slots:
                data.extend(struct.pack(">i", slot))
        count = 0
        for key, selected in intervals(timeline):
            samples = np.concatenate([block.samples[a:b] for a, b in selected])
            crc = zlib.crc32(samples.astype(">f4").tobytes())
            start = time.perf_counter()
            stream = extractor.create_stream()
            stream.accept_waveform(sample_rate=16000, waveform=samples)
            stream.input_finished()
            if not extractor.is_ready(stream):
                raise ValueError("Missing eligible speaker vector")
            vector = np.asarray(extractor.compute(stream), dtype=">f4")
            cost = time.perf_counter()-start
            if vector.ndim != 1 or len(vector) != 256:
                raise ValueError("Unexpected embedding shape")
            data.extend(struct.pack(">iIi", key, crc, len(vector)))
            data.extend(vector.tobytes())
            records.append(Support(i, key, selected, cost))
            count += 1
        data.extend(struct.pack(">i", count))
    return data, records, predictions, milliseconds


def anchor(chosen, offset, truth):
    """Assign a scoring owner only when >=80% of sampled time is one person's solo speech."""
    amount = Counter()
    total = 0
    for a, b in chosen:
        start, end = offset+a//16, offset+b//16
        total += end-start
        for x, y, actors in truth:
            if len(actors) == 1:
                amount[actors[0]] += max(0, min(end, y)-max(start, x))
    if amount and total > 0:
        person, duration = amount.most_common(1)[0]
        if duration*5 >= total*4:
            return person
    return None


def arrivals(blocks, records, responses, truth, milliseconds):
    labels, owners, latency = {}, {}, {}
    counts = Counter()
    first = {}
    for a, _, actors in truth:
        for person in actors:
            first.setdefault(person, a)
    for row, data in zip(records, responses, strict=True):
        file, key, label, born, eligible, elapsed_ns = data
        if (file, key) != (row.file, row.key):
            raise ValueError("Kotlin slot mismatch")
        milliseconds[file] += elapsed_ns/1e6+(row.elapsed*1000 if eligible else 0.)
        counts["eligible"] += eligible
        counts["veto"] += 1-eligible
        counts["withheld"] += int(label < 0)
        short = sum(b-a for a, b in row.source) < 32000
        counts["short"] += int(short)
        if label < 0:
            continue
        name = f"S{label}"
        labels[file, key] = name
        if born:
            actor = anchor(row.source, blocks[file].start, truth)
            owners[name] = actor
            counts["new"] += 1
            counts["short_new"] += int(short)
            if actor is None:
                counts["ambiguous_new"] += 1
            elif actor in latency:
                counts["duplicate"] += 1
                counts["short_duplicate"] += int(short)
            else:
                latency[actor] = max(0, blocks[file].end-first[actor])
        if name not in owners:
            raise ValueError("Reused ID without prior enrollment")
    counts["unseen"] = len(first)-len(latency)
    return labels, owners, latency, counts


def attributions(truth, predictions, owners):
    """Score an entrant against the earlier enrollment, independently of the global mapping."""
    result = Counter()
    for a, b, actors in truth:
        if len(actors) != 1:
            continue
        actor = actors[0]
        categories = ["solo_source"]
        if actor == "D":
            categories += ["entrant"]
            if b-a <= 1100:
                categories += ["brief"]
        for kind in categories:
            result[kind+"_ms"] += b-a
        for x, y, name in predictions:
            duration = min(y, b)-max(x, a)
            if duration <= 0 or name == UNKNOWN:
                continue
            outcome = ("ambiguous" if owners[name] is None else
                       "right" if owners[name] == actor else "foreign")
            for kind in categories:
                result[f"{kind}_{outcome}_ms"] += duration
    return result


def analyze(blocks, reference, model, extractor, jar):
    payload, records, predicted, timings = serialize(blocks, reference, model, extractor)
    result = run(["java", "-jar", str(jar)], input=payload, stdout=-1, check=True, timeout=90)
    responses = [tuple(map(int, line.split())) for line in result.stdout.splitlines()]
    truth = list(spans(Turn(a, b, tag) for a, b, tag in reference))
    labels, owners, first, counts = arrivals(blocks, records, responses, truth, timings)
    tracks, solo, masked = [], [], []
    for number, (block, timeline) in enumerate(zip(blocks, predicted, strict=True)):
        for a, b, keys in timeline:
            left, right = block.start+a//16, block.start+b//16
            if right <= left:
                continue
            if len(keys) > 1:
                masked.append((left, right))
            for key in keys:
                name = labels.get((number, key), UNKNOWN)
                tracks.append((left, right, name))
                if len(keys) == 1:
                    solo.append((left, right, name))
    counts.update(score(reference, tracks, masked))
    counts.update(attributions(truth, solo, owners))
    counts.update(seconds=blocks[-1].end/1000, elapsed=sum(timings)/1000,
                  files=len(blocks), anchored=len(first))
    return counts, list(first.values()), timings
