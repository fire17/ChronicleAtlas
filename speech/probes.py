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


def pitch(signal):
    """Robust pitch median in semitones. This is a cue, never a speaker identity."""
    import numpy as np

    if len(signal) < 960:
        return None
    frames = np.lib.stride_tricks.sliding_window_view(signal, 800)[::320].astype("float64")
    frames -= frames.mean(axis=1, keepdims=True)
    # Normalized autocorrelation across lags corresponding to about 70–355 Hz.
    cumulative = np.pad(np.cumsum(frames**2, axis=1), ((0, 0), (1, 0)))
    lags = np.arange(45, 229)
    denom = np.sqrt(np.maximum(1e-12, cumulative[:, -1 - lags] *
                               (cumulative[:, -1:] - cumulative[:, lags])))
    spectrum = np.fft.rfft(frames, n=1600)
    corr = np.fft.irfft(abs(spectrum)**2, n=1600)[:, lags] / denom
    local = ((corr[:, 1:-1] >= corr[:, 2:]) & (corr[:, 1:-1] > corr[:, :-2]) &
             (corr[:, 1:-1] >= np.maximum(.62, corr.max(axis=1, keepdims=True) * .91)))
    valid = np.any(local, axis=1) & (cumulative[:, -1] >= .001)
    if valid.sum() < 12:
        return None
    pitches = 12 * np.log2(RATE / lags[np.argmax(local[valid], axis=1) + 1])
    return float(np.median(pitches))


def register_probe(worker, audio, registry, turns):
    """Require two repeated registers and independent embedding corroboration.

    This diagnostic applies only to a bounded single-cluster window with no
    previous speaker profiles. Testing only. It cannot resolve continuous overlap.
    """
    if len({t.track for t in turns}) != 1 or registry.profiles:
        return None
    candidates = pauses(audio)
    if not 4 <= len(candidates) <= 20 or any(b - a < 1200 for a, b in candidates):
        return None
    vectors, registers = [], []
    for a, b in candidates:
        clip = audio[a * 16:b * 16]
        register = pitch(clip)
        v = embedding(worker, clip)
        if register is None or v is None:
            return None
        vectors.append(v)
        registers.append(register)
    ordered = sorted(registers)
    gap, split = max((b - a, (a + b) / 2) for a, b in zip(ordered, ordered[1:]))
    groups = [int(p > split) for p in registers]
    if gap < 3.0 or min(groups.count(0), groups.count(1)) < 2:
        return None
    for i, v in enumerate(vectors):
        neighbors = [(cosine(v, w), j) for j, w in enumerate(vectors) if i != j]
        _, nearest = max(neighbors)
        if groups[nearest] != groups[i]:
            return None
    # Enroll an experimental pair only when the two cues agree.
    for group in (0, 1):
        group_vectors = [v for tag, v in zip(groups, vectors) if tag == group]
        registry.profiles.append(unit(sum(column) for column in zip(*group_vectors)))
    revised = [Turn(max(a, t.start_ms), min(b, t.end_ms), groups[i])
               for i, (a, b) in enumerate(candidates) for t in turns
               if max(a, t.start_ms) < min(b, t.end_ms)]
    return revised, list(spans(revised)), {0: "S001", 1: "S002"}
