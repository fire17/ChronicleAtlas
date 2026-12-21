"""Optional confidence-gated ASR dispatch, evaluated independently of speaker labels."""
from __future__ import annotations

from dataclasses import dataclass

from .language import ranges
from .versions import WHISPER


@dataclass(frozen=True)
class Decision:
    model: str
    language: str
    language_probability: float
    all_language_probs: tuple
    reason: str

    @property
    def requested(self):
        return self.language if self.reason == "confident" else None


def routing_map(pairs):
    result = {}
    for pair in pairs:
        lang, sep, model = pair.partition("=")
        if (sep != "=" or not lang.isascii() or not lang.isalpha() or
                not 2 <= len(lang) <= 3 or lang != lang.lower() or model not in WHISPER):
            raise ValueError("Use language=model, for example he=ivrit-turbo")
        if lang in result:
            raise ValueError("Choose only one model per language")
        if model == "ivrit-turbo" and lang != "he":
            raise ValueError("The Hebrew specialist accepts Hebrew only")
        result[lang] = model
    return result


def choose(default, mapping, result, samples, floor=.75):
    code, score, ranked = result
    second = max((float(p) for lang, p in ranked if lang != code), default=0.)
    if samples < 19200:
        reason = "short_audio"
    elif not (floor <= score <= 1. and score - second >= .20):
        reason = "low_confidence"
    elif code not in mapping:
        reason = "unmapped"
    else:
        reason = "confident"
    model = mapping[code] if reason == "confident" else default
    return Decision(model, code, float(score), tuple(ranked), reason)


def rapid_ranges(audio):
    """Find relatively short pauses while limiting repeated decoder work."""
    from faster_whisper.vad import get_speech_timestamps
    spans = get_speech_timestamps(audio, min_silence_duration_ms=128, speech_pad_ms=0)
    options = [(right["start"] - left["end"], ((left["end"] + right["start"]) // 32) * 16)
               for left, right in zip(spans, spans[1:])]
    return select_edges(len(audio), options)


def select_edges(length, options):
    # Longest pauses win. Reject cuts that leave tiny or subsecond snippets.
    edges = [0, length]
    for gap, cut in sorted(options, reverse=True):
        if 0 < cut < length and gap >= 128 * 16 and min(abs(cut - k) for k in edges) >= 2 * 16000:
            edges.append(cut)
    edges.sort()
    return list(zip(edges, edges[1:]))


def dispatch(audio, detector, default, mapping, mode="split", floor=.75):
    windows = rapid_ranges(audio) if mode == "rapid" else ranges(audio, mode)
    for a, b in windows:
        result = detector.detect_language(audio=audio[a:b], vad_filter=False)
        yield a, b, choose(default, mapping, result, b-a, floor)
