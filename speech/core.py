"""Pure speaker tracking and word attribution. Times are half-open milliseconds."""
from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass
from itertools import groupby
from math import hypot, isfinite

UNKNOWN = "unknown"


@dataclass(frozen=True)
class Turn:
    start_ms: int
    end_ms: int
    track: int  # Window-local cluster. Never an identity.


def spans(turns):
    """Partition the timeline once, preserving simultaneous local speakers."""
    events = defaultdict(list)
    for t in turns:
        if t.start_ms < 0 or t.end_ms <= t.start_ms:
            raise ValueError("invalid interval")
        events[t.start_ms].append((t.track, 1))
        events[t.end_ms].append((t.track, -1))
    active = defaultdict(int)
    cursor = 0
    for at in sorted(events):
        if at > cursor and active:
            yield cursor, at, tuple(sorted(active))
        for track, delta in events[at]:
            active[track] += delta
            if not active[track]:
                del active[track]
        cursor = at


def solo_ranges(timeline, margin_ms=80):
    """Use single-speaker interiors only, excluding uncertain transition edges."""
    ranges = defaultdict(list)
    for a, b, active in timeline:
        if len(active) == 1 and b - a >= 2 * margin_ms + 200:
            ranges[active[0]].append((a + margin_ms, b - margin_ms))
    return ranges


def unit(vector):
    values = [float(x) for x in vector]
    length = hypot(*values)
    if not isfinite(length) or length < 1e-9:
        raise ValueError("invalid embedding")
    return [x / length for x in values]


def cosine(a, b):
    if len(a) != len(b):
        raise ValueError("inconsistent embedding dimensions")
    return sum(x * y for x, y in zip(a, b))


class Registry:
    """Bounded speaker prototypes per session. No name or cross-session inference."""

    def __init__(self, profiles=(), *, link=.50, novel=.34, margin=.10, capacity=48, distinct=.55):
        if not (-1 <= novel <= link <= 1 and 0 <= margin <= 2 and -1 <= distinct <= 1 and 1 <= capacity <= 512):
            raise ValueError("invalid thresholds or capacity")
        if len(profiles) > capacity:
            raise ValueError("too many speaker profiles")
        self.profiles = [unit(v) for v in profiles]
        self.distinct = distinct
        self.link, self.novel, self.margin, self.capacity = link, novel, margin, capacity

    def assign(self, observations):
        """Input maps local track to (embedding, solo_ms). Resolve best matches first."""
        ids = {track: UNKNOWN for track in observations}
        existing = {}
        proposals = []
        for track, (vector, clean_ms) in observations.items():
            if clean_ms < 650 or vector is None:
                continue
            v = unit(vector)
            scores = sorted(((cosine(v, p), i) for i, p in enumerate(self.profiles)),
                            reverse=True)
            best, index = scores[0] if scores else (-1., None)
            second = scores[1][0] if len(scores) > 1 else -1.
            proposals.append((best, clean_ms, track, second, index, v))

        for best, ms, track, second, index, v in sorted(proposals, reverse=True):
            # A 700 ms fragment needs a stronger match than several clear seconds.
            if index not in existing and index is not None and best >= self.link + (.09 if ms < 1200 else 0):
                if best - second < self.margin:
                    continue
                # Protect against drift from weak and short utterances.
                if ms >= 1200 and best >= self.link + .04:
                    self.profiles[index] = unit(.8 * a + .2 * b
                                                for a, b in zip(self.profiles[index], v))
            elif ms >= 1200 and len(self.profiles) < self.capacity:
                # Distinguish a second simultaneous cluster from an isolated newcomer.
                # Reject ambiguous splits, and never re-use an occupied profile.
                if any(cosine(v, existing[i] if i in existing else p) >
                       (self.distinct if i in existing else self.novel)
                       for i, p in enumerate(self.profiles)):
                    continue
                index = len(self.profiles)
                self.profiles.append(v)
            else:
                continue
            existing[index] = v
            ids[track] = f"S{index + 1:03d}"
        return ids


def attribute(start, end, timeline, labels):
    """Never force an overlapped or ambiguous word into one speaker's mouth."""
    solo = defaultdict(int)
    seen = set()
    overlap_ms = 0
    for a, b, tracks in timeline:
        if a >= end:
            break
        duration = min(b, end) - max(a, start)
        if duration <= 0:
            continue
        seen.update(tracks)
        if len(tracks) > 1:
            overlap_ms += duration
        else:
            solo[tracks[0]] += duration
    choices = sorted({labels.get(track, UNKNOWN) for track in seen} - {UNKNOWN})
    result = dict(speaker=UNKNOWN, attribution="insufficient", candidates=choices,
                  overlap_ms=overlap_ms)
    if overlap_ms:
        result["attribution"] = "overlap"
    elif len(seen) > 1:
        result["attribution"] = "boundary"
    elif len(solo) == 1 and choices and max(solo.values()) >= .65 * (end - start):
        result.update(speaker=choices[0], attribution="assigned")
    return result


def window_rows(session, offset_ms, duration_ms, segments, timeline, labels, model, language):
    """Keep decoder text byte-for-byte, including whitespace and punctuation."""
    for n, seg in enumerate(segments):
        if not seg.text.strip():
            continue
        words = []
        for token in seg.words or ():
            a = min(duration_ms, max(0, round(token.start * 1000)))
            b = min(duration_ms, max(a, round(token.end * 1000)))
            words.append(dict(start_ms=a + offset_ms, end_ms=b + offset_ms,
                              text=token.word, probability=float(token.probability),
                              **attribute(a, b, timeline, labels)))
        if not words or "".join(w["text"] for w in words) != seg.text:
            # The model's segment is authoritative when alignment loses punctuation.
            groups = [(UNKNOWN, seg.text, words)]
        else:
            groups = []
            for speaker, batch in groupby(words, key=lambda w: w["speaker"]):
                batch = list(batch)
                if groups and not any(w["text"].strip() for w in batch):
                    groups[-1][2].extend(batch)
                    continue
                groups.append((speaker, None, batch))
            if any(not "".join(w["text"] for w in group).strip() for _, _, group in groups):
                groups = [(UNKNOWN, seg.text, words)]
        for part, (speaker, raw_text, items) in enumerate(groups):
            a = min((w["start_ms"] for w in items), default=offset_ms + round(seg.start * 1000))
            b = max((w["end_ms"] for w in items), default=offset_ms + round(seg.end * 1000))
            if raw_text:
                a = min(a, offset_ms + round(seg.start * 1000))
                b = max(b, offset_ms + round(seg.end * 1000))
            a = min(max(offset_ms, a), offset_ms + duration_ms - 1)
            b = min(max(a + 1, b), offset_ms + duration_ms)
            source = f"{session}:{offset_ms}:{n}"
            yield dict(id=f"{source}:{part}", session=session,
                       utterance_id=source, part=part, parts=len(groups),
                       start_ms=a, end_ms=b, speaker=speaker,
                       text=raw_text or "".join(w["text"] for w in items),
                       words=items, kind="asr", verified=False,
                       language_hint=language, model=model,
                       alignment="partial" if raw_text else "word")
