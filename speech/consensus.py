"""Second-pass cross-check of speech hypotheses. No changes to the source files."""
from __future__ import annotations

import argparse
from bisect import bisect_right
from collections import Counter
import json
from pathlib import Path
import re
import sys

from .core import Turn, UNKNOWN, attribute, spans
from .metrics import assignment
from .nemotron import Nemotron


def reconcile(primary, second):
    """Map anonymous secondary tracks to primary labels using solo coactivity only."""
    left = list(spans(Turn(a, b, s) for a, b, s in primary))
    right = list(spans(second))
    pairs = Counter()
    i = j = 0
    while i < len(left) and j < len(right):
        a, b, primary_ids = left[i]
        c, d, secondary_ids = right[j]
        overlap = min(b, d) - max(a, c)
        if (overlap > 0 and len(primary_ids) == len(secondary_ids) == 1
                and primary_ids[0] != UNKNOWN):
            pairs[primary_ids[0], secondary_ids[0]] += overlap
        if b <= d:
            i += 1
        if b >= d:
            j += 1
    aligned = assignment(pairs)
    # A fleeting match or assignment forced by other pairs is weak evidence.
    confirmed = {}
    for h, p in aligned.items():
        support = pairs[p, h]
        competitor = max((value for (pid, hid), value in pairs.items()
                          if (pid == p) != (hid == h)), default=0)
        if support >= 600 and support > competitor * 1.25:
            confirmed[h] = p
    return confirmed, right


class CrossCheck:
    """Frozen mapping across one session. Per-word lookup is O(log(turns) + overlaps)."""

    def __init__(self, primary, secondary):
        self.mapping, self.timeline = reconcile(primary, secondary)
        self.starts = [start for start, _, _ in self.timeline]

    def word(self, word):
        start, end = word["start_ms"], word["end_ms"]
        first = max(0, bisect_right(self.starts, start) - 1)
        last = bisect_right(self.starts, end)
        support = attribute(start, end, self.timeline[first:last], self.mapping)
        primary = word["speaker"]
        other = support["speaker"]
        if primary == UNKNOWN:
            status = "primary_uncertain"
        elif other == UNKNOWN:
            status = "secondary_uncertain"
        elif primary != other:
            status = "disagree"
        else:
            status = "agree"
        revised = dict(word, primary_speaker=primary, secondary_speaker=other,
                       secondary_attribution=support["attribution"], cross_check=status)
        if status != "agree":
            revised.update(speaker=UNKNOWN, review=True,
                           primary_attribution=word["attribution"], attribution="unconfirmed")
        return revised

    def row(self, row):
        if row.get("kind") != "asr" or row.get("verified") is not False:
            raise ValueError("Only unverified ASR hypotheses can be cross-checked")
        words = [self.word(w) for w in row["words"]]
        labels = {w["speaker"] for w in words}
        revised = dict(row, words=words, primary_speaker=row["speaker"],
                       cross_check="nemotron-3-diarization", verified=False)
        if not words or UNKNOWN in labels or labels != {row["speaker"]}:
            revised["speaker"] = UNKNOWN
            revised["review_reasons"] = sorted(set(row.get("review_reasons", [])) |
                                                {"speaker_cross_check"})
        # This is an alternative rendering of the same source interval. Preserve its ID.
        return revised


def main():
    from .__main__ import DEFAULT_CACHE

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("wav", type=Path, help="Same media clock as the transcript, mono WAV")
    parser.add_argument("--transcript", type=Path, required=True)
    parser.add_argument("--turns", type=Path, required=True)
    parser.add_argument("--session", required=True)
    parser.add_argument("--cli", type=Path, required=True, help="Installed nemo-speech binary")
    parser.add_argument("--cache", type=Path, default=DEFAULT_CACHE)
    parser.add_argument("--allow-download", action="store_true")
    parser.add_argument("--preset", choices=("v3-streaming", "v3-offline"), default="v3-offline")
    args = parser.parse_args()

    def records(path):
        with path.open(encoding="utf-8") as fp:
            for line in fp:
                row = json.loads(line)
                if row["session"] != args.session:
                    raise ValueError("Cross-check inputs must share a session")
                if row["speaker"] != UNKNOWN and not re.fullmatch("S0[0-9]{2}", row["speaker"]):
                    raise ValueError("Expected anonymous speaker labels")
                yield row

    primary = [(r["start_ms"], r["end_ms"], r["speaker"]) for r in records(args.turns)]
    if not primary:
        parser.error("No primary turns to compare")
    nemo = Nemotron(args.cli, args.cache, args.allow_download)
    turns = nemo.predict(args.wav, preset=args.preset, timeout=36000)
    check = CrossCheck(primary, turns)
    for row in records(args.transcript):
        print(json.dumps(check.row(row), ensure_ascii=False, allow_nan=False), file=sys.stdout)


if __name__ == "__main__":
    main()
