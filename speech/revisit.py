"""Review the previous block with an existing overlapping read, without another model call."""
from __future__ import annotations

from .core import UNKNOWN


def reconcile(original, evidence, *, withhold_conflicts=False):
    """Return a new interval list. Never overwrite a prior ID with a different ID."""
    result = []
    for index, (a, b, tag) in enumerate(original):
        item = (a, b, tag)
        if any(i != index and min(b, d) > max(a, c) for i, (c, d, _) in enumerate(original)):
            result.append(item)
            continue
        matches = [(max(a, c), min(b, d), speaker) for c, d, speaker in evidence
                   if speaker != UNKNOWN and min(b, d)-max(a, c) >= max(180, .65*(b-a))]
        if len(matches) != 1 or tag == matches[0][2] or (tag != UNKNOWN and not withhold_conflicts):
            result.append(item)
            continue
        left, right, candidate = matches[0]
        if left > a:
            result.append((a, left, tag))
        result.append((left, right, candidate if tag == UNKNOWN else UNKNOWN))
        if right < b:
            result.append((right, b, tag))
    return result
