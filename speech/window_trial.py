"""Single-engine six-second veto and wall/CPU cost at the ten-second branch."""
from __future__ import annotations

import argparse
from collections import Counter, defaultdict
from pathlib import Path
import tempfile
import time
from urllib.error import HTTPError

from .aac_profile_trial import prepare
from .aac_profiles import serialize
from .core import Turn, spans
from .embeddings import encoder, fetch_encoder
from .fast_trial import summary
from .mobile_stride import DIGEST, URL, processor
from .models import fetch
from .pulse import Segmenter
from .slot_disagreement import mark
from .slot_trial import BASELINE, KEYS, fixtures, measure, register
from .smoke import report
from .window_veto import audit

EXPECTED = {
    **BASELINE,
    ("held_ami", 234): (11, 0, 69, 414610, 348824, 7437, 57170, 16783, 0, 0, 0, 0, 5, 6),
    ("held_ami", 352): (9, 0, 45, 414610, 386697, 17425, 57170, 32709, 0, 0, 0, 0, 3, 6),
    ("held_visitors", 234): (8, 0, 65, 293520, 233109, 65002, 6420, 1710, 4260, 247, 27660, 247, 4, 8),
    ("held_visitors", 352): (8, 0, 46, 293520, 194877, 44593, 6420, 1312, 4260, 1420, 27660, 2830, 3, 7),
}


def attempt(task):
    """Bound retries to transient public source failures. Never retry failed integrity checks."""
    for delay in (12, 30, None):
        try:
            return task()
        except HTTPError as error:
            if delay is None or error.code not in (429, 502, 503, 504):
                raise
            print(f"Public source returned HTTP {error.code}. Retrying after {delay} seconds.", flush=True)
            time.sleep(delay)


class Timed:
    def __init__(self, engine):
        self.engine = engine
        self.observed = {}

    def process(self, samples):
        before = time.process_time()
        result = self.engine.process(samples)
        self.observed[id(samples)] = time.process_time()-before
        return result


def audit_claims(counts, block, rows, truth, labels, owners):
    """Use original enrollment owners so a withheld speaker can never remap another speaker."""
    for a, b, tags, risk in rows:
        if len(tags) != 1 or tags[0] not in labels:
            continue
        first, last = block.start+a//16, block.start+b//16
        owner = owners[labels[tags[0]]]
        for x, y, actors in truth:
            amount = min(last, y)-max(first, x)
            if amount <= 0:
                continue
            kind = ("overlap" if len(actors) > 1 else "ambiguous" if owner is None
                    else "right" if actors[0] == owner else "foreign")
            counts["original_"+kind+"_ms"] += amount
            if risk:
                counts["hidden_"+kind+"_ms"] += amount


def trial(blocks, reference, engine, extractor, jar, costs, delays):
    truth = list(spans(Turn(a, b, tag) for a, b, tag in reference))
    stopwatch = Timed(engine)
    raw = serialize(blocks, reference, stopwatch, extractor)
    registered = register(raw, blocks, truth, jar)
    labels, owners, _ = registered
    baseline = [list(mark(rows, [])) for rows in raw[2]]
    yield "baseline", measure(blocks, reference, truth, baseline, registered, 0.)
    masked, elapsed = [], 0.
    for i, (block, timeline) in enumerate(zip(blocks, raw[2], strict=True)):
        size = len(block.samples)
        group = "one" if size <= 160000 else "many"
        counts = costs[group]
        local = {key: label for (file, key), label in labels.items() if file == i}
        # A rejected ID is already unknown. Probe only files that have a claim to protect.
        start, cpu = time.perf_counter(), time.process_time()
        masks = audit(engine, block.samples, timeline) if local else []
        audited = list(mark(timeline, masks))
        cpu, elapsed_s = time.process_time()-cpu, time.perf_counter()-start
        elapsed += elapsed_s
        masked.append(audited)
        counts.update(files=1, media_s=size/16000, probed_files=int(bool(local) and size >= 96160),
                      diar_cpu_s=stopwatch.observed.get(id(block.samples), 0.),
                      diar_wall_s=raw[3][i]/1000, added_cpu_s=cpu, added_wall_s=elapsed_s)
        delays[group].append(elapsed_s*1000)
        audit_claims(counts, block, audited, truth, local, owners)
    result = measure(blocks, reference, truth, masked, registered, elapsed)
    yield "veto", result


def main():
    import numpy as np
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--allow-download", required=True, action="store_true")
    parser.add_argument("--group", choices=("ami", "visitors", "held_ami", "held_visitors"), required=True)
    parser.add_argument("--jar", type=Path, required=True)
    args = parser.parse_args()
    print("AMI SDM test 2 at 240–420s and test 1 at 420–600s. LibriSpeech validation other and clean.")
    print("AMI Consortium and Panayotov et al., CC BY 4.0. No ASR or voice names.")
    print("Six second perturbations in the same engine. Only mask claims. Profile state is identical.")
    print("One means <=10s, many means >10s. Per-branch CPU times cover diar.process and veto separately.")
    with tempfile.TemporaryDirectory() as directory:
        root = Path(directory)
        path = attempt(lambda: fetch_encoder(root, "wespeaker", True))
        segment = attempt(lambda: fetch(root/"segments.onnx", URL, 5992913, DIGEST, True))
        metadata = Segmenter(segment, threads=1).net.get_modelmeta().custom_metadata_map
        if int(metadata["sample_rate"]) != 16000 or int(metadata["window_size"]) != 160000:
            raise ValueError("Unexpected pinned model clock or window")
        print("Confirmed 160000 sample segmentation window at 16000 Hz.")
        engine, extractor = processor(segment, path, .10), encoder(path, threads=1)
        totals, costs, delays = defaultdict(Counter), defaultdict(Counter), defaultdict(list)
        items = attempt(lambda: list(fixtures(root, args.group)))
        for i, (samples, truth) in enumerate(items):
            for frames in (234, 352):
                _, blocks, corr = prepare(root, f"{frames}-{i}", samples, frames)
                report(f"source_{i}_{frames}", dict(correlation=corr))
                reference = [(a+43, b+43, k) for a, b, k in truth]
                for method, values in trial(blocks, reference, engine, extractor, args.jar, costs, delays):
                    totals[frames, method].update(values)
        for (frames, method), values in totals.items():
            if method == "baseline" and EXPECTED[args.group, frames] != tuple(values[k] for k in KEYS):
                raise ValueError("Frozen counts changed")
            prefix = f"{args.group}_{frames}_{method}"
            report("windows_"+prefix, summary(values))
            report("values_"+prefix, dict(values))
        for branch, row in costs.items():
            report("cost_"+args.group+"_"+branch, dict(**row, added_p95_ms=float(np.quantile(delays[branch], .95)),
                   diar_cpu_rtf=row["diar_cpu_s"]/row["media_s"], added_cpu_rtf=row["added_cpu_s"]/row["media_s"]))


if __name__ == "__main__":
    main()
