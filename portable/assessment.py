#!/usr/bin/env python3
"""Score local blind labels against word-level speaker assignments, with a frozen reference mapping."""
from __future__ import annotations

import argparse
from collections import Counter, defaultdict
from dataclasses import dataclass
import json
import math
import os
from pathlib import Path
import tempfile

if __package__:
    from . import annotate, voice_map as vm, atlas_html as atlas
    from .review_server import DATA, records
else:
    import annotate
    import voice_map as vm
    import atlas_html as atlas
    from review_server import DATA, records

SPLIT = "atlas.annotation_split.v1"
REPORT = "atlas.assessment.v1"
GROUPS = ("reference", "heldOut", "challenge")
SPEECH = ("single", "overlap", "remoteSingle", "remoteOverlap")
EXCLUDED = ("uncertain", "lowConfidence", "unknown")
MAX_MODEL_LABELS = 512


def _need(condition):
    if not condition:
        raise ValueError("Invalid or mismatched assessment inputs")


def _ratio(n, d):
    return n / d if d else None


def _groups(split, samples):
    raw = annotate._document(split, 65536)
    _need(type(raw) is dict and set(raw) == {"schema", *GROUPS} and raw["schema"] == SPLIT)
    by_anchor = {}
    for group in GROUPS:
        anchors = raw[group]
        _need(type(anchors) is list and (anchors or group == "challenge"))
        for anchor in anchors:
            _need(type(anchor) is int and anchor > 0 and anchor not in by_anchor)
            by_anchor[anchor] = group
    _need(by_anchor.keys() == {s["anchor"] for s in samples})
    return by_anchor


@dataclass(frozen=True)
class Word:
    start: int
    end: int
    predicted: tuple[str | None, ...]
    flagged: tuple[bool, ...]


@dataclass(frozen=True)
class Region:
    start: int
    end: int
    kind: str
    truth: frozenset[str]


@dataclass
class Sample:
    group: str
    status: str
    duration: int
    available: int
    regions: list[Region]
    words: list[Word]
    timing: Counter


def _kind(span, threshold):
    if span["uncertain"]:
        return "uncertain"
    if span["confidence"] < threshold:
        return "lowConfidence"
    if span["unknown"]:
        return "unknown"
    if span["nonSpeech"]:
        return "nonSpeech"
    if span["remote"]:
        return "remoteSingle" if len(span["voices"]) == 1 else "remoteOverlap"
    return "single" if len(span["voices"]) == 1 else "overlap"


def _regions(sample, threshold):
    """Include every human-labelled span and every gap, including unplayable tails."""
    intervals = [Region(s["startMs"], s["endMs"], _kind(s, threshold), frozenset(s["voices"]))
                 for s in sample["spans"]]
    intervals.extend(Region(g["startMs"], g["endMs"], "unreviewed", frozenset())
                     for g in sample["uncovered"])
    result = []
    for region in sorted(intervals, key=lambda r: r.start):
        if result and result[-1].kind == region.kind and result[-1].truth == region.truth:
            previous = result.pop()
            _need(previous.end == region.start)
            region = Region(previous.start, region.end, region.kind, region.truth)
        result.append(region)
    return result


def _words(row, duration, checked, index):
    incoming = row.get("words", [])
    result, timing = [], Counter(total=len(incoming))
    base = row["offsetMs"]
    if checked:
        start, part, checks = checked["rows"][index]
        _need(start == base and part == row.get("part") and len(checks) == len(incoming))
    if incoming and "".join(w["text"] for w in incoming) not in (row["text"], row.get("originalText")):
        timing["textMismatch"] = len(incoming)
        return result, timing
    for i, word in enumerate(incoming):
        a, b = word.get("start_ms"), word.get("end_ms")
        if a is None or b is None or b <= a:
            timing["noTiming"] += 1
            continue
        a, b = a - base, b - base
        if b <= 0 or a >= duration:
            timing["outside"] += 1
            continue
        label = word.get("speaker")
        predicted = [label if label and label.strip() and label != "unknown" else None]
        flags = [word.get("attribution") == "overlap" or word.get("overlap_ms", 0) > 0]
        if checked:
            # vm.assemble validated every row signature, checked label and reason.
            check = checks[i]
            _need(check[:3] == [word["text"], base+a, base+b])
            code = check[4]
            predicted.append(checked["voices"][code] if code >= 0 else None)
            flags.append(code == -2)
        result.append(Word(a, b, tuple(predicted), tuple(flags)))
    result.sort(key=lambda w: w.start)
    return result, timing


def _disjoint(intervals):
    end = -1
    for a, b in sorted(intervals):
        _need(a >= end and b > a)
        end = b


def _samples(snapshot, plan, labels, split, voice_map, threshold):
    payload = annotate.assemble(snapshot, plan)
    draft = annotate.validate_export(payload, labels)
    by_anchor = {s["anchor"]: s for s in draft["samples"]}
    chosen = _groups(split, draft["samples"])
    expected = {s["anchor"]: s for s in payload["samples"]}
    checked = vm.assemble(snapshot, Path(voice_map)) if voice_map is not None else None
    output, session_ranges = [], []
    part_ranges = defaultdict(list)
    index = 0
    for tag, block in records(snapshot):
        if tag != DATA:
            continue
        for raw in block:
            index += 1
            if index not in chosen:
                continue
            row = atlas.validate(raw, include_words=True)
            sample, bound = by_anchor[index], expected[index]
            duration = sample["sourceDurationMs"]
            start = row["offsetMs"]
            session_ranges.append((start, start + duration))
            file_start = bound["partOffsetMs"]
            digest = payload["media"][bound["media"]]["sha256"]
            part_ranges[digest].append((file_start, file_start + duration))
            words, timing = _words(row, duration, checked, index - 1)
            output.append(Sample(chosen[index], sample["status"], duration, sample["durationMs"],
                                 _regions(sample, threshold), words, timing))
    _need(len(output) == len(chosen))
    # No training/test leakage or repeated scoring of the same piece of audio.
    _disjoint(session_ranges)
    for ranges in part_ranges.values():
        _disjoint(ranges)
    return output


def _intervals(sample):
    """Split only at actual boundaries. Overlapping words do not multiply elapsed time."""
    cuts = {p for s in sample.regions for p in (s.start, s.end)}
    events = defaultdict(list)
    for i, w in enumerate(sample.words):
        events[max(0, w.start)].append((i, w))
        events[min(sample.duration, w.end)].append((i, None))
    marks = sorted(cuts.union(events))
    active, region = {}, 0
    for a, b in zip(marks, marks[1:]):
        for index, word in events[a]:
            if word is None:
                del active[index]
            else:
                active[index] = word
        while sample.regions[region].end <= a:
            region += 1
        yield sample.regions[region], b-a, active.values()


def _optimum(weights):
    """Maximum-weight one-to-one assignment with a zero-weight dummy for every row."""
    n = len(weights)
    if not n:
        return 0, []
    real = len(weights[0])
    m = real + n
    # Rectangular Hungarian algorithm. Costs are negative integer milliseconds.
    u, v, p, via = [0]*(n+1), [0]*(m+1), [0]*(m+1), [0]*(m+1)
    for row in range(1, n+1):
        p[0] = row
        best, used, j = [math.inf]*(m+1), [False]*(m+1), 0
        while p[j]:
            used[j] = True
            i = p[j]
            delta, following = math.inf, 0
            for k in range(1, m+1):
                if used[k]:
                    continue
                cost = -weights[i-1][k-1] if k <= real else 0
                cost -= u[i] + v[k]
                if cost < best[k]:
                    best[k], via[k] = cost, j
                if best[k] < delta:
                    delta, following = best[k], k
            for k in range(m+1):
                if used[k]:
                    u[p[k]] += delta
                    v[k] -= delta
                else:
                    best[k] -= delta
            j = following
        while j:
            prev = via[j]
            p[j] = p[prev]
            j = prev
    pairs = [(p[j]-1, j-1) for j in range(1, real+1) if p[j] and weights[p[j]-1][j-1] > 0]
    return sum(weights[i][j] for i, j in pairs), pairs


def _fit(reference):
    # The checked map uses the same model label vocabulary. Count one vote per
    # millisecond when the available systems supply only one distinct label.
    votes, humans = Counter(), set()
    disagreement = 0
    for sample in reference:
        _need(sample.group == "reference")
        for segment, length, active in _intervals(sample):
            if segment.kind != "single":
                continue
            human = next(iter(segment.truth))
            humans.add(human)
            offered = {label for word in active for label in word.predicted if label is not None}
            if len(offered) == 1:
                votes[human, next(iter(offered))] += length
            elif offered:
                disagreement += length
    truth = sorted(humans)
    labels = sorted({label for _, label in votes})
    _need(len(labels) <= MAX_MODEL_LABELS)
    weights = [[votes[human, label] for label in labels] for human in truth]
    optimum, pairs = _optimum(weights)
    mapping = {}
    for i, j in pairs:
        # Retain a pair only when *every* optimum contains it. A symmetric
        # reference never warrants a guess about which anonymous label is which.
        weight, weights[i][j] = weights[i][j], 0
        without, _ = _optimum(weights)
        weights[i][j] = weight
        if without < optimum:
            mapping[labels[j]] = truth[i]
    report = dict(source="reference", humanVoices=len(humans), modelLabelsWithSupport=len(labels),
                  votedMs=sum(votes.values()), conflictingMs=disagreement,
                  optimumMs=optimum, fixedMs=sum(votes[human, label] for label, human in mapping.items()),
                  fixedPairs=len(mapping), ambiguousPairs=len(pairs)-len(mapping))
    return mapping, report


def _add(bucket, truth, active, system, mapping, amount):
    bucket["eligible"] += amount
    if not active:
        bucket["noTimedWord"] += amount
        return
    if any(w.flagged[system] for w in active):
        bucket["overlapFlag"] += amount
    labels = {w.predicted[system] for w in active if w.predicted[system] is not None}
    if not labels:
        bucket["abstained"] += amount
        return
    bucket["assigned"] += amount
    if len(labels) > 1:
        bucket["multipleAssignments"] += amount
    if not truth:  # Explicit non-speech is scored as a false assignment only.
        return
    if any(label not in mapping for label in labels):
        bucket["unmapped"] += amount
        return
    identified = {mapping[label] for label in labels}
    if identified == truth:
        bucket["correct"] += amount
    elif identified < truth:
        bucket["partialSet"] += amount
    else:
        bucket["wrong"] += amount


def _metrics(counter, unit, silence=False):
    keys = ["eligible", "noTimedWord", "assigned", "abstained", "overlapFlag", "multipleAssignments"]
    n, assigned = counter["eligible"], counter["assigned"]
    _need(n == assigned + counter["abstained"] + counter["noTimedWord"])
    rates = dict(assignmentRate=_ratio(assigned, n), abstentionRate=_ratio(counter["abstained"], n),
                 noTimedWordRate=_ratio(counter["noTimedWord"], n))
    if silence:
        rates["falseAssignmentRate"] = rates.pop("assignmentRate")
    else:
        keys.extend(("correct", "wrong", "partialSet", "unmapped"))
        bad = counter["wrong"] + counter["partialSet"]
        unresolved = counter["unmapped"]
        _need(assigned == counter["correct"] + bad + unresolved)
        rates.update(correctShare=_ratio(counter["correct"], n),
                     errorAmongResolved=_ratio(bad, assigned-unresolved),
                     errorAmongAssignedLower=_ratio(bad, assigned),
                     errorAmongAssignedUpper=_ratio(bad+unresolved, assigned))
    return {**{k+unit: counter[k] for k in keys}, **rates}


def _score(samples, systems, mapping):
    status, labels, timing = Counter(), Counter(), Counter()
    scores = [defaultdict(Counter) for _ in systems]
    for sample in samples:
        status[sample.status] += 1
        if not sample.words:
            status["withoutTimedWords"] += 1
        labels["source"] += sample.duration
        labels["beyondClip"] += sample.duration - sample.available
        for region, length, active in _intervals(sample):
            labels[region.kind] += length
            if region.kind not in SPEECH and region.kind != "nonSpeech":
                continue
            for k, score in enumerate(scores):
                _add(score[region.kind], region.truth, active, k, mapping, length)
        # A word crossing a change of human label has no single trusted target.
        # Retain its time intersections above, but withhold the token score.
        timing.update(sample.timing)
        index = 0
        for w in sample.words:
            if w.start < 0 or w.end > sample.duration:
                timing["clipped"] += 1
                continue
            while sample.regions[index].end <= w.start:
                index += 1
            region = sample.regions[index]
            if w.end > region.end:
                timing["crossesBoundary"] += 1
                continue
            timing[region.kind] += 1
            if region.kind == "single":
                for k, score in enumerate(scores):
                    _add(score["singleWords"], region.truth, (w,), k, mapping, 1)
    categories = ("unreviewed", *EXCLUDED, "nonSpeech", *SPEECH)
    word_types = ("noTiming", "textMismatch", "outside", "clipped", "crossesBoundary", *categories)
    _need(sum(labels[k] for k in categories) == labels["source"])
    _need(sum(timing[k] for k in word_types) == timing["total"])
    result = {
        "samples": {"total": len(samples), **{k: status[k] for k in (
            "pending", "skipped", "partial", "saved", "withoutTimedWords")}},
        "referenceTimeMs": {k: labels[k] for k in ("source", "beyondClip", *categories)},
        "wordCounts": {k: timing[k] for k in ("total", *word_types)},
        "systems": {},
    }
    for name, score in zip(systems, scores, strict=True):
        result["systems"][name] = {
            **{kind: _metrics(score[kind], "Ms") for kind in SPEECH},
            "nonSpeech": _metrics(score["nonSpeech"], "Ms", True),
            "singleWords": _metrics(score["singleWords"], "Words"),
        }
    return result


def _stamp(path):
    st = path.stat()
    return st.st_dev, st.st_ino, st.st_size, st.st_mtime_ns, st.st_ctime_ns


def assess(snapshot, plan, labels, split, *, voice_map=None, min_confidence=0.8):
    """Return aggregate counters only. No raw text, identities, anchors, hashes or audio."""
    _need(type(min_confidence) in (int, float) and 0 <= min_confidence <= 1 and math.isfinite(min_confidence))
    snapshot = Path(snapshot)
    # Both annotation and voice-map validators reread inert Atlas data. Refuse
    # if the snapshot changes between the alignment checks and sample loading.
    stamp = _stamp(snapshot)
    samples = _samples(snapshot, plan, labels, split, voice_map, min_confidence)
    _need(stamp == _stamp(snapshot))
    systems = ("initial",) if voice_map is None else ("initial", "checked")
    groups = {key: [s for s in samples if s.group == key] for key in GROUPS}
    mapping, binding = _fit(groups["reference"])
    return {
        "schema": REPORT, "minConfidence": min_confidence, "alignment": binding,
        "groups": {key: _score(group, systems, mapping) for key, group in groups.items()},
    }


def build(snapshot, plan, labels, split, destination, *, voice_map=None, min_confidence=0.8, force=False):
    dest = Path(destination)
    _need(dest.resolve() not in {Path(v).resolve() for v in (snapshot, plan, labels, split, voice_map)
                                 if v is not None})
    if dest.exists() and not force:
        raise FileExistsError("Report already exists")
    report = assess(snapshot, plan, labels, split, voice_map=voice_map, min_confidence=min_confidence)
    tmp = None
    try:
        with tempfile.NamedTemporaryFile("w", dir=dest.parent, delete=False, encoding="utf8") as stream:
            tmp = Path(stream.name)
            json.dump(report, stream, allow_nan=False, indent=2)
            stream.write("\n")
            stream.flush()
            os.fsync(stream.fileno())
        if force:
            os.replace(tmp, dest)
        else:
            os.link(tmp, dest)
    finally:
        if tmp:
            tmp.unlink(missing_ok=True)
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("snapshot", "plan", "labels", "split", "destination"):
        parser.add_argument(name, type=Path)
    parser.add_argument("--voice-map", type=Path, help="Optional checked word labels (JSONL or JSONL.gz)")
    parser.add_argument("--min-confidence", type=float, default=0.8)
    parser.add_argument("--force", action="store_true")
    try:
        build(**vars(parser.parse_args()))
    except (ValueError, TypeError, KeyError, IndexError, OSError, RecursionError, OverflowError, EOFError):
        parser.error("Check input formats, sample signatures, non-overlapping splits and output destination.")


if __name__ == "__main__":
    main()
