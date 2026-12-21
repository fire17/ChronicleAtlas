"""Public, temporary three-to-two speaker challenges with a fourth entrant."""
from __future__ import annotations

import io

from .models import fetch
from .reader_manifest import FILES as FIRST
from .reader_extra import FILES as SECOND
from .reader_third import FILES as THIRD
from .reader_fourth import FILES as FOURTH

REVISION = "71cacbfb7e2354c4226d01e70d77d5fca3d04ba1"
BASE = f"https://huggingface.co/datasets/openslr/librispeech_asr/resolve/{REVISION}"
SHARDS = {
    "clean": (341833540, "c816e936fed8b83d5e3de28795bff1bcd3b46b3f1a5815bad4395d20186a9770"),
    "other": (318349937, "bcc1554c0d29e7e7f6902886ccdc089cc2cd3ce21b8396e62722bc7652cfcd06"),
}
PREVIOUS = {int(name.split("/")[1]) for files in (FIRST, SECOND, THIRD, FOURTH) for name in files}
SCHEDULE = (
    (300, 3540, "A"), (3800, 6600, "B"), (6900, 9550, "C"),
    (10100, 13700, "C"), (13200, 16720, "A"), (17000, 19700, "B"),
    (20200, 24200, "A"), (24500, 27500, "B"), (27000, 29700, "C"),
    (30100, 34600, "B"), (34800, 39600, "A"),
    (40100, 44000, "A"), (44250, 44570, "D"), (44800, 49600, "B"),
    (50100, 55500, "A"), (54750, 55390, "D"), (55700, 59500, "B"),
    (60100, 64300, "B"), (64500, 65600, "D"), (65800, 69600, "A"),
    (70050, 74300, "B"), (73800, 75800, "D"), (76200, 79600, "A"),
    (80100, 83600, "A"), (84000, 87600, "D"), (87900, 89600, "B"),
    (90100, 92800, "D"), (93000, 95800, "B"), (96100, 99600, "A"),
    (100100, 104100, "A"), (104300, 106900, "C"), (107100, 109700, "B"),
)


def speech(data):
    import av
    import numpy as np
    with av.open(io.BytesIO(data)) as source:
        convert = av.AudioResampler(format="fltp", layout="mono", rate=16000)
        fragments = []
        for frame in source.decode(audio=0):
            frame.pts = None
            for out in convert.resample(frame):
                fragments.append(out.to_ndarray().reshape(-1).copy())
    pcm = np.concatenate(fragments)
    peak = float(np.max(np.abs(pcm)))
    if not 1e-4 < peak <= 1.01:
        raise ValueError("Unusable public utterance")
    audible = np.flatnonzero(np.abs(pcm) >= peak*.012)
    return pcm[audible[0]:audible[-1]+1]*(.38/peak)


def sources(root, split, excluded, *, count=20):
    """Use only validated audio bytes and anonymous speaker grouping, never transcript text."""
    import pyarrow.parquet as pq
    import numpy as np
    path = fetch(root/f"entry-{split}.parquet", f"{BASE}/{split}/validation/0000.parquet",
                 *SHARDS[split], True)
    table = pq.ParquetFile(path)
    all_ids = table.read(columns=["speaker_id"])["speaker_id"].to_pylist()
    ids = sorted(set(all_ids)-excluded)[:count]
    if len(ids) != count:
        raise ValueError("Insufficient previously unused readers")
    excluded.update(ids)
    pieces = {k: [] for k in ids}
    counts = {k: 0 for k in ids}
    for batch in table.iter_batches(batch_size=12, use_threads=False, columns=["speaker_id", "audio"]):
        for item in batch.to_pylist():
            group = item["speaker_id"]
            if group not in counts or counts[group] >= 50*16000:
                continue
            chunk = speech(item["audio"]["bytes"])
            pieces[group].append(chunk)
            counts[group] += len(chunk)
        if min(counts.values()) >= 50*16000:
            break
    if min(counts.values()) < 50*16000:
        raise ValueError("Insufficient audio for the fixed script")
    return [np.concatenate(pieces[k]) for k in ids]


def mix(readers, seed):
    import numpy as np
    pool = dict(zip("ABCD", readers, strict=True))
    used = dict.fromkeys(pool, 0)
    audio = np.zeros(110*16000, dtype=np.float32)
    for start, stop, person in SCHEDULE:
        count = (stop-start)*16
        i = used[person]
        if person == "D" and count <= 16000*1.1:
            # Pick an audible short slice. Timing still describes the complete
            # inserted interval, including natural intra-utterance pauses.
            i = max(range(i, i+16000, 1600),
                    key=lambda k: np.linalg.norm(pool[person][k:k+count]))
        piece = pool[person][i:i+count].copy()
        used[person] = i+count
        if len(piece) != count or np.max(np.abs(piece)) < .005:
            raise ValueError("Missing voice interval")
        if person == "D" and start < 80000:
            piece = np.convolve(piece, np.ones(4)/4, mode="same")*.45
        fade = np.linspace(0, 1, 80)
        piece[:80] *= fade
        piece[-80:] *= fade[::-1]
        audio[start*16:stop*16] += piece
    audio += np.random.default_rng(seed).normal(0, .0018, len(audio))
    return audio
