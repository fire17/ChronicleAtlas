"""ResNet293_LM cosine distribution and independent frontend cross-check. CI only."""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import tempfile
import time

from .core import unit
from .embeddings import BACKENDS, URL, encoder, extract
from .models import fetch
from .readers import sources
from .smoke import report

NET = "wespeaker_en_voxceleb_resnet293_LM.onnx"
SHA = "2aabeca5e19cc249b2cffe709953ca7302e7eb6477b9e2ce81ab919be7e9ddcd"


def examples(readers, condition):
    import numpy as np
    result = []
    for group in readers:
        for clip, _ in group:
            width = {"short": 4000, "one": 16000}.get(condition, 48000)
            # Keep every condition centered on the same non-silent region.
            energy = np.convolve((clip[:len(clip)//160*160].reshape(-1, 160)**2).mean(axis=1),
                                 np.ones(25), "valid")
            middle = int(energy.argmax())*160 + 2000
            left = max(0, min(len(clip)-width, middle-width//2))
            pcm = clip[left:left+width].copy()
            if condition == "quiet":
                pcm *= .01
            elif condition == "padded":
                pcm = np.pad(pcm[:4000], (22000, 22000))
            elif condition == "masked":
                pcm *= .01
                pcm += np.random.default_rng(19).normal(0, .02, len(pcm)).astype("float32")
            result.append(pcm)
    return result


def geometry(matrix):
    import numpy as np
    vectors = np.array(matrix, dtype=np.float64)
    norms = np.linalg.norm(vectors, axis=1)
    if not np.all(np.isfinite(vectors)) or abs(norms-1.).max() > 1e-5:
        raise ValueError("Missing or invalid normalized vector")
    sim = vectors @ vectors.T
    left, right = np.triu_indices(len(vectors), 1)
    match = (left//3 == right//3)
    same, other = sim[left[match], right[match]], sim[left[~match], right[~match]]
    ids = np.arange(len(vectors))//3
    np.fill_diagonal(sim, -np.inf)
    nearest = np.mean(ids[np.argmax(sim, axis=1)] == ids)
    return dict(dim=vectors.shape[1], same_pairs=len(same), different_pairs=len(other),
                same_p10=float(np.quantile(same, .10)), same_median=float(np.median(same)),
                different_p10=float(np.quantile(other, .10)), different_median=float(np.median(other)),
                different_p95=float(np.quantile(other, .95)), different_max=float(np.max(other)),
                different_ge_055=int(np.sum(other >= .55)), different_ge_090=int(np.sum(other >= .90)),
                same_ge_090=int(np.sum(same >= .90)), nearest_correct=float(nearest),
                mean_vector_norm=float(np.linalg.norm(np.mean(vectors, axis=0))))


def feature_matrix(pcm, hamming=False):
    import kaldi_native_fbank as knf
    import numpy as np
    config = knf.FbankOptions()
    config.mel_opts.num_bins = 80
    config.frame_opts.samp_freq = 16000
    config.frame_opts.dither = 0.
    config.frame_opts.snip_edges = False
    if hamming:
        config.frame_opts.window_type = "hamming"
    converter = knf.OnlineFbank(config)
    converter.accept_waveform(16000, pcm*32768)
    converter.input_finished()
    return np.stack([converter.get_frame(i) for i in range(converter.num_frames_ready)])


class Direct:
    def __init__(self, path, name, current):
        import onnxruntime as ort
        opts = ort.SessionOptions()
        opts.inter_op_num_threads = opts.intra_op_num_threads = 1
        self.net = ort.InferenceSession(str(path), sess_options=opts, providers=["CPUExecutionProvider"])
        meta = self.net.get_modelmeta().custom_metadata_map
        report(name+"_metadata", {key: meta.get(key) for key in
                                  ("sample_rate", "normalize_samples", "feature_normalize_type")})
        if (meta.get("feature_normalize_type", "") != ("global-mean" if current else "") or
                meta.get("sample_rate") != "16000" or meta.get("normalize_samples") != "0"):
            raise ValueError("Unexpected WeSpeaker feature metadata")
        self.name = self.net.get_inputs()[0].name

    def run(self, features, normalize):
        if normalize:
            features = features-features.mean(axis=0, keepdims=True)
        return unit(self.net.run(None, {self.name: features[None]})[0].reshape(-1))


def trial(root):
    import numpy as np
    import onnxruntime as ort
    import sherpa_onnx
    report("versions", dict(ort=ort.__version__, sherpa=sherpa_onnx.__version__))
    readers = sources(root)
    if len(readers) != 8 or any(len(group) != 3 for group in readers):
        raise ValueError("Expected the first 8 public readers with three distinct utterances each")
    manifest = Path(__file__).parents[1]/"android/app/src/main/assets/voicepack.json"
    phone = next(row for row in json.loads(manifest.read_text()) if row[0] == "speaker.onnx")
    filename, origin, count, sha = BACKENDS["wespeaker"]
    if phone[1:] != [count, sha, f"{origin}/{filename}"]:
        raise ValueError("Android speaker pack and trial diverged")
    previous = ("https://huggingface.co/csukuangfj/speaker-embedding-models/"
                "resolve/a8055d6daef723a6a4ecf4de233708575bf4994f")
    weights = [
        ("phone34", filename, count, sha, "5ef208a9da1453335308a6b6f4e6dfbd7e183a38b604de0a57664f45d257fe94"),
        ("large293", NET, 114336566, SHA, "f65dbc820e534eef64ae12d1e289e20244d60e60f7f00d7b092092b1c458be2e"),
    ]
    for name, filename, count, sha, old_digest in weights:
        current = fetch(root/filename, f"{URL}/{filename}", count, sha, True)
        legacy = fetch(root/("old-"+filename), f"{previous}/{filename}", count-39, old_digest, True)
        direct = Direct(current, name+"_current", True)
        old = Direct(legacy, name+"_legacy", False)
        primary = encoder(str(current), threads=1)
        reference = encoder(str(legacy), threads=1)
        for condition in ("clean", "one", "short", "quiet", "padded", "masked"):
            clips = examples(readers, condition)
            if len({pcm.tobytes() for pcm in clips}) != 24:
                raise ValueError("Repeated speech input")
            scores = {}
            for variant, model in (("current", primary), ("legacy", reference)):
                started = time.perf_counter()
                vectors = [extract(model, pcm) for pcm in clips]
                elapsed = time.perf_counter()-started
                scores[variant] = vectors
                total = sum(len(pcm) for pcm in clips)/16000
                report(f"{name}_{condition}_{variant}", dict(**geometry(vectors), seconds=total, rtf=elapsed/total))
            if condition == "clean":
                features = [feature_matrix(pcm) for pcm in clips]
                for recipe, matrices, subtract in (
                        ("centered", features, True), ("no_centering", features, False),
                        ("hamming", [feature_matrix(pcm, True) for pcm in clips], True)):
                    vectors = [direct.run(x, subtract) for x in matrices]
                    old_vectors = [old.run(x, subtract) for x in matrices]
                    values = {}
                    for other, data in (*scores.items(), ("old_graph", old_vectors)):
                        paired = np.sum(np.asarray(vectors)*np.asarray(data), axis=1)
                        values[other+"_cos_min"] = float(np.min(paired))
                        values[other+"_cos_median"] = float(np.median(paired))
                    report(f"{name}_direct_{recipe}", dict(**geometry(vectors), **values))
            replay = extract(primary, clips[0].copy())
            if np.dot(replay, scores["current"][0]) < .9999:
                raise ValueError("Repeated input was inconsistent")
        del direct, old, primary, reference


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--allow-download", action="store_true", required=True)
    p.parse_args()
    print("OpenSLR LibriSpeech test-clean by Panayotov et al., CC BY 4.0.")
    print("Eight public readers with three distinct utterances each. No profiles retained.")
    print("Clean and quiet use up to 3 s. Short uses 250 ms. Padded adds leading and trailing zeros.")
    print("Masked deliberately overwhelms quiet speech with the identical seeded noise in each clip.")
    with tempfile.TemporaryDirectory() as directory:
        trial(Path(directory))


if __name__ == "__main__":
    main()
