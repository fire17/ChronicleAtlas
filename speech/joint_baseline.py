"""Counts from Actions 50748052098 under commit 5a8a330. Aggregate public results only."""
CASES = ("long", "late", "short", "phone", "replacement", "single", "gap", "alternating")
# Per case, number tested, region accepted, local crop available. Then strict followed by
# relaxed counts. On positives those count issued IDs, wrong IDs and missing-speaker errors.
# On controls those count pairs, any label and speaker 1 when only speaker 0 is intended.
PINNED = {
    "initial": (
        (8, 5, 5, 1, 0, 0, 2, 0, 0), (8, 7, 7, 1, 0, 0, 4, 0, 0),
        (8, 8, 8, 0, 0, 0, 0, 0, 0), (8, 5, 5, 0, 0, 0, 0, 0, 0),
        (8, 8, 8, 0, 0, 0, 0, 0, 0), (8, 6, 6, 0, 4, 0, 0, 6, 0),
        (8, 1, 1, 0, 0, 0, 0, 1, 0), (8, 6, 6, 0, 1, 0, 1, 1, 0)),
    "held": (
        (12, 10, 10, 1, 0, 0, 6, 0, 0), (12, 10, 10, 2, 0, 0, 4, 0, 0),
        (12, 6, 6, 0, 0, 0, 0, 0, 0), (12, 8, 8, 0, 0, 0, 4, 0, 0),
        (12, 11, 11, 0, 0, 0, 0, 0, 0), (12, 5, 5, 0, 2, 0, 0, 4, 0),
        (12, 3, 3, 0, 2, 0, 0, 2, 0), (12, 7, 7, 0, 1, 0, 0, 3, 0)),
    "more": (
        (12, 12, 12, 4, 0, 0, 10, 0, 0), (12, 11, 11, 1, 0, 0, 4, 0, 0),
        (12, 10, 10, 0, 0, 0, 1, 0, 0), (12, 10, 10, 1, 0, 0, 2, 0, 0),
        (12, 11, 11, 0, 0, 0, 0, 0, 0), (12, 7, 7, 0, 3, 0, 0, 6, 0),
        (12, 4, 4, 0, 0, 0, 0, 2, 0), (12, 11, 11, 0, 3, 0, 0, 7, 0)),
    "fourth": (
        (8, 7, 7, 3, 0, 0, 6, 0, 0), (8, 6, 6, 0, 0, 0, 3, 0, 0),
        (8, 4, 4, 0, 0, 0, 0, 0, 0), (8, 7, 7, 0, 0, 0, 0, 0, 0),
        (8, 6, 6, 1, 0, 0, 1, 0, 0), (8, 2, 2, 0, 0, 0, 0, 1, 0),
        (8, 4, 4, 0, 2, 0, 0, 3, 0), (8, 5, 5, 0, 1, 0, 0, 4, 0)),
}


def verify_local(stats, group):
    for case, expected in zip(CASES, PINNED[group], strict=True):
        region = stats[case, "region"]
        keys = (("assigned", "wrong", "withheld") if case in CASES[:5]
                else ("pair", "any", "second_absent"))
        values = (region["events"], region["eligible"], region["encoded"])
        actual = values+tuple(stats[case, rule][k] for rule in ("strict", "relaxed") for k in keys)
        if expected != actual:
            raise ValueError(f"Drift in {group} {case}. Expected {expected}, saw {actual}")
