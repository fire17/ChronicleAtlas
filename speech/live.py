"""Offline, opt-in streaming speaker hypotheses from signed mono 16 kHz PCM on stdin."""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

from .core import Turn, spans
from .embeddings import encoder, extract, profile_key
from .live_slots import LiveSlots
from .models import SEG_HASH, prepare_speakers
from .pulse import Segmenter
from .revisit import reconcile


class Voice:
    def __init__(self, model, threads):
        self.net = encoder(model, threads)

    def vector(self, pcm):
        return extract(self.net, pcm)


def read_blocks(source, samples):
    """A short pipe read does not mark a block boundary. Reject partial PCM samples."""
    target = samples*2
    while True:
        raw = bytearray()
        while len(raw) < target:
            data = source.read(target-len(raw))
            if not data:
                break
            raw.extend(data)
        if not raw:
            return
        if len(raw)%2:
            raise ValueError("Truncated signed 16-bit PCM sample")
        yield raw
        if len(raw) < target:
            return


def intervals(rows):
    """Expose simultaneous anonymous tracks without converting them to a head count."""
    turns = [Turn(a, b, i) for i, (a, b, _) in enumerate(rows)]
    for a, b, active in spans(turns):
        yield dict(start_ms=a, end_ms=b, speakers=[rows[i][2] for i in active],
                   overlap=len(active)>1)


def records(engine, blocks, session, *, review=True, final_only=False):
    """Emit immutable block revisions. At EOF finalize the last pending block."""
    previous = None

    def event(start, n, turns, revision, final, changed=False):
        return dict(schema="chronicle.activity.v1", kind="voice_activity", session=session,
                    id=f"{session}:activity:{start}", revision=revision, final=final,
                    changed=changed, verified=False, start_sample=start, samples=n,
                    start_ms=start//16, end_ms=(start+n)//16,
                    intervals=list(intervals(turns)))

    position = 0
    for pcm in blocks:
        current = engine.push(pcm)
        if previous is not None:
            start, length, original = previous
            revised = reconcile(original, engine.previous_evidence, withhold_conflicts=True)
            yield event(start, length, revised, 1, True, original != revised)
        if not review or not final_only:
            yield event(position, len(pcm), current, 0, not review)
        if review:
            previous = (position, len(pcm), current)
        position += len(pcm)
    if previous is not None:
        yield event(*previous, 1, True)


def main():
    import numpy as np
    from .__main__ import DEFAULT_CACHE

    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--session", required=True, help="New anonymous session ID per stream")
    p.add_argument("--cache", type=Path, default=DEFAULT_CACHE)
    p.add_argument("--mode", choices=("review2", "rolling4"), default="review2")
    p.add_argument("--speaker-model", choices=("campplus", "wespeaker"), default="campplus")
    p.add_argument("--threads", type=int, default=1, choices=range(1, 9))
    p.add_argument("--final-only", action="store_true", help="Skip provisional updates")
    args = p.parse_args()
    if not re.fullmatch(r"[a-zA-Z0-9_-]{1,128}", args.session):
        p.error("Use a short anonymous session ID with only letters, digits, '_' or '-'")
    try:
        segment, speaker = prepare_speakers(args.cache, False, speaker_model=args.speaker_model)
        review = args.mode == "review2"
        engine = LiveSlots(Segmenter(segment, threads=args.threads), Voice(speaker, args.threads),
                           block_ms=2000 if review else 4000,
                           calibrated=not review and args.speaker_model == "campplus")
        blocks = (np.frombuffer(raw, dtype="<i2").astype("float32")/32768.
                  for raw in read_blocks(sys.stdin.buffer, engine.block))
        for row in records(engine, blocks, args.session, review=review, final_only=args.final_only):
            row.update(mode=args.mode, speaker_model=args.speaker_model,
                       speaker_sha256=profile_key(args.speaker_model), segment_archive_sha256=SEG_HASH)
            print(json.dumps(row, allow_nan=False), flush=True)
    except (OSError, ValueError) as err:
        p.error(str(err))


if __name__ == "__main__":
    main()
