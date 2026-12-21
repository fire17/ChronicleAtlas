"""Language decisions and VAD cuts. Preserve all decoder text when abstaining."""
from __future__ import annotations

from collections import Counter
import unicodedata


def ranges(audio, mode):
    if mode == "whole":
        return [(0, len(audio))]
    if mode != "split":
        raise ValueError("Unknown language mode")
    from faster_whisper.vad import get_speech_timestamps

    detected = get_speech_timestamps(audio, min_silence_duration_ms=550, speech_pad_ms=140)
    edges = [0]
    for left, right in zip(detected, detected[1:]):
        # Align cuts to integral milliseconds. Keep every sample to avoid clock drift.
        cut = ((left["end"] + right["start"]) // 32) * 16
        if min(cut - edges[-1], len(audio) - cut) >= 16000:
            edges.append(cut)
    return list(zip(edges, edges[1:] + [len(audio)]))


def flags(text, info, *, forced=None, expected=(), min_probability=.65):
    """Distinguish language confidence from speaker and transcription confidence."""
    language = forced or info.language
    probability = None if forced else float(info.language_probability)
    ranked = [] if forced else sorted(info.all_language_probs or [], key=lambda x: -x[1])
    choices = [dict(code=key, score=round(float(value), 5)) for key, value in ranked[:3]]
    reasons = []
    if not forced:
        runner_up = max((float(v) for key, v in ranked if key != language), default=0.)
        if probability < min_probability or probability - runner_up < .20:
            reasons.append("uncertain_language")
    if expected and language not in expected:
        reasons.append("unexpected_language")
    # Detect disagreements only. A writing system cannot identify a spoken language.
    counts = Counter(unicodedata.name(c, "").partition(" ")[0] for c in text if c.isalpha())
    if sum(c >= 3 for c in counts.values()) > 1:
        reasons.append("multiple_scripts")
    script = {"he": "HEBREW", "ar": "ARABIC", "en": "LATIN"}.get(language)
    if script and sum(counts.values()) >= 4 and counts[script] < sum(counts.values()) / 2:
        reasons.append("script_mismatch")
    return dict(language_hint=language if not reasons else "unknown",
                language_source="forced" if forced else "model",
                language_requested=forced, language_probability=probability,
                language_candidates=choices, language_review=reasons)


def annotate(row, info, *, forced=None, expected=(), min_probability=.65):
    row.update(flags(row["text"], info, forced=forced, expected=expected,
                     min_probability=min_probability))
    review = list(row["language_review"])
    if row["alignment"] != "word":
        review.append("partial_alignment")
    if row["speaker"] == "unknown":
        review.append("uncertain_speaker")
    for word in row["words"]:
        if word["probability"] < .45:
            word["review"] = True
            if "weak_asr" not in review:
                review.append("weak_asr")
    row["review_reasons"] = review
