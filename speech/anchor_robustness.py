"""Cross-check multi-reference retrieval against one mistaken prior voice."""
from __future__ import annotations

import argparse
from collections import Counter, defaultdict
from itertools import permutations
from pathlib import Path
from statistics import median
import tempfile
import time

from .anchor_cache import Cache
from .anchor_windows import RATE, metrics, observations, score, timed
from .core import unit
from .embeddings import encoder, fetch_encoder
from .entry_fixtures import BASE, SHARDS, speech
from .meetings import clips
from .models import fetch
from .smoke import report


def evaluation(priors, queries):
    """Matched clean and corrupted caches. Positive queries and absent-guest probes stay fixed."""
    if len(priors) < 2:
        return {}, Counter(insufficient=1), []
    bank = Cache(priors)
    costs = []
    facts = Counter(sessions=1, profiles=len(priors), bytes=bank.float32_bytes)
    facts["clean_isolated"] = sum(item.isolated for item in bank.references.values())
    totals = defaultdict(Counter)
    # Each ordered recipient and guest pair defines one hypothetical mistaken anchor.
    # Cache all ordinary scores so the control and the unaffected identities are identical.
    proposals = defaultdict(list)
    for kind, rows in queries.items():
        for speaker, query in rows:
            if speaker not in priors:
                continue
            before = time.perf_counter()
            rated = bank.compare(query)
            costs.append((time.perf_counter()-before)*1000)
            proposals[speaker].append((kind, query, rated))
            facts["unique_"+kind] += 1
    for recipient, guest in permutations(priors, 2):
        if not proposals[recipient] or not proposals[guest]:
            continue
        facts["swaps"] += 1
        swapped = bank.substitute(recipient, guest)
        changed_profile = swapped.references[recipient]
        if changed_profile.isolated:
            facts["mistake_isolated"] += 1
            facts["right_pair"] += int(changed_profile.closest == (0, 1))
        for who in (recipient, guest):
            for kind, query, original in proposals[who]:
                changed = swapped.references[recipient].scores(unit(query))
                for name in changed:
                    values = {key: methods[name] for key, methods in original.items() if key != guest}
                    for condition in ("clean", "mistake"):
                        if condition == "mistake":
                            values[recipient] = changed[name]
                        outcome = score(who, values)
                        # Keep the owner trial and the guest trial separate. Dropping the
                        # owner a second time would inject unmatched impostor trials.
                        if who == recipient:
                            outcome = Counter({k: n for k, n in outcome.items()
                                               if not k.startswith("absent")})
                        totals[kind, condition, name].update(outcome)
    return totals, facts, costs


def room(net, root, *, further=False):
    sections = (("fresh_test", 1), ("fresh_validation", 4)) if further else (
        ("room_test", 2), ("room_validation", 3))
    start = 420 if further else 240
    for label, shard in sections:
        for pcm, truth in clips(root, True, shard=shard, start_s=start, end_s=start+180):
            priors, queries, _, _ = observations(pcm, truth, net)
            anchors = {key: [timed(net, audio[i*RATE:(i+2)*RATE])[0] for i in (0, 2, 4)]
                       for key, audio in priors.items()}
            yield label, evaluation(anchors, {k: queries[k] for k in ("one", "three")})


def reader_audio(root, *, further=False):
    """Disjoint public validation utterances, three for support and one for a later query."""
    import pyarrow.parquet as pq
    split = "clean" if further else "other"
    path = fetch(root/f"{split}.parquet", f"{BASE}/{split}/validation/0000.parquet",
                 *SHARDS[split], True)
    dataset = pq.ParquetFile(path)
    rows = defaultdict(list)
    for batch in dataset.iter_batches(batch_size=12, use_threads=False, columns=["speaker_id", "audio"]):
        for entry in batch.to_pylist():
            key = entry["speaker_id"]
            if len(rows[key]) == 4:
                continue
            clip = speech(entry["audio"]["bytes"])
            if len(clip) >= 3*RATE:
                rows[key].append(clip)
        if sum(len(parts) == 4 for parts in rows.values()) >= 20:
            break
    complete = [group for group in rows.values() if len(group) == 4][:20]
    if len(complete) != 20:
        raise ValueError("Not enough public groups of four utterances")
    return complete


def synthetic(net, root, *, further=False):
    complete = reader_audio(root, further=further)

    def center(pcm, seconds):
        start = (len(pcm)-seconds*RATE)//2
        return timed(net, pcm[start:start+seconds*RATE])[0]

    priors = {i: [center(pcm, 2) for pcm in parts[:3]] for i, parts in enumerate(complete)}
    queries = {name: [(i, center(parts[3], seconds)) for i, parts in enumerate(complete)]
               for name, seconds in (("one", 1), ("three", 3))}
    yield ("additional" if further else "synthetic"), evaluation(priors, queries)


def present(group, results, facts, times):
    report(group+"_support", dict(**facts, compare_ms=median(times) if times else None))
    for (kind, condition, name), counts in sorted(results.items()):
        report(f"{group}_{kind}_{condition}_{name}", metrics(counts))


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--allow-download", action="store_true", required=True)
    p.add_argument("--further", action="store_true")
    args = p.parse_args()
    print("AMI SDM, AMI Consortium and University of Edinburgh, CC BY 4.0.")
    if args.further:
        print("First three sessions on test and validation shard 1. Prior 420–510s, query 510–600s.")
        print("Separate LibriSpeech validation-clean by Panayotov et al., CC BY 4.0. 20 public readers.")
    else:
        print("First three sessions on test shard 2 and validation shard 0. Prior 240–330s, query 330–420s.")
        print("Separate LibriSpeech validation-other by Panayotov et al., CC BY 4.0. 20 public readers.")
    print("Conditional uses the closest pair only when exactly one pair reaches cosine 0.32.")
    print("Each profile has three disjoint 2 s anchors. Clean and mistaken galleries omit the guest.")
    print("One anchor of the owner is replaced by the guest. Each pair with queries in both directions.")
    print("Precision and abstention cover owners. False accepts cover missing guests. Repeated queries.")
    print("Frozen threshold .55 and margin .08. No ASR. UTF-8 output contains aggregate counts only.")
    with tempfile.TemporaryDirectory() as directory:
        root = Path(directory)
        net = encoder(fetch_encoder(root, "wespeaker", True), threads=1)
        for stream in (synthetic, room):
            groups, facts, costs = {}, defaultdict(Counter), defaultdict(list)
            for group, (results, support, times) in stream(net, root, further=args.further):
                totals = groups.setdefault(group, defaultdict(Counter))
                for key, counts in results.items():
                    totals[key].update(counts)
                facts[group].update(support)
                costs[group].extend(times)
            for group, totals in groups.items():
                present(group, totals, facts[group], costs[group])


if __name__ == "__main__":
    main()
