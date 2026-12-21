"""Independent neural speech and diarization passes over bounded PCM blocks."""
from __future__ import annotations

from pathlib import Path

from .core import Registry, Turn, UNKNOWN, solo_ranges, spans, window_rows
from .models import prepare, prepare_asr
from .versions import WHISPER
from .language import annotate, ranges
from .embeddings import encoder, extract, fetch_encoder, fuse, profile_key

RATE = 16000
FORMATS = {".aac": "aac", ".wav": "wav", ".flac": "flac", ".mp3": "mp3",
           ".m4a": "mov", ".mp4": "mov", ".ogg": "ogg", ".opus": "ogg",
           ".webm": "matroska"}


def windows(path, seconds=24):
    """Decode progressively. Prefer a low-energy cut near the end of each window."""
    path = Path(path)
    kind = FORMATS.get(path.suffix.lower())
    if not kind or not path.is_file():
        raise ValueError("Expected a local audio file with a supported extension")
    # An open file object and a fixed demuxer keep playlist inputs out.
    with path.open("rb") as stream:
        yield from decode(stream, kind, seconds)


def decode(stream, kind, seconds, timeline=None):
    import av
    import numpy as np

    if not 10 <= seconds <= 30:
        raise ValueError("Use a 10 to 30 second window.")
    edges = iter(ms * 16 for ms in timeline.cuts) if timeline else iter(())
    edge_at = next(edges, None)
    with av.open(stream, format=kind, options={"protocol_whitelist": "file"}) as media:
        resampler = av.AudioResampler(format="fltp", layout="mono", rate=RATE)
        size = seconds * RATE
        buf = np.empty(size, dtype=np.float32)
        used = 0
        elapsed = 0

        def resampled():
            for frame in media.decode(audio=0):
                frame.pts = None
                yield from resampler.resample(frame)
            yield from resampler.resample(None)

        for frame in resampled():
            block = frame.to_ndarray().reshape(-1)
            while len(block):
                limit = size if edge_at is None else min(size, edge_at - elapsed)
                count = min(limit - used, len(block))
                buf[used:used + count] = block[:count]
                block = block[count:]
                used += count
                if elapsed + used == edge_at:
                    yield elapsed // 16, buf[:used].copy()
                    elapsed, used = edge_at, 0
                    edge_at = next(edges, None)
                elif used == size:
                    # Search two seconds of 80 ms bins. Never pad or duplicate samples.
                    edge = buf[-2 * RATE:].reshape(25, -1)
                    energy = np.mean(edge * edge, axis=1)
                    quietest = len(edge) - 1 - int(np.argmin(energy[::-1]))
                    cut = size - 2 * RATE + quietest * 1280 + 640
                    yield elapsed // 16, buf[:cut].copy()
                    elapsed += cut
                    used = size - cut
                    buf[:used] = buf[cut:]
        if timeline and abs((elapsed + used) // 16 - timeline.duration) > 1:
            raise ValueError("Decoded duration differs from timeline")
        if used:
            yield elapsed // 16, buf[:used].copy()


class Worker:
    """Create once, then reuse with one Registry per session."""

    def __init__(self, cache, *, model="small", language=None, device="cpu",
                 allow_download=False, cluster_threshold=.5, threads=2, beam=3,
                 language_mode="whole", expected=(), min_language_score=.65, mode="combined",
                 routes=None, short_voice_guard=False, speaker_model="wespeaker"):
        if routes and (mode == "diarization-only" or language):
            raise ValueError("Language routing requires automatic transcription")
        if short_voice_guard and mode == "asr-only":
            raise ValueError("Short-voice review requires speaker processing")
        if model == "ivrit-turbo" and mode != "diarization-only" and language != "he":
            raise ValueError("The Hebrew specialist requires --language he")
        self.speaker_model = speaker_model
        self.profile_key = profile_key(speaker_model)
        primary, *secondary = speaker_model.split("+")
        segment, embed, whisper = prepare(cache, model, allow_download, mode=mode,
                                          speaker_model=primary)
        self.mode = mode
        self.routes = routes or {}
        self.short_voice_guard = short_voice_guard
        self.asr = None
        if whisper:
            from faster_whisper import WhisperModel
            settings = dict(device=device, local_files_only=True,
                            compute_type="int8" if device == "cpu" else "float16",
                            cpu_threads=threads)
            self.asr = WhisperModel(whisper, **settings)
            self.decoders = {model: self.asr}
            for name in sorted(set(self.routes.values()) - {model}):
                if name == "ivrit-turbo" and any(k != "he" and v == name
                                                 for k, v in self.routes.items()):
                    raise ValueError("The Hebrew specialist accepts Hebrew only")
                path = prepare_asr(cache, name, allow_download)
                self.decoders[name] = WhisperModel(path, **settings)
        self.language, self.model, self.beam = language, model, beam
        self.language_mode, self.expected = language_mode, expected
        self.min_language_score = min_language_score
        if mode == "asr-only":
            return
        import sherpa_onnx as sherpa
        extractor = sherpa.SpeakerEmbeddingExtractorConfig(model=embed, num_threads=threads)
        config = sherpa.OfflineSpeakerDiarizationConfig(
            segmentation=sherpa.OfflineSpeakerSegmentationModelConfig(
                pyannote=sherpa.OfflineSpeakerSegmentationPyannoteModelConfig(model=segment),
                num_threads=threads),
            embedding=extractor,
            clustering=sherpa.FastClusteringConfig(num_clusters=-1, threshold=cluster_threshold),
            min_duration_on=.18, min_duration_off=.12)
        if not config.validate():
            raise ValueError("Invalid diarization configuration")
        self.config = config
        self.diarizer = sherpa.OfflineSpeakerDiarization(config)
        self.extractor = sherpa.SpeakerEmbeddingExtractor(extractor)
        self.extractors = [self.extractor] + [
            encoder(fetch_encoder(cache, name, allow_download), threads) for name in secondary]
        if self.diarizer.sample_rate != RATE:
            raise ValueError("Unexpected diarizer sample rate")

    def set_threshold(self, threshold):
        self.config.clustering.threshold = threshold
        self.diarizer.set_config(self.config)

    def vector(self, signal):
        vectors = [extract(model, signal) for model in self.extractors]
        return vectors[0] if len(vectors) == 1 else fuse(vectors)

    def observe(self, audio):
        import numpy as np

        ms = max(1, len(audio) // 16)
        turns = []
        if ms >= 160 and np.any(audio):
            for t in self.diarizer.process(audio).sort_by_start_time():
                a, b = max(0, round(t.start * 1000)), min(ms, round(t.end * 1000))
                if a < b:
                    turns.append(Turn(a, b, t.speaker))
        timeline = list(spans(turns))
        observations = {}
        for track, ranges in solo_ranges(timeline).items():
            # Prioritize uninterrupted stretches, and keep the second pass bounded.
            ranges.sort(key=lambda ab: ab[0] - ab[1])
            clean = np.concatenate([audio[a * 16:b * 16] for a, b in ranges])[:8 * RATE]
            if len(clean) < 650 * 16:
                continue
            vector = self.vector(clean)
            if vector is not None:
                observations[track] = (vector, len(clean) // 16)
        return turns, timeline, observations

    def block(self, audio, session, offset_ms, registry, *, probe=None,
              separator=None, alternatives=None):
        if self.mode != "combined" and (probe is not None or separator is not None):
            raise ValueError("Secondary models require combined mode")
        if len(audio) < 160 * 16 or not audio.any():
            return [], []
        turns, timeline, observations = (self.observe(audio) if self.mode != "asr-only"
                                         else ([], [], {}))
        revision = probe(self, audio, registry, turns) if probe else None
        if revision is None:
            labels = registry.assign(observations) if observations else {}
        else:
            turns, timeline, labels = revision
        intervals = [dict(session=session, start_ms=t.start_ms + offset_ms,
                          end_ms=t.end_ms + offset_ms, window_ms=offset_ms,
                          track=t.track, speaker=labels.get(t.track, UNKNOWN)) for t in turns]
        if self.short_voice_guard:
            from .short_voice import apply, inspect, review_intervals
            cues = inspect(self, audio, timeline, observations, labels, independent=True)
            guarded = apply(timeline, cues, .30)
            intervals = review_intervals(timeline, guarded, labels, session, offset_ms)
            timeline = guarded
        for interval in intervals:
            interval["speaker_model"] = self.speaker_model
        if self.mode == "diarization-only":
            return [], intervals
        if separator is not None:
            from .overlap import candidates
            if alternatives is None:
                raise ValueError("Separated hypotheses require a distinct output")
            alternatives.extend(candidates(self, separator, audio, session, offset_ms,
                                           timeline, labels, observations))
        rows = []
        if self.routes:
            from .routing import dispatch
            parts = dispatch(audio, self.asr, self.model, self.routes, mode=self.language_mode,
                             floor=max(.75, self.min_language_score))
        else:
            parts = ((a, b, None) for a, b in ranges(audio, self.language_mode))
        for a, b, decision in parts:
            requested = decision.requested if decision else self.language
            model = decision.model if decision else self.model
            segments, info = self.decoders[model].transcribe(
                audio[a:b], task="transcribe", language=requested, multilingual=not requested,
                beam_size=self.beam, word_timestamps=True, condition_on_previous_text=False,
                vad_filter=True, vad_parameters={"min_silence_duration_ms": 600},
                **({"temperature": 0} if decision else {}))
            # Decode each portion independently while keeping one diarization timeline.
            local = [(left - a // 16, right - a // 16, tracks)
                     for left, right, tracks in timeline if right > a // 16 and left < b // 16]
            for row in window_rows(session, offset_ms + a // 16, (b - a) // 16, segments,
                                   local, labels, f"faster-whisper-{model}", info.language):
                annotate(row, decision if decision and requested else info,
                         forced=self.language, expected=self.expected,
                         min_probability=self.min_language_score)
                if decision:
                    row["routing"] = dict(detector=self.model, revision=WHISPER[self.model][0],
                                          code=decision.language, score=decision.language_probability,
                                          reason=decision.reason)
                    if requested:
                        row.update(language_source="router", language_requested=requested)
                if self.short_voice_guard:
                    from .short_voice import flag
                    flag(row, intervals)
                row["asr_revision"] = WHISPER[model][0]
                row["mode"] = self.mode
                if self.mode != "asr-only":
                    row["speaker_model"] = self.speaker_model
                rows.append(row)
        return rows, intervals

    def transcribe(self, path, session, *, offset_ms=0, registry=None, seconds=24):
        registry = registry or Registry()
        for relative_ms, audio in windows(path, seconds):
            rows, turns = self.block(audio, session, relative_ms + offset_ms, registry)
            yield from turns if self.mode == "diarization-only" else rows
