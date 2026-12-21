"""Read a local recording and write one attributed ASR hypothesis per JSON line."""
from __future__ import annotations

import argparse
import json
import os
import re
import sys
import tempfile
from contextlib import nullcontext
from pathlib import Path

from .adapter import Worker, decode, FORMATS
from .timeline import source
from zipfile import BadZipFile
from .core import Registry
from .models import EMBED_HASH, MODES, prepare
from .versions import WHISPER

DEFAULT_CACHE = Path(os.environ.get("XDG_CACHE_HOME", "~/.cache")) / "chronicle-atlas"


def parser():
    p = argparse.ArgumentParser(description=__doc__)
    sub = p.add_subparsers(dest="command", required=True)
    fetch = sub.add_parser("fetch", help="Download and verify models without reading audio")
    fetch.add_argument("--with-separation", action="store_true",
                       help="Also download a two-voice separator for optional review")
    run = sub.add_parser("transcribe", help="Transcribe a local recording")
    for cmd in (fetch, run):
        cmd.add_argument("--mode", choices=MODES, default="combined",
                         help="Load only requested speech components")
        cmd.add_argument("--model", choices=list(WHISPER), default="small")
        cmd.add_argument("--cache", type=Path, default=DEFAULT_CACHE)
    run.add_argument("input", type=Path)
    run.add_argument("--timeline", type=Path, help="Android timeline.json accompanying an extracted AAC")
    run.add_argument("--session", help="Required except for Chronicle-<session>.aac exports")
    run.add_argument("--offset-ms", type=int, default=0, help="Media time of first sample")
    run.add_argument("--state", type=Path, help="Opt in to persistent voice embeddings and cursor")
    run.add_argument("--turns", type=Path, help="Save speech intervals to a NEW file")
    run.add_argument("--overlap-candidates", type=Path,
                     help="Opt in to two-voice reconstruction. Write candidates to a NEW sidecar")
    run.add_argument("--allow-download", action="store_true", help="Allow fetching missing models")
    run.add_argument("--language", help="Force a language, e.g. he, ar or en. Default is auto.")
    run.add_argument("--language-mode", choices=("whole", "split"), default="whole",
                     help="Split language detection at pauses within each analysis block")
    run.add_argument("--expected-languages", help="Flag unexpected languages, e.g. he,ar,en")
    run.add_argument("--min-language-score", type=float, default=.65,
                     help="Below this model score, mark the language unknown")
    run.add_argument("--window", type=int, default=24, choices=range(10, 31), metavar="10..30")
    run.add_argument("--device", choices=("cpu", "cuda"), default="cpu")
    run.add_argument("--threads", type=int, default=2)
    run.add_argument("--beam", type=int, default=3)
    run.add_argument("--cluster-threshold", type=float, default=.5)
    return p


def load(path, session, mode="combined"):
    if path is None or not path.exists():
        return Registry(), None
    state = json.loads(path.read_text(encoding="utf8"))
    if (state["session"], state["embed"]) != (session, EMBED_HASH):
        raise ValueError("State belongs to a different session or embedding model")
    if state.get("mode", "combined") != mode:
        raise ValueError("Use a different checkpoint for a different speech mode")
    return Registry(state["profiles"]), state["next_ms"]


def checkpoint(path, session, registry, next_ms, mode="combined"):
    with tempfile.NamedTemporaryFile(mode="w", dir=path.parent, delete=False) as stream:
        temp = Path(stream.name)
        try:
            json.dump(dict(session=session, embed=EMBED_HASH, profiles=registry.profiles,
                           next_ms=next_ms, mode=mode), stream, allow_nan=False)
            stream.flush()
            os.fsync(stream.fileno())
        except BaseException:
            temp.unlink(missing_ok=True)
            raise
    try:
        os.replace(temp, path)
    finally:
        temp.unlink(missing_ok=True)


def private_sink(path):
    return (open(path, "x", encoding="utf8", opener=lambda name, flags: os.open(name, flags, 0o600))
            if path else nullcontext())


def run(args):
    if args.command == "fetch":
        if args.with_separation and args.mode != "combined":
            raise ValueError("Separation requires combined mode")
        prepare(args.cache, args.model, True, mode=args.mode)
        if args.with_separation:
            from .overlap import Separator
            Separator(args.cache, allow_download=True)
        return
    if args.mode != "combined" and (args.turns or args.overlap_candidates):
        raise ValueError("Sidecars require combined mode. Diarization-only emits turns on stdout")
    if args.state and args.mode == "asr-only":
        raise ValueError("ASR-only mode does not load or save speaker state")
    files = [item.resolve() for item in (args.input, args.timeline, args.state, args.turns,
                                            args.overlap_candidates) if item]
    if len(files) != len(set(files)):
        raise ValueError("Input, state, timeline and sidecar paths must differ")
    with source(args.input, args.timeline) as (stream, timeline):
        transcribe(args, stream, timeline)


def transcribe(args, stream, timeline):
    kind = "aac" if timeline else FORMATS.get(args.input.suffix.lower())
    if not kind:
        raise ValueError("Unsupported input format")
    if timeline and (args.offset_ms or (args.session and args.session != timeline.session)):
        raise ValueError("Do not override the archive session or media origin")
    session = timeline.session if timeline else args.session or args.input.stem.removeprefix("Chronicle-")
    if not timeline and not args.session and not args.input.stem.startswith("Chronicle-"):
        raise ValueError("Pass --session for non-Atlas audio")
    if not re.fullmatch(r"[a-zA-Z0-9_-]{1,128}", session):
        raise ValueError("Use a short session ID with only letters, digits, '_' or '-'")
    if (args.offset_ms < 0 or args.threads < 1 or not 1 <= args.beam <= 16 or
            not 0 < args.cluster_threshold < 2 or not args.input.is_file()):
        raise ValueError("Check input file, offset, thread count, beam and cluster threshold")
    if not 0 <= args.min_language_score <= 1:
        raise ValueError("Language threshold must be between 0 and 1")
    expected = [part.strip().lower() for part in (args.expected_languages or "").split(",") if part]
    if args.language and expected and args.language not in expected:
        raise ValueError("Forced language must be one of the expected languages")
    registry, next_ms = load(args.state, session, args.mode)
    model = Worker(args.cache, model=args.model, language=args.language, device=args.device,
                   allow_download=args.allow_download, cluster_threshold=args.cluster_threshold,
                   threads=args.threads, beam=args.beam, language_mode=args.language_mode,
                   expected=expected, min_language_score=args.min_language_score, mode=args.mode)
    separator = None
    if args.overlap_candidates:
        from .overlap import Separator
        separator = Separator(args.cache, allow_download=args.allow_download, threads=args.threads)
    with private_sink(args.turns) as turns, private_sink(args.overlap_candidates) as overlap:
        for relative, audio in decode(stream, kind, args.window, timeline):
            start = args.offset_ms + relative
            end = start + len(audio) // 16
            if next_ms is not None and start < next_ms:
                if end <= next_ms:
                    continue
                raise ValueError("Checkpoint falls inside a window. Use the original audio and settings")
            alternatives = []
            rows, intervals = model.block(audio, session, start, registry, separator=separator,
                                          alternatives=alternatives)
            if timeline:
                for item in rows + intervals + alternatives:
                    timeline.stamp(item)
            if overlap:
                for candidate in alternatives:
                    print(json.dumps(candidate, ensure_ascii=False, allow_nan=False), file=overlap)
                overlap.flush()
            if turns:
                for turn in intervals:
                    print(json.dumps(turn), file=turns)
                turns.flush()
            for row in (intervals if args.mode == "diarization-only" else rows):
                print(json.dumps(row, ensure_ascii=False, allow_nan=False))
            sys.stdout.flush()
            if args.state:
                checkpoint(args.state, session, registry, end, args.mode)


if __name__ == "__main__":
    p = parser()
    try:
        run(p.parse_args())
    except (ValueError, OSError, BadZipFile) as err:
        p.error(str(err))
