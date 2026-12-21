"""ASR-only diagnostic on the FLEURS development set, including scripted language switches."""
from __future__ import annotations

import argparse
from collections import Counter
import io
from itertools import permutations
from pathlib import Path
import tarfile
import tempfile
import time
import unicodedata

from .models import fetch, prepare_asr
from .versions import WHISPER
from .smoke import report

REVISION = "70bb2e84b976b7e960aa89f1c648e09c59f894dd"
FILES = {
    "he_il": ((217841, "f70b1179626241bc862587229cd36d717851a102"),
              (152912700, "3752e56b764bd0ed531afa805aa589cf4153d9585a3c034faafbf6c852663652")),
    "ar_eg": ((214607, "67ec227d225bb588648ffe6a7cbca9ad24a846d1"),
              (162715645, "22271b3500c0e952aedbf0a6d7d3b959a91e1f02612293dce761fe5c87b66117")),
    "en_us": ((213065, "4fca22b561c05159f76a7249d653c3e7677103cf"),
              (171250900, "2658fda72f199e12676ecac9415094667a4e14e149b146e568ea00b2a2f0954c")),
}


def tokens(text):
    cleaned = []
    for c in unicodedata.normalize("NFKC", text).casefold():
        if unicodedata.category(c).startswith("M"):
            continue
        cleaned.append(c if c.isalnum() else " ")
    return "".join(cleaned).split()


def edits(ref, hyp):
    prev = list(range(len(hyp) + 1))
    for i, a in enumerate(ref, 1):
        row = [i]
        for j, b in enumerate(hyp, 1):
            row.append(min(prev[j] + 1, row[-1] + 1, prev[j - 1] + (a != b)))
        prev = row
    return prev[-1]


def examples(tmp, language, offset, count):
    """Select by duration and TSV order only, never by recognition success."""
    from faster_whisper.audio import decode_audio

    tsv, archive = FILES[language]
    root = f"https://huggingface.co/datasets/google/fleurs/resolve/{REVISION}/data/{language}"
    table = fetch(tmp / "dev.tsv", f"{root}/dev.tsv", *tsv, True)
    rows = {}
    with table.open(encoding="utf8") as fp:
        for line in fp:
            index, filename, _, text, _, samples, _ = line.rstrip("\n").split("\t")
            if 56_000 <= int(samples) <= 104_000:
                rows.setdefault(index, (filename, text))
    selected = dict(list(rows.values())[offset:offset + count])
    if len(selected) != count:
        raise ValueError("Insufficient distinct phrases for this offset")
    path = fetch(tmp / "dev.tar.gz", f"{root}/audio/dev.tar.gz", *archive, True)
    clips = {}
    with tarfile.open(path, "r|gz") as tar:
        for item in tar:
            name = Path(item.name).name
            if name in selected and item.isfile() and 0 < item.size <= 4_000_000:
                signal = decode_audio(io.BytesIO(tar.extractfile(item).read()))
                clips[name] = (selected[name], signal)
                if len(clips) == len(selected):
                    break
    path.unlink()
    table.unlink()
    return [clips[name] for name in selected]


def ranges(audio, mode):
    if mode == "whole":
        return [(0, len(audio))]
    from faster_whisper.vad import get_speech_timestamps
    detected = get_speech_timestamps(audio, min_silence_duration_ms=550, speech_pad_ms=140)
    # Choose midpoint cuts without discarding the samples between them.
    edges = [0]
    for left, right in zip(detected, detected[1:]):
        cut = (left["end"] + right["start"]) // 2
        if min(cut - edges[-1], len(audio) - cut) >= 16000:
            edges.append(cut)
    return list(zip(edges, edges[1:] + [len(audio)]))


def score(model, samples, mode):
    total = Counter()
    start = time.perf_counter()
    for reference, audio, expected in samples:
        total["samples"] += len(audio)
        transcript = []
        for a, b in ranges(audio, mode):
            segments, meta = model.transcribe(audio[a:b], task="transcribe", multilingual=True,
                                              beam_size=1, vad_filter=True, temperature=0,
                                              word_timestamps=True, condition_on_previous_text=False,
                                              vad_parameters={"min_silence_duration_ms": 600})
            transcript.extend(s.text for s in segments)
            total["parts"] += 1
            if expected:
                total["language"] += int(meta.language == expected)
        ref = tokens(reference)
        hyp = tokens(" ".join(transcript))
        total["words"] += len(ref)
        total["word_errors"] += edits(ref, hyp)
        total["chars"] += len("".join(ref))
        total["char_errors"] += edits("".join(ref), "".join(hyp))
    result = dict(examples=len(samples), model_calls=total["parts"],
                  audio_seconds=total["samples"] / 16000,
                  inference_rtf=(time.perf_counter() - start) * 16000 / total["samples"],
                  words=total["words"], wer=total["word_errors"] / total["words"],
                  characters=total["chars"], cer=total["char_errors"] / total["chars"])
    if samples[0][2]:
        result["language_accuracy"] = total["language"] / len(samples)
    return result


def main():
    import numpy as np
    from faster_whisper import WhisperModel

    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--allow-download", action="store_true", required=True)
    p.add_argument("--model", choices=list(WHISPER), default="base")
    p.add_argument("--offset", type=int, default=0)
    args = p.parse_args()
    if args.offset < 0:
        p.error("--offset must be non-negative")
    print("Google FLEURS dev, Conneau et al., CC BY 4.0. Read speech, no speaker matching.")
    print("Development probe only. Three-language clips are scripted joins, not in-word switches.")
    print(f"asr_model: {args.model} / offset: {args.offset}")
    with tempfile.TemporaryDirectory() as folder:
        root = Path(folder)
        model = WhisperModel(prepare_asr(root, args.model, True), device="cpu",
                             compute_type="int8", cpu_threads=2, local_files_only=True)
        clips = {}
        for locale in FILES:
            code = locale.split("_")[0]
            clips[code] = examples(root, locale, args.offset, 6)
            cases = [(text, pcm, code) for text, pcm in clips[code]]
            report(f"{code}_single", score(model, cases, "whole"))
        mixed = []
        for i, order in enumerate(permutations(clips)):
            parts = [clips[code][i] for code in order]
            gap = np.zeros(9600, dtype=np.float32)
            audio = np.concatenate([parts[0][1], gap, parts[1][1], gap, parts[2][1]])
            mixed.append((" ".join(text for text, _ in parts), audio, None))
        report("mixed_single_pass", score(model, mixed, "whole"))
        report("mixed_vad_split", score(model, mixed, "split"))


if __name__ == "__main__":
    main()
