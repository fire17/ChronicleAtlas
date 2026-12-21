"""Alternative segmentation policies for controlled experiments only."""
from __future__ import annotations

from .adapter import RATE
from .core import UNKNOWN, Turn, cosine, spans, unit


def pauses(audio):
    """Candidate pauses with sustained low energy. Use 20 ms bins and a 300 ms hold."""
    import numpy as np

    step = RATE // 50
    n = len(audio) // step
    if n == 0:
        return []
    energy = np.mean(audio[:n * step].reshape(n, step)**2, axis=1)
    floor = min(1e-5, np.quantile(energy, .9) * .001)
    edges = np.diff(np.pad((energy > floor).astype("int8"), (1, 1)))
    starts, ends = np.flatnonzero(edges == 1), np.flatnonzero(edges == -1)
    result = []
    for a, b in zip(starts, ends):
        if result and a * 20 - result[-1][1] < 300:
            result[-1] = (result[-1][0], b * 20)
        else:
            result.append((a * 20, b * 20))
    return [(int(a), int(b)) for a, b in result if b - a >= 180]


def embedding(worker, signal):
    stream = worker.extractor.create_stream()
    stream.accept_waveform(sample_rate=RATE, waveform=signal)
    stream.input_finished()
    if worker.extractor.is_ready(stream):
        return unit(worker.extractor.compute(stream))
    return None


def speaker_probe(worker, audio, reference):
    """Oracle crops for diagnostics only. Their labels never enter inference."""
    vectors = []
    for a, b, label in reference:
        v = embedding(worker, audio[a * 16:b * 16])
        if v is not None:
            vectors.append((label, v))
    scores = [(a == b, cosine(x, y)) for i, (a, x) in enumerate(vectors)
              for b, y in vectors[:i]]
    return dict(min_same=min((s for same, s in scores if same), default=None),
                max_cross=max((s for same, s in scores if not same), default=None))


def pause_probe(worker, audio, registry, turns):
    """Recheck a single inferred voice across strong pause boundaries."""
    if len({t.track for t in turns}) != 1:
        return None
    ranges = pauses(audio)
    if len(ranges) < 2:
        return None
    revised, mapping = [], {}
    for i, (a, b) in enumerate(ranges):
        clipped = [(max(a, t.start_ms), min(b, t.end_ms)) for t in turns]
        revised.extend(Turn(start, end, i) for start, end in clipped if start < end)
        if b - a >= 650 and any(start < end for start, end in clipped):
            vector = embedding(worker, audio[a * 16:b * 16])
            mapping[i] = registry.assign({i: (vector, b - a)})[i]
        else:
            mapping[i] = UNKNOWN
    return revised, list(spans(revised)), mapping
