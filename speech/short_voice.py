"""Conservative secondary activity checks for isolated, short interruptions."""
from __future__ import annotations

from dataclasses import dataclass

from .core import UNKNOWN, cosine, unit
from .probes import embedding


@dataclass(frozen=True)
class Cue:
    start: int
    end: int
    track: int | None = None
    similarity: float | None = None


def energy_regions(audio):
    """20 ms activity bins with a robust local noise floor. All intervals in ms."""
    import numpy as np
    n = len(audio) // 320
    if n < 5:
        return []
    power = np.mean(audio[:n*320].reshape(n, 320)**2, axis=1)
    q05, q95 = np.quantile(power, [.05, .95])
    threshold = max(2e-8, min(q05*4, q95*.08), q95*.001)
    edges = np.diff(np.pad((power > threshold).astype("int8"), (1, 1)))
    result = []
    for a, b in zip(np.flatnonzero(edges == 1), np.flatnonzero(edges == -1)):
        a, b = int(a)*20, int(b)*20
        if result and a - result[-1][1] < 140:
            result[-1] = (result[-1][0], b)
        else:
            result.append((a, b))
    return result


def isolated(energy, vad):
    """Require independent speech and energy evidence for isolated fragments."""
    for a, b in energy:
        if not 240 <= b-a <= 1600:
            continue
        support = sum(max(0, min(b, d) - max(a, c)) for c, d in vad)
        if support >= .50 * (b-a):
            yield a, b


def inspect(worker, audio, timeline, observations, labels):
    from faster_whisper.vad import get_speech_timestamps

    vad = get_speech_timestamps(audio, threshold=.55, min_speech_duration_ms=128,
                                min_silence_duration_ms=128, speech_pad_ms=0)
    vad = [(s["start"] // 16, s["end"] // 16) for s in vad]
    cues = []
    for a, b in isolated(energy_regions(audio), vad):
        # A new cue may restore missed activity. It never invents a stable ID.
        cue = Cue(a, b)
        active = {t for s, e, tracks in timeline if min(e, b) > max(s, a) for t in tracks}
        if len(active) == 1:
            t = next(iter(active))
            v, clean_ms = observations.get(t, (None, 0))
            if labels.get(t, UNKNOWN) != UNKNOWN and v is not None and clean_ms >= 1800:
                part = embedding(worker, audio[a*16:b*16])
                if part is not None:
                    cue = Cue(a, b, t, cosine(part, unit(v)))
        cues.append(cue)
    return cues


def apply(timeline, cues, minimum=None):
    """Restore missed speech and optionally abstain on a conflicting solo track."""
    if not cues:
        return list(timeline)
    boundaries = {k for a, b, _ in timeline for k in (a, b)}
    boundaries.update(k for c in cues for k in (c.start, c.end))
    points = sorted(boundaries)
    result = []
    for a, b in zip(points, points[1:]):
        active = next((ts for s, e, ts in timeline if s <= a and b <= e), ())
        cue = next((c for c in cues if c.start <= a and b <= c.end), None)
        if cue and (not active or (active == (cue.track,) and minimum is not None and
                                   cue.similarity is not None and cue.similarity < minimum)):
            # Negative sentinel is private to this local timeline and never enrolled.
            active = (-1,)
        if active:
            if result and result[-1][1] == a and result[-1][2] == active:
                result[-1] = (result[-1][0], b, active)
            else:
                result.append((a, b, active))
    return result


def review_intervals(original, guarded, labels, session, offset):
    """Emit guarded intervals including original hypotheses for each abstention."""
    result = []
    for a, b, active in guarded:
        for track in active:
            row = dict(start_ms=offset+a, end_ms=offset+b, window_ms=offset, session=session,
                       track=track, speaker=labels.get(track, UNKNOWN))
            if track == -1:
                row["review_reason"] = "short_voice"
                row["original"] = [dict(start_ms=offset+max(a, s), end_ms=offset+min(b, e),
                                        track=t, speaker=labels.get(t, UNKNOWN))
                                   for s, e, tracks in original if min(b, e) > max(a, s)
                                   for t in tracks]
            result.append(row)
    return result


def flag(row, intervals):
    for word in row["words"]:
        if any(t.get("review_reason") == "short_voice" and
               max(t["start_ms"], word["start_ms"]) < min(t["end_ms"], word["end_ms"])
               for t in intervals):
            word["review"] = True
            word["short_voice"] = True
            if "short_voice" not in row["review_reasons"]:
                row["review_reasons"].append("short_voice")
