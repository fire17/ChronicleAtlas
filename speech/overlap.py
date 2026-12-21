"""Optional short-window two-voice source separation for review, never a verified quote."""
from __future__ import annotations

from pathlib import Path

from .core import UNKNOWN, cosine, unit
from .models import fetch

REVISION = "291614c7539242b840e9662f18f8b2d551255461"
NAME = "mossformer2_ss_16k.onnx"
URL = f"https://huggingface.co/iazShadow/mossformer2-ss-16k-onnx/resolve/{REVISION}/{NAME}"
DIGEST = "4eee2e8b4bbff1f2af598755a9743b177f5852743abf3b7c0e807948df59e7ff"


class Separator:
    def __init__(self, cache, *, allow_download=False, threads=2):
        import onnxruntime as ort

        path = fetch(Path(cache).expanduser() / NAME, URL, 228294331, DIGEST, allow_download)
        opts = ort.SessionOptions()
        opts.intra_op_num_threads = threads
        opts.inter_op_num_threads = 1
        self.session = ort.InferenceSession(str(path), sess_options=opts,
                                            providers=["CPUExecutionProvider"])

    def separate(self, audio):
        import numpy as np

        n = len(audio)
        if not 8000 <= n <= 160000 or audio.ndim != 1 or not np.isfinite(audio).all():
            raise ValueError("Expected 0.5–10 seconds of finite mono PCM at 16 kHz")
        # The dynamic ONNX export requires k * 2048 + 8 samples.
        mixture = np.zeros((1, ((n - 8 + 2047) // 2048) * 2048 + 8), dtype="float32")
        mixture[0, :n] = audio
        streams = self.session.run(["sources"], {"mix": mixture})[0][0, :, :n]
        if streams.shape != (2, n) or not np.isfinite(streams).all():
            raise ValueError("Invalid source separation result")
        return streams


def assignments(prototypes, observations):
    """Do not trust the arbitrary order of a separation model's two outputs."""
    if (len(prototypes) != 2 or UNKNOWN in prototypes or len(observations) != 2 or
            any(v is None for v in observations)):
        return [UNKNOWN, UNKNOWN]
    labels = []
    for v in observations:
        scores = sorted(((cosine(unit(v), unit(p)), s) for s, p in prototypes.items()),
                        reverse=True)
        if scores[0][0] < .50 or scores[0][0] - scores[1][0] < .12:
            return [UNKNOWN, UNKNOWN]
        labels.append(scores[0][1])
    return labels if len(set(labels)) == 2 else [UNKNOWN, UNKNOWN]


def usable(channels):
    import numpy as np
    energy = np.mean(channels**2, axis=1)
    return min(energy) >= max(1e-9, .015 * max(energy))


def decode_voice(worker, signal):
    """Return independent ASR words without introducing primary transcript rows."""
    segments, _ = worker.asr.transcribe(
        signal, task="transcribe", language=worker.language, multilingual=not worker.language,
        beam_size=worker.beam, word_timestamps=True, temperature=0, vad_filter=True,
        condition_on_previous_text=False)
    return list(segments)


def targets(timeline):
    for a, b, active in timeline:
        if len(active) != 2 or b - a < 500:
            continue
        # Keep each request small and independent. Never join anonymous source
        # channel numbers between windows without new embedding evidence.
        while b - a > 8000:
            cut = min(a + 8000, b - 500)
            yield a, cut, active
            a = cut
        yield a, b, active


def candidates(worker, separator, audio, session, offset, timeline, labels, observations):
    from .probes import embedding

    for a, b, active in targets(timeline):
        left = max(0, a - 600)
        right = min(len(audio) // 16, b + 600)
        channels = separator.separate(audio[left * 16:right * 16])
        core = channels[:, (a-left) * 16:(b-left) * 16]
        if not usable(core):
            continue
        ids = {labels[t]: observations[t][0] for t in active
               if t in labels and labels[t] != UNKNOWN and observations[t][1] >= 1200}
        speakers = [UNKNOWN, UNKNOWN]
        if len(ids) == 2 and b - a >= 1200:
            speakers = assignments(ids, [embedding(worker, signal) for signal in core])
        for channel, signal in enumerate(channels):
            for n, segment in enumerate(decode_voice(worker, signal)):
                words = []
                for token in segment.words or ():
                    start = max(left, min(right, left + round(1000 * token.start)))
                    end = max(start, min(right, left + round(1000 * token.end)))
                    if a <= (start + end) // 2 < b and end > start:
                        words.append(dict(start_ms=offset + start, end_ms=offset + end,
                                          text=token.word, probability=float(token.probability),
                                          speaker=speakers[channel], attribution="separation_candidate"))
                if words:
                    yield dict(id=f"{session}:overlap:{offset+a}:{channel}:{n}", session=session,
                               start_ms=words[0]["start_ms"], end_ms=words[-1]["end_ms"],
                               target_start_ms=offset + a, target_end_ms=offset + b,
                               context_start_ms=offset + left, context_end_ms=offset + right,
                               kind="overlap_candidate", verified=False, requires_review=True,
                               model=f"mossformer2-ss-16k+faster-whisper-{worker.model}",
                               speaker=speakers[channel], channel=channel, words=words,
                               text="".join(w["text"] for w in words))
