"""Controlled long-file segmentation review, including separate verification error diagnostics."""
from __future__ import annotations

import argparse
from collections import Counter, defaultdict
from pathlib import Path
import tempfile
import time

from .aac_profile_trial import prepare
from .aac_profiles import serialize
from .confidence_veto import WIDTH, regions, review, weak
from .core import Turn, spans, unit
from .embeddings import encoder, fetch_encoder
from .fast_trial import summary
from .mobile_stride import DIGEST, URL
from .models import fetch
from .slot_disagreement import mark
from .slot_trial import KEYS, fixtures, measure, register
from .smoke import report
from .verification import comparisons, error_rate
from .window_trial import EXPECTED, Timed, attempt, audit_claims
from .window_veto import audit, starts

REFERENCE = {
    **EXPECTED,
    ("ami", 704): (12, 0, 35, 363440, 273942, 9656, 63800, 30472, 0, 0, 0, 0, 3, 2),
    ("visitors", 704): (9, 0, 34, 293520, 202375, 15481, 6420, 2296, 4260, 1420, 27660, 2624, 2, 5),
}


def processor(segment, speaker):
    import sherpa_onnx as sherpa
    config = sherpa.OfflineSpeakerDiarizationConfig(
        segmentation=sherpa.OfflineSpeakerSegmentationModelConfig(
            pyannote=sherpa.OfflineSpeakerSegmentationPyannoteModelConfig(
                model=str(segment), window_shift_ratio=.10), num_threads=1),
        embedding=sherpa.SpeakerEmbeddingExtractorConfig(model=speaker, num_threads=1),
        clustering=sherpa.FastClusteringConfig(num_clusters=-1, threshold=.5, compute_confidence=True),
        min_duration_on=.20, min_duration_off=.50)
    if not config.validate():
        raise ValueError("Invalid diarization configuration")
    return sherpa.OfflineSpeakerDiarization(config)


class Observed(Timed):
    def __init__(self, engine):
        super().__init__(engine)
        self.scores = {}

    def process(self, samples):
        result = super().process(samples)
        rows = defaultdict(list)
        for turn in result.sort_by_start_time():
            rows[turn.speaker].append((int(turn.start*16000), int(turn.end*16000), turn.confidence))
        self.scores[id(samples)] = rows
        return result


class ObservedVectors:
    def __init__(self, engine):
        self.create_stream = engine.create_stream
        self.is_ready = engine.is_ready
        self.engine = engine
        self.vectors = []

    def compute(self, stream):
        value = self.engine.compute(stream)
        self.vectors.append(value)
        return value


def reliability(scored, left, local, owners, truth, pairs, counts):
    """Diagnostic only. Weight an assigned solo decision by its reference solo duration."""
    for a, b, key, confidence in scored:
        owner = owners[local[key]]
        if owner is None:
            continue
        start, end = left+a//16, left+b//16
        for x, y, actors in truth:
            amount = min(end, y)-max(start, x)
            if amount <= 0 or len(actors) != 1:
                continue
            if -1 <= confidence <= 1:
                pairs.append((confidence, owner == actors[0], amount))
            else:
                counts["unavailable_ms"] += amount


def policy(method, engine, block, timeline, local, scores):
    if not local or len(block.samples) <= WIDTH:
        return [], 0
    if method == "six":
        return audit(engine, block.samples, timeline), len(starts(len(block.samples)))
    if method == "ten":
        return review(engine, block.samples, timeline)
    weak_spans = weak(regions(len(block.samples), timeline, {k: scores[k] for k in local}))
    if method == "silhouette":
        return weak_spans, 0
    if method != "both":
        raise ValueError("Unknown method")
    return review(engine, block.samples, timeline, weak_spans)


def trial(blocks, reference, engine, extractor, jar, metrics, counts, delays):
    truth = list(spans(Turn(a, b, tag) for a, b, tag in reference))
    diar, features = Observed(engine), ObservedVectors(extractor)
    raw = serialize(blocks, reference, diar, features)
    registered = register(raw, blocks, truth, jar)
    labels, owners, _ = registered
    baseline = [list(mark(rows, [])) for rows in raw[2]]
    values = measure(blocks, reference, truth, baseline, registered, 0.)
    values["diar_cpu_s"] = sum(diar.observed.values())
    yield "baseline", values

    comparisons(blocks, raw[1], [unit(vector) for vector in features.vectors], truth, metrics, counts)
    local_ids, observed = [], []
    for i, (block, timeline) in enumerate(zip(blocks, raw[2], strict=True)):
        local = {k: v for (file, k), v in labels.items() if file == i}
        scores = diar.scores.get(id(block.samples), {})
        local_ids.append(local)
        observed.append(scores)
        scored = regions(len(block.samples), timeline, {k: scores[k] for k in local})
        reliability(scored, block.start, local, owners, truth, metrics["silhouette_ms"], counts)
    for method in ("six", "ten", "silhouette", "both"):
        margins, marked = Counter(), []
        for block, timeline, local, scores in zip(blocks, raw[2], local_ids, observed, strict=True):
            wall, cpu = time.perf_counter(), time.process_time()
            masks, calls = policy(method, engine, block, timeline, local, scores)
            rows = list(mark(timeline, masks))
            cpu, elapsed = time.process_time()-cpu, time.perf_counter()-wall
            marked.append(rows)
            margins.update(files=1, calls=calls, added_cpu_s=cpu, added_wall_s=elapsed)
            delays[method].append(elapsed*1000)
            audit_claims(margins, block, rows, truth, local, owners)
        values = measure(blocks, reference, truth, marked, registered, margins["added_wall_s"])
        values.update(margins)
        for key in ("new", "duplicate", "eligible", "unseen"):
            if values[key] != registered[2][key]:
                raise ValueError("Review changed registered identities")
        yield method, values


def main():
    import numpy as np
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--allow-download", required=True, action="store_true")
    parser.add_argument("--group", choices=("ami", "visitors", "held_ami", "held_visitors"), required=True)
    parser.add_argument("--jar", type=Path, required=True)
    args = parser.parse_args()
    print("AMI SDM test shard 2 at 240–420s and shard 1 at 420–600s. LibriSpeech validation other and clean.")
    print("AMI Consortium and Panayotov et al., CC BY 4.0. No ASR or voice names.")
    print("Review only >10s. Six and ten use existing sherpa calls, silhouette masks values [-1,.15].")
    print("Both requires weak confidence and a ten-second conflict. Missing confidence keeps original.")
    print("Verification EER pairs use earlier clean clips in separate files, raw WeSpeaker cosine.")
    print("Silhouette EER weights annotated solo duration for original registration owners.")
    with tempfile.TemporaryDirectory() as directory:
        root = Path(directory)
        path = attempt(lambda: fetch_encoder(root, "wespeaker", True))
        segment = attempt(lambda: fetch(root/"segments.onnx", URL, 5992913, DIGEST, True))
        engine, extractor = processor(segment, path), encoder(path, threads=1)
        items = attempt(lambda: list(fixtures(root, args.group)))
        for frames in (352, 704):
            totals, timings, scores, counts = defaultdict(Counter), defaultdict(list), defaultdict(list), Counter()
            for i, (samples, truth) in enumerate(items):
                _, blocks, corr = prepare(root, f"{frames}-{i}", samples, frames)
                report(f"source_{i}_{frames}", dict(correlation=corr))
                reference = [(a+43, b+43, k) for a, b, k in truth]
                for method, values in trial(blocks, reference, engine, extractor, args.jar, scores, counts, timings):
                    totals[method].update(values)
            prefix = f"{args.group}_{frames}"
            expected = REFERENCE.get((args.group, frames))
            for method, values in totals.items():
                if method == "baseline" and expected is not None and tuple(values[k] for k in KEYS) != expected:
                    raise ValueError("Frozen counts changed")
                report("review_"+prefix+"_"+method, summary(values))
                report("detail_"+prefix+"_"+method, dict(**values,
                       cpu_rtf=(values["added_cpu_s"]+values["diar_cpu_s"])/values["seconds"],
                       p95_ms=float(np.quantile(timings[method], .95)) if timings[method] else None))
            for probe in ("clean", "mixed", "silhouette_ms"):
                report("eer_"+prefix+"_"+probe, error_rate(scores[probe]))
            report("support_"+prefix, dict(counts))


if __name__ == "__main__":
    main()
