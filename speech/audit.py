"""Compare timed ASR evidence without replacing or verifying either decoder's words."""
from __future__ import annotations

import argparse
from dataclasses import dataclass
from itertools import groupby
import json
import math
from pathlib import Path
import sys

from .multilingual import tokens

TOLERANCE = 650
MAX_WORDS = 1200


@dataclass
class Token:
    row: dict
    index: int
    key: tuple[str, ...]
    mid: int

    @property
    def word(self):
        return self.row["words"][self.index]


def words(rows):
    for row in rows:
        for i, word in enumerate(row["words"]):
            yield Token(row, i, tuple(tokens(word["text"])),
                        (word["start_ms"] + word["end_ms"])//2)


def aligned(left, right):
    """Order-preserving unique matches, favoring count first and then shorter time gaps."""
    if len(left) > MAX_WORDS or len(right) > MAX_WORDS:
        raise ValueError("Too many words per audit interval")
    back = [bytearray(len(right)+1) for _ in range(len(left)+1)]
    previous = [0] * (len(right)+1)
    for i, a in enumerate(left, 1):
        current = [0]
        for j, b in enumerate(right, 1):
            distance = abs(a.mid-b.mid)
            score = previous[j]
            step = 1
            if current[-1] > score:
                score, step = current[-1], 2
            if a.key and a.key == b.key and distance <= TOLERANCE:
                proposal = previous[j-1] + 1_000_000 - distance
                if proposal > score:
                    score, step = proposal, 3
            back[i][j] = step
            current.append(score)
        previous = current
    pairs = {}
    i, j = len(left), len(right)
    while i and j:
        step = back[i][j]
        if step == 3:
            pairs[i-1] = j-1
        if step != 2:
            i -= 1
        if step != 1:
            j -= 1
    return pairs


def uncertain(token):
    word = token.word
    value = word.get("probability")
    return (not isinstance(value, (float, int)) or not math.isfinite(value) or
            not .65 <= value <= 1. or word["end_ms"] <= word["start_ms"] or
            word.get("overlap_ms", 0) or token.row.get("alignment") != "word" or
            token.row.get("language_review"))


def annotate(primary, second, neighbors):
    evidence = {}
    if not primary.key:
        status = "punctuation"
    elif second is None:
        status = ("disagreement" if any(abs(primary.mid-t.mid) <= TOLERANCE and t.key
                                        for t in neighbors) else "missing")
    else:
        evidence.update(source_id=second.row["id"], word_index=second.index,
                        model=second.row["model"], revision=second.row.get("asr_revision"),
                        midpoint_delta_ms=second.mid-primary.mid)
        first = primary.row.get("asr_revision") or primary.row["model"]
        other = second.row.get("asr_revision") or second.row["model"]
        if not first or not other or first == other:
            status = "same_decoder"
        elif uncertain(primary) or uncertain(second):
            status = "weak_match"
        elif primary.row.get("language_hint") != second.row.get("language_hint"):
            status = "language_disagreement"
        else:
            status = "supported"
    evidence["status"] = status
    primary.word["lexical_evidence"] = evidence
    if status not in ("supported", "punctuation"):
        primary.word["review"] = True
    return status


def audit_rows(primary, comparison):
    """Streaming comparison. Inputs are unverified ASR rows ordered by media start."""
    other = iter(comparison)
    pending = next(other, None)
    buffer = []
    for _, stream in groupby(primary, key=lambda row: row["start_ms"]//20000):
        rows = []
        for row in stream:
            rows.append(row)
            if len(rows) > MAX_WORDS:
                raise ValueError("Too many ASR rows per audit interval")
        left = list(words(rows))
        start = min((t.mid for t in left), default=rows[0]["start_ms"]) - TOLERANCE
        stop = max((t.mid for t in left), default=rows[-1]["end_ms"]) + TOLERANCE
        buffer = [t for t in buffer if t.mid >= start]
        while pending is not None and pending["start_ms"] <= stop:
            if pending["end_ms"] >= start:
                buffer.extend(t for t in words([pending]) if t.mid >= start)
            if len(buffer) > MAX_WORDS:
                raise ValueError("Too many comparison words per audit interval")
            pending = next(other, None)
        pairs = aligned(left, buffer)
        for i, token in enumerate(left):
            annotate(token, buffer[pairs[i]] if i in pairs else None, buffer)
        if pairs:
            buffer = buffer[max(pairs.values())+1:]
        for row in rows:
            labels = [w["lexical_evidence"]["status"] for w in row["words"]]
            row["lexical_audit"] = dict(supported=labels.count("supported"),
                                         eligible=len(labels)-labels.count("punctuation"))
            if not labels or any(k not in ("supported", "punctuation") for k in labels):
                reasons = row.setdefault("review_reasons", [])
                if "lexical_review" not in reasons:
                    reasons.append("lexical_review")
            yield row


def records(path, session):
    previous = -1
    with path.open(encoding="utf8") as f:
        for line in f:
            if len(line) > 2_000_000:
                raise ValueError("ASR row too large")
            row = json.loads(line)
            if (not isinstance(row, dict) or row.get("session") != session or
                    row.get("verified") is not False or row.get("kind") != "asr" or
                    not isinstance(row.get("model"), str) or not isinstance(row.get("id"), str) or
                    not isinstance(row.get("words"), list) or len(row["words"]) > MAX_WORDS):
                raise ValueError("Expected unverified ASR rows from the requested session")
            a, b = row["start_ms"], row["end_ms"]
            if not (type(a) is int and type(b) is int and 0 <= a < b <= a+30000 and a >= previous):
                raise ValueError("Unordered or invalid ASR times")
            if not all(a <= w["start_ms"] <= w["end_ms"] <= b for w in row["words"]):
                raise ValueError("Word times outside ASR row")
            previous = a
            yield row


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("primary", type=Path)
    p.add_argument("comparison", type=Path)
    p.add_argument("--session", required=True)
    args = p.parse_args()
    if args.primary.resolve() == args.comparison.resolve():
        p.error("Provide two different transcripts")
    try:
        for row in audit_rows(records(args.primary, args.session),
                              records(args.comparison, args.session)):
            print(json.dumps(row, ensure_ascii=False, allow_nan=False))
    except (ValueError, TypeError, KeyError, OSError) as error:
        p.error(str(error))


if __name__ == "__main__":
    main()
