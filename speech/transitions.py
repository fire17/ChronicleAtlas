"""Short language-transition candidates from neural VAD and local signal energy."""
from __future__ import annotations

from .routing import choose, rapid_ranges, select_edges


def quiet_edges(audio):
    """Candidate pauses sampled every 10 ms, adapting to background power."""
    import numpy as np
    n = len(audio)//160
    if n < 400:
        return []
    power = np.mean(audio[:n*160].reshape(n, 160)**2, axis=1)
    floor, loud = np.quantile(power, [.03, .90])
    threshold = max(2e-8, min(loud*.035, floor*2 + loud*.0002))
    quiet = power < threshold
    # Ignore very short clicks inside otherwise stable candidate pauses.
    quiet[1:-1] |= quiet[:-2] & quiet[2:]
    edges = np.diff(np.pad(quiet.astype("int8"), (1, 1)))
    return [((int(b)-int(a))*160, (int(a)+int(b))*80)
            for a, b in zip(np.flatnonzero(edges == 1), np.flatnonzero(edges == -1))
            if b-a >= 13 and a and b < n]


def acoustic_ranges(audio):
    vad = rapid_ranges(audio)
    return select_edges(len(audio), quiet_edges(audio) + [(128*16, b) for _, b in vad[:-1]])


def merge(parts):
    """Join contiguous same-language decisions and retain the weakest score."""
    pending = None
    for a, b, decision in parts:
        if pending:
            start, end, old = pending
            if (end == a and decision.requested and old.requested == decision.requested and
                    old.model == decision.model):
                weak = min((old, decision), key=lambda d: d.language_probability)
                pending = (start, b, weak)
                continue
            yield pending
        pending = (a, b, decision)
    if pending:
        yield pending


def transitions(audio, detector, default, mapping, floor=.75):
    def decisions():
        for a, b in acoustic_ranges(audio):
            result = detector.detect_language(audio=audio[a:b], vad_filter=False)
            yield a, b, choose(default, mapping, result, b-a, floor)
    yield from merge(decisions())
