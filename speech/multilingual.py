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

from .language import ranges, flags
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


def examples(tmp, language, offset, count, *, longer=False):
    """Select by duration and TSV order only, never by recognition success."""
    from faster_whisper.audio import decode_audio

    tsv, archive = FILES[language]
    root = f"https://huggingface.co/datasets/google/fleurs/resolve/{REVISION}/data/{language}"
    table = fetch(tmp / "dev.tsv", f"{root}/dev.tsv", *tsv, True)
    rows = {}
    extended = {}
    with table.open(encoding="utf8") as fp:
        for line in fp:
            index, filename, _, text, _, samples, _ = line.rstrip("\n").split("\t")
            if 56_000 <= int(samples) <= 104_000:
                rows.setdefault(index, (filename, text))
            elif 104_000 < int(samples) <= 144_000:
                extended.setdefault(index, (filename, text))
    if longer:
        # Prevent a sentence read by another reader entering both duration bands.
        rows = {i: entry for i, entry in extended.items() if i not in rows}
    selected = dict(list(rows.values())[offset:offset + count])
    if len(selected) != count:
        raise ValueError(f"{language} has {len(rows)} distinct phrases in this duration band")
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


def score(model, samples, mode, forced=None):
    total = Counter()
    start = time.perf_counter()
    for reference, audio, expected in samples:
        total["samples"] += len(audio)
        transcript = []
        for a, b in ranges(audio, mode):
            segments, meta = model.transcribe(audio[a:b], task="transcribe", language=forced,
                                              multilingual=not forced,
                                              beam_size=1, vad_filter=True, temperature=0,
                                              word_timestamps=True, condition_on_previous_text=False,
                                              vad_parameters={"min_silence_duration_ms": 600})
            output = [s.text for s in segments]
            transcript.extend(output)
            label = flags(" ".join(output), meta, forced=forced)["language_hint"] if output else "unknown"
            total["parts"] += 1
            if expected:
                total["language"] += int(meta.language == expected)
                total["known"] += int(label != "unknown")
                total["wrong_known"] += int(label not in ("unknown", expected))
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
    if samples[0][2] and not forced:
        result["language_accuracy"] = total["language"] / len(samples)
        result["assigned_language_count"] = total["known"]
        result["wrong_assigned_language_count"] = total["wrong_known"]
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
        hebrew_only = args.model == "ivrit-turbo"
        for locale in (("he_il",) if hebrew_only else FILES):
            code = locale.split("_")[0]
            clips[code] = examples(root, locale, args.offset, 6)
            cases = [(text, pcm, code) for text, pcm in clips[code]]
            if not hebrew_only:
                report(f"{code}_single", score(model, cases, "whole"))
            if code == "he" and (args.offset > 0 or hebrew_only):
                report("he_forced", score(model, cases, "whole", forced="he"))
        if hebrew_only:
            return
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
