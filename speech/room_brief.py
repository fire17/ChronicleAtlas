"""Can a second strong speaker score expose interruptions shorter than 511 ms?"""
from __future__ import annotations

import argparse
from collections import Counter, defaultdict
from pathlib import Path
import tempfile
import time

from .fast_trial import score, summary
from .meetings import clips, overlap_metrics, simultaneous
from .nemotron import model_path
from .pulse_bench import score as score_overlap
from .room_overlap import union
from .smoke import report
from .stream_abi import Library

# Second-highest minimum and minimum sum of the top two probabilities.
POLICIES = {"short": (.441, 0.), "pair": (.24, 1.10), "sensitive": (.24, 0.)}
RUN_MS, LEAD_MS, TAIL_MS = 60, 120, 40
EPOCH_MS = 90_000


class BriefMask:
    """Stream 10 ms frame scores into a compact list of possible overlap ranges."""
    def __init__(self, policy):
        self.minimum, self.total = POLICIES[policy]
        self.at = 0
        self.start = None
        self.ranges = []

    def feed(self, rows):
        for row in rows:
            if len(row) != 8:
                raise ValueError("Expected one frame with eight speaker scores")
            first = second = 0.
            for raw in row:
                p = float(raw)
                if not 0. <= p <= 1.:
                    raise ValueError("Invalid probability")
                if p > first:
                    first, second = p, first
                elif p > second:
                    second = p
            if second >= self.minimum and first + second >= self.total:
                if self.start is None:
                    self.start = self.at
                if self.at+10-self.start >= RUN_MS:
                    a, b = max(0, self.start-LEAD_MS), self.at+10+TAIL_MS
                    if self.ranges and self.ranges[-1][1] >= a:
                        self.ranges[-1] = (self.ranges[-1][0], b)
                    else:
                        self.ranges.append((a, b))
            else:
                self.start = None
            self.at += 10

    def finish(self):
        if self.ranges:
            left, right = self.ranges[-1]
            self.ranges[-1] = (left, min(right, self.at))
        return self.ranges


def short_exposure(source, primary, mask):
    """Single-profile assertions coinciding with annotated overlaps under 511 ms."""
    short = [(a, b) for a, b in source if b-a < 511]
    claimed = union([(a, b) for a, b, _ in primary])
    withheld = union(simultaneous(primary), mask)
    clean = []
    for start, end in claimed:
        cursor = start
        for a, b in withheld:
            if b <= cursor or a >= end:
                continue
            if cursor < a:
                clean.append((cursor, a))
            cursor = min(end, b)
        if cursor < end:
            clean.append((cursor, end))
    stats = score_overlap(short, clean)
    return stats["reference_ms"], stats["shared_ms"]


def assess(base, candidate):
    """A risk mask is allowed only to remove exposed single-speaker claims."""
    a, b = summary(base), summary(candidate)
    if not base["exposed"] or not candidate["assigned"]:
        return False
    return (candidate["exposed"] <= base["exposed"]*.75
            and b["coverage"] >= a["coverage"]-.01
            and b["correct_of_solo"] >= a["correct_of_solo"]-.01
            and b["wrong_of_assigned"] <= a["wrong_of_assigned"])


def evaluate(lib, model, pcm, truth):
    duration = len(pcm)//16
    if duration != EPOCH_MS:
        raise ValueError("Expected a fixed 90 second epoch")
    start = time.perf_counter()
    with lib.session(model) as stream:
        for i in range(0, len(pcm), 16_000):
            lib.feed(stream, pcm[i:i+16_000])
        count = lib.finish(stream)
        if not duration//10 <= count <= duration//10+10:
            raise ValueError("Unexpected raw score clock")
        primary = [(a, min(b, duration), s) for a, b, s in lib.intervals(stream)
                   if min(b, duration)-a >= 511]
        relaxed = [(a, min(b, duration), s) for a, b, s in lib.intervals(stream, lower_by=.20)
                   if min(b, duration)-a >= 511]
        baseline = simultaneous(relaxed)
        original = time.perf_counter()-start
        before = time.perf_counter()
        array = lib.posterior(stream)
        copy_time = time.perf_counter()-before
    frames = array[:duration//10]
    source = simultaneous(truth)
    for policy in ("base", *POLICIES):
        packet_times = []
        additional = []
        if policy != "base":
            start = time.perf_counter()
            mask = BriefMask(policy)
            for i in range(0, len(frames), 800):
                before = time.perf_counter()
                mask.feed(frames[i:i+800])
                packet_times.append((time.perf_counter()-before)*1000)
            additional = mask.finish()
            risk = union(baseline, additional)
            extra = time.perf_counter()-start
        else:
            risk, extra = baseline, 0.
        stats = score(truth, primary, risk)
        short, exposed = short_exposure(source, primary, risk)
        stats.update(seconds=duration/1000, elapsed=original+extra+(copy_time if policy != "base" else 0.),
                     filter_s=extra, copy_s=copy_time if policy != "base" else 0.,
                     read_bytes=frames.nbytes if policy != "base" else 0,
                     copy_bytes=array.nbytes if policy != "base" else 0,
                     short_ms=short, short_exposed_ms=exposed, added_ranges=len(additional))
        flags = union(simultaneous(primary), risk)
        yield policy, stats, score_overlap(source, flags), packet_times


def trial(lib, model, root):
    import numpy as np
    for group, shard in (("screen", 1), ("replication", 4)):
        totals, overlaps, latency = defaultdict(Counter), defaultdict(Counter), defaultdict(list)
        for recording, (pcm, truth) in enumerate(clips(root, True, shard=shard, start_s=240, end_s=420)):
            for start in (0, EPOCH_MS):
                segment = pcm[start*16:(start+EPOCH_MS)*16]
                reference = [(max(0, a-start), min(EPOCH_MS, b-start), s) for a, b, s in truth
                             if a < start+EPOCH_MS and b > start]
                for name, counts, overlap, times in evaluate(lib, model, segment, reference):
                    totals[name].update(counts)
                    overlaps[name].update(overlap)
                    latency[name].extend(times)
                    report(f"{group}_{recording+1}_{start}_{name}", summary(counts))
        for name, counts in totals.items():
            samples = latency[name]
            report(f"brief_{group}_{name}", dict(
                **summary(counts), **overlap_metrics(overlaps[name]),
                concurrent_ms=counts["concurrent"], exposed_ms=counts["exposed"],
                short_ms=counts["short_ms"], short_exposed_ms=counts["short_exposed_ms"],
                wrong_ms=counts["wrong"], assigned_ms=counts["assigned"],
                filter_ms=counts["filter_s"]*1000, copy_ms=counts["copy_s"]*1000,
                filter_p95_per_8s_ms=float(np.quantile(samples, .95)) if samples else None,
                filter_max_ms=max(samples) if samples else None, extra_ranges=counts["added_ranges"],
                score_read_bytes=counts["read_bytes"], c_api_copy_bytes=counts["copy_bytes"],
                meets_screen=assess(totals["base"], counts) if samples else None))


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--library", type=Path, required=True)
    p.add_argument("--allow-download", action="store_true", required=True)
    args = p.parse_args()
    print("AMI SDM, AMI Consortium, University of Edinburgh, CC BY 4.0.")
    print("First three sessions in test and validation shard 1, new 240–420 s excerpts.")
    print("Native 100/1/264, fresh per 90 s epoch. No AAC or ASR. No cross-epoch ID score.")
    print("Same raw scores. Only solo assertions can be suppressed. Linux timings are not Android.")
    print("Require >=25% less exposure, <=1 point less solo coverage/correct, no higher wrong rate.")
    print("The 60 ms minimum and 120 ms onset pad need at most 180 ms of posterior lookback.")
    print("Reported read and copy bytes are logical float payloads, excluding other native memory.")
    with tempfile.TemporaryDirectory() as directory:
        root = Path(directory)
        lib = Library(args.library)
        with lib.model(model_path(root, True), chunk_frames=100) as model:
            trial(lib, model, root)


if __name__ == "__main__":
    main()
