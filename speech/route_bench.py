"""ASR-only test of an abstaining language router and fast language switches."""
from __future__ import annotations

import argparse
from collections import Counter
from itertools import permutations
from pathlib import Path
import tempfile
import time

from .models import prepare_asr
from .multilingual import FILES, edits, examples, score, tokens
from .routing import dispatch, routing_map
from .smoke import report


def cases(clips, gap_ms):
    """Mix the same phrases in each of six language orders, changing only pause duration."""
    import numpy as np

    for i, order in enumerate(permutations(clips)):
        pieces, ref, times = [], [], []
        position = 0
        for code in order:
            if pieces:
                pieces.append(np.zeros(gap_ms * 16, dtype="float32"))
                position += gap_ms * 16
            text, audio = clips[code][i]
            active = np.flatnonzero(np.abs(audio) > .008 * np.abs(audio).max())
            # Leave 30 ms around energy-based edges when available.
            audio = audio[max(0, active[0]-480):active[-1]+481]
            ref.append(text)
            pieces.append(audio)
            times.append((position, position + len(audio), code))
            position += len(audio)
        yield " ".join(ref), np.concatenate(pieces), times


def count_coverage(times, a, b, requested):
    total = Counter()
    for left, right, code in times:
        common = max(0, min(right, b) - max(left, a))
        total["speech"] += common
        if requested:
            total["forced"] += common
            total["wrong"] += common * int(requested != code)
    return total


def evaluate(models, samples, mapping, mode):
    counts = Counter()
    start = time.perf_counter()
    for reference, audio, intervals in samples:
        counts["samples"] += len(audio)
        transcript = []
        for a, b, decision in dispatch(audio, models["small"], "small", mapping, mode=mode):
            counts.update(count_coverage(intervals, a, b, decision.requested))
            counts["parts"] += 1
            counts["route_" + decision.model] += 1
            if not decision.requested:
                counts["abstain"] += 1
            segments, _ = models[decision.model].transcribe(
                audio[a:b], task="transcribe", language=decision.requested,
                multilingual=not decision.requested, beam_size=1, vad_filter=True, temperature=0,
                word_timestamps=True, condition_on_previous_text=False,
                vad_parameters={"min_silence_duration_ms": 600})
            transcript.extend(s.text for s in segments)
        ref = tokens(reference)
        hyp = tokens(" ".join(transcript))
        counts["words"] += len(ref)
        counts["wer"] += edits(ref, hyp)
        counts["chars"] += len("".join(ref))
        counts["cer"] += edits("".join(ref), "".join(hyp))
    return dict(words=counts["words"], wer=counts["wer"]/counts["words"],
                characters=counts["chars"], cer=counts["cer"]/counts["chars"],
                inference_rtf=(time.perf_counter()-start)*16000/counts["samples"],
                calls=counts["parts"], fallback_auto=counts["abstain"],
                requested_rate=counts["forced"]/counts["speech"],
                wrong_among_requested=counts["wrong"]/counts["forced"] if counts["forced"] else None,
                **{key: value for key, value in counts.items() if key.startswith("route_")})


def main():
    from faster_whisper import WhisperModel

    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--allow-download", action="store_true", required=True)
    p.add_argument("--offset", type=int, default=12)
    args = p.parse_args()
    print("Google FLEURS dev, Conneau et al., CC BY 4.0. No speaker matching.")
    print(f"Six phrases per language, offset {args.offset}. Trimmed clips. Scripted switches.")
    with tempfile.TemporaryDirectory() as folder:
        root = Path(folder)
        mapping = routing_map(["he=ivrit-turbo", "ar=large-v3", "en=small"])
        models = {name: WhisperModel(prepare_asr(root, name, args.allow_download), device="cpu",
                                     compute_type="int8", cpu_threads=2, local_files_only=True)
                  for name in sorted(set(mapping.values()))}
        clips = {locale.split("_")[0]: examples(root, locale, args.offset, 6) for locale in FILES}
        for gap in (600, 120):
            samples = list(cases(clips, gap))
            baseline = [(text, audio, None) for text, audio, _ in samples]
            report(f"gap_{gap}_small_split", score(models["small"], baseline, "split"))
            for mode in ("split", "rapid"):
                report(f"gap_{gap}_specialist_{mode}", evaluate(models, samples, mapping, mode))


if __name__ == "__main__":
    main()
