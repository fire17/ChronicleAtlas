"""Research wrapper for the caller-provided, trusted NeMo-Speech.cpp v0.3.1 C ABI.

The upstream public contract lives in include/nemo_speech/diar.h. Use one open native
stream per recording. Reading final segments processes the current session history.
"""
from __future__ import annotations

from contextlib import contextmanager
import ctypes as ct
from pathlib import Path

Handle = ct.c_void_p
Samples = ct.POINTER(ct.c_float)


class Config(ct.Structure):
    _fields_ = [
        ("size", ct.c_size_t), ("path", ct.c_char_p), ("gpu", ct.c_int32),
        ("preset", ct.c_char_p), ("chunk", ct.c_int32), ("right", ct.c_int32),
        ("left", ct.c_int32), ("fifo", ct.c_int32), ("cache", ct.c_int32),
        ("update", ct.c_int32),
    ]


class Segment(ct.Structure):
    _fields_ = [("start", ct.c_double), ("end", ct.c_double), ("speaker", ct.c_int32)]


class Segmentation(ct.Structure):
    _fields_ = [
        ("size", ct.c_size_t), ("onset", ct.c_float), ("offset", ct.c_float),
        ("pad_start", ct.c_double), ("pad_end", ct.c_double),
        ("min_gap", ct.c_double), ("min_duration", ct.c_double),
    ]


def thresholds(lower_by):
    """v0.3.1 defaults. Keep the hysteresis width and all duration settings fixed."""
    if not 0 <= lower_by <= .5:
        raise ValueError("Invalid segmentation threshold shift")
    return Segmentation(ct.sizeof(Segmentation), .641-lower_by, .561-lower_by, 0, 0, 0, 0)


def require(status):
    if status != 0:
        raise RuntimeError(f"Native diarization failed with status {status}")


class Library:
    def __init__(self, path):
        self.lib = ct.CDLL(str(Path(path).resolve(strict=True)))

        def bind(name, arguments, result=ct.c_int):
            fn = getattr(self.lib, "nemo_speech_diar_"+name)
            fn.argtypes = arguments
            fn.restype = result
            setattr(self, name, fn)

        bind("create", [ct.POINTER(Config), ct.POINTER(Handle)])
        bind("destroy", [Handle], None)
        bind("num_speakers", [Handle], ct.c_int32)
        bind("seconds_per_frame", [Handle], ct.c_double)
        bind("stream_open", [Handle, ct.POINTER(Handle)])
        bind("stream_close", [Handle], None)
        bind("stream_push_f32", [Handle, Samples, ct.c_size_t, ct.c_int32])
        bind("stream_finish", [Handle])
        bind("frame_count", [Handle], ct.c_int64)
        bind("frame_probs_start", [Handle], ct.c_int64)
        bind("frame_probs", [Handle, Samples, ct.c_size_t])
        bind("segments", [Handle, Handle, ct.POINTER(Segment), ct.c_size_t,
                          ct.POINTER(ct.c_size_t)])

    @contextmanager
    def model(self, path, chunk_frames=0, *, right_frames=0, cache_frames=0):
        # Negative left context and zero other optional values keep this preset's defaults.
        if not isinstance(chunk_frames, int) or not 0 <= chunk_frames <= 264:
            raise ValueError("Use up to 264 frames per center chunk or 0 for the preset")
        if (not isinstance(right_frames, int) or not 0 <= right_frames <= 40
                or not isinstance(cache_frames, int) or (cache_frames != 0 and not 64 <= cache_frames <= 264)):
            raise ValueError("Invalid lookahead or cache size")
        model = Handle()
        config = Config(ct.sizeof(Config), bytes(Path(path).resolve(strict=True)), -1,
                        b"v3-offline", chunk_frames, right_frames, -1, 0, cache_frames, 0)
        require(self.create(ct.byref(config), ct.byref(model)))
        try:
            if self.num_speakers(model) != 8 or abs(self.seconds_per_frame(model)-.01) > 1e-7:
                raise ValueError("Expected the V3 eight-speaker, 10 ms model")
            yield model
        finally:
            self.destroy(model)

    @contextmanager
    def session(self, model):
        stream = Handle()
        require(self.stream_open(model, ct.byref(stream)))
        try:
            yield stream
        finally:
            self.stream_close(stream)

    def feed(self, stream, pcm):
        import numpy as np
        if (pcm.ndim != 1 or pcm.dtype != np.float32 or not pcm.flags.c_contiguous
                or not len(pcm) or not np.isfinite(pcm).all()):
            raise ValueError("Expected contiguous finite float32 mono PCM")
        require(self.stream_push_f32(stream, pcm.ctypes.data_as(Samples), len(pcm), 16000))
        return self.frame_count(stream)

    def finish(self, stream):
        require(self.stream_finish(stream))
        return self.frame_count(stream)

    def posterior(self, stream):
        """Full score copy for short benchmark epochs without compaction."""
        import numpy as np
        count = self.frame_count(stream)
        if self.frame_probs_start(stream) != 0 or not 0 < count <= 60100:
            raise ValueError("Use a fresh bounded epoch for posterior inspection")
        result = np.empty((count, 8), dtype=np.float32)
        require(self.frame_probs(stream, result.ctypes.data_as(Samples), result.size))
        if not np.isfinite(result).all() or result.min() < 0 or result.max() > 1:
            raise ValueError("Invalid native posteriors")
        return result

    def intervals(self, stream, *, lower_by=0.):
        cfg = ct.byref(thresholds(lower_by)) if lower_by else None
        count = ct.c_size_t()
        require(self.segments(stream, cfg, None, 0, ct.byref(count)))
        result = (Segment*count.value)()
        require(self.segments(stream, cfg, result, len(result), ct.byref(count)))
        if count.value != len(result):
            raise ValueError("Unexpected native interval count")
        rows = []
        for turn in result:
            a, b = round(turn.start*1000), round(turn.end*1000)
            if not 1 <= turn.speaker <= 8 or a < 0 or b <= a:
                raise ValueError("Malformed native interval")
            rows.append((a, b, f"S{turn.speaker:03d}"))
        return rows
