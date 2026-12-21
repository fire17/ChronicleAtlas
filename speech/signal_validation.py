"""Held-out Kotlin veto validation. Public whispered clips never enter an identity model."""
from __future__ import annotations

import argparse
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import tempfile

from .adapter import windows
from .dictation_manifest import FILES, REVISION
from .embeddings import encoder, extract, fetch_encoder
from .models import fetch
from .reader_fourth import FILES as FOURTH
from .reader_third import FILES as THIRD
from .readers import sources
from .signal_study import kotlin
from .smoke import report
from .speaker_geometry import examples

PUBLIC = f"https://huggingface.co/datasets/hey-lemon/streaming-dictation-asr/resolve/{REVISION}"


def dictation(root, jar, *, comparison="variation"):
    """Run only a signal-quality check on consented public dictation and non-speech."""
    import numpy as np

    def audio(name):
        path = fetch(root/Path(name).name, f"{PUBLIC}/{name}", *FILES[name], True)
        return name.split("/")[1], np.concatenate([pcm for _, pcm in windows(path)])

    sets = defaultdict(list)
    with ThreadPoolExecutor(max_workers=4) as pool:
        for label, pcm in pool.map(audio, FILES):
            sets[label].append(pcm)
    for label, items in sets.items():
        for seconds in (1, 3, 8):
            width = 16000*seconds
            clips = [pcm[i:i+width] for pcm in items for i in range(0, len(pcm)-width+1, width)]
            origin = [k for k, pcm in enumerate(items) for _ in range(len(pcm)//width)]
            if not clips:
                continue
            for mode in ("signal", comparison):
                allowed, timing = kotlin(jar, clips, variant=mode)
                covered = {k for k, accepted in zip(origin, allowed, strict=True) if accepted}
                report(f"dictation_{label}_{seconds}s_{mode}", dict(
                    files_with_full_windows=len(set(origin)), any_accepted_files=len(covered),
                    windows=len(clips), accepted=int(sum(allowed)), fraction=float(np.mean(allowed)),
                    p95_ms=float(np.quantile(timing, .95))))


def conditions(queries, *, extended=False):
    """Fixed signal conditions using only temporary anonymous roles."""
    import numpy as np
    width = queries.shape[1]
    clock = np.arange(width)/16_000
    rng = np.random.default_rng(213)
    second = np.roll(queries, 2, axis=0)
    if width <= 24000:
        raise ValueError("Insufficient audio length")
    yield "clear", queries
    yield "quiet_pcm16", np.round(queries*.001*32767)/32767
    yield "one_second", queries[:, :16000]
    yield "limited", np.tanh(18*queries)*.035
    yield "moderate", queries+rng.normal(0, .004, queries.shape)
    yield "overlap_equal", queries+second
    yield "overlap_quiet", queries+second*.25
    weak = queries*.002
    envelope = .6+.4*np.sin(2*np.pi*2.14*clock)
    common = rng.normal(0, .05, width)
    kernel = np.ones(5)/5.
    yield "stationary_filtered", weak+np.convolve(common, kernel, mode="same")
    yield "varying_filtered", weak+envelope*np.convolve(common, kernel, mode="same")
    yield "varying_independent", weak+envelope*np.stack([
        np.convolve(rng.normal(0, .05, width), kernel, mode="same") for _ in queries])
    yield "varying_hum", weak+envelope*.04*np.sin(2*np.pi*160*clock)
    yield "varying_white", weak+envelope*common
    yield "brief_in_zeros", np.pad(queries[:, :16000], ((0, 0), (16000, 16000)))
    if extended:
        for size in (3, 11, 29):
            smoother = np.ones(size)/size
            yield f"varying_{size}", weak+envelope*np.convolve(common, smoother, mode="same")
        yield "high_pass", weak+envelope*np.convolve(common, [1., -1.], mode="same")*.5
        yield "changing_band", weak+envelope*(
            np.convolve(common, np.ones(3)/3, mode="same")*(1.-envelope)
            + np.convolve(common, np.ones(19)/19, mode="same")*envelope)
        yield "quiet_fan", queries*.04+np.convolve(common, np.ones(16)/16, mode="same")*.05


def reader_checks(root, jar, *, comparison="variation"):
    import numpy as np
    readers = sources(root, THIRD)+sources(root, FOURTH)
    if len(readers) != 20 or any(len(group) != 3 for group in readers):
        raise ValueError("Expected 20 further readers with 3 utterances each")
    raw = examples(readers, "clean")
    width = min(map(len, raw))
    net = encoder(fetch_encoder(root, "wespeaker", True), threads=1)
    references = np.asarray([extract(net, pcm[:width]) for pcm in raw[::3]])
    queries = np.stack([pcm[:width] for i, pcm in enumerate(raw) if i % 3 != 0])
    roles = np.arange(len(queries))//2
    for name, samples in conditions(queries, extended=comparison == "relative"):
        clips = np.ascontiguousarray(samples, dtype="float32")
        vectors = np.asarray([extract(net, pcm) for pcm in clips])
        scores = vectors @ references.T
        best = scores.argmax(axis=1)
        ranks = np.sort(scores, axis=1)
        link = (ranks[:, -1] >= .55) & (ranks[:, -1]-ranks[:, -2] >= .08)
        left, right = np.triu_indices(len(roles), 1)
        similarities = (vectors @ vectors.T)[left, right]
        hits = (roles[left] != roles[right]) & (similarities >= .55)
        overlapping = name.startswith("overlap")
        for mode in ("no_check", "signal", comparison):
            if mode == "no_check":
                accepted, timing = np.ones(len(roles), dtype=bool), []
            else:
                accepted, timing = kotlin(jar, clips, variant=mode)
            assigned = accepted & link
            pairs = accepted[left] & accepted[right]
            report(f"heldout_{name}_{mode}", dict(
                clips=len(clips), accepted=int(sum(accepted)), assigned=int(sum(assigned)),
                primary_correct=int(sum(assigned & (best == roles))) if not overlapping else None,
                unrelated=int(sum(assigned & (best != roles))) if not overlapping else None,
                high_impostor_pairs=int(sum(pairs & hits)) if not overlapping else None,
                unflagged_overlap_single_claims=int(sum(assigned)) if overlapping else None,
                p95_ms=float(np.quantile(timing, .95)) if timing else None))


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--allow-download", action="store_true", required=True)
    p.add_argument("--jar", type=Path, required=True)
    args = p.parse_args()
    print("Hey Lemon streaming dictation ASR, CC BY 4.0. One consented reader.")
    print("No identification or transcription of the dictation set. Pauses remain in windows.")
    print("OpenSLR LibriSpeech test-clean by Panayotov et al., CC BY 4.0.")
    print("Twenty other readers for this guard. One clean reference and two disjoint queries each.")
    print("A leaked overlap claim simulates a missing overlap flag. The normal flag must veto enrollment.")
    print("No clips, vectors, recognized text or individual scores leave the runner.")
    with tempfile.TemporaryDirectory() as directory:
        root, jar = Path(directory), args.jar.resolve(strict=True)
        dictation(root, jar)
        reader_checks(root, jar)


if __name__ == "__main__":
    main()
