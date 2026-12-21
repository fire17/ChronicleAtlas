# Separating two voices

The recording remains the only audio evidence. A two-output separator always produces a pair. A pair can contain the same person twice, missing speech or an artifact. Keep these drafts out of original quotes and name verification.

## Measured trials

The fixture suite constructs equal-level, quieter filtered and late-entry mixtures with held-out enrollment excerpts. It uses four sets of public [LibriSpeech](https://www.openslr.org/12) readers. Each run scores 240 mixtures, or 480 channels. The same speakers and utterances recur. The trials cannot establish a production false-positive rate.

For each mixture the second pass applies different left and right padding, aligns channel order and tests both outputs. The blind model never sees the enrollment clip. CAM++ and TitaNet each compare both views against enrollment including a decoy. All four votes must support one label. A second roster omits a real speaker. One voice alone is another negative control. Only the evaluator uses the clean signals to measure separation quality.

| Export | Correct assignments / all channels | Wrong calls | Accepted split on solo input | Fictitious named pair on solo | Withheld speaker accepted |
| --- | ---: | ---: | ---: | ---: | ---: |
| [Conv-TasNet noisy](https://github.com/fire17/ChronicleAtlas/actions/runs/50739080301) | 409 / 480 | 0 | 11 / 80 | 0 / 80 | 0 / 237 eligible |
| [Conv-TasNet clean with gain fit](https://github.com/fire17/ChronicleAtlas/actions/runs/50739080601) | 430 / 480 | 0 | 10 / 80 | 0 / 80 | 0 / 237 eligible |
| [MossFormer2 with gain fit, small subset](https://github.com/fire17/ChronicleAtlas/actions/runs/50741835556) | 47 / 48 | 0 | 1 / 8 | 0 / 8 | 0 / 24 eligible |

The [full MossFormer2 run](https://github.com/fire17/ChronicleAtlas/actions/runs/50737238662) was cancelled. It exceeded our time budget. The [uncalibrated launch](https://github.com/fire17/ChronicleAtlas/actions/runs/50740317919) rejected every mixture. We repeated the gain fit on six mixtures per set, a subset of the compact model fixtures. Median separation gains per set ranged from 16.30 to 23.67 dB. The two views took 10.39–16.58 seconds per second of audio and peak process memory was 2.62–3.01 GiB. This candidate belongs in selective offline comparisons. The sample is too small to rank models by assignment quality.

[The initial clean export trial](https://github.com/fire17/ChronicleAtlas/actions/runs/50738261513) rejected every pair. Scale-invariant separation may return very large values and arbitrary polarity. The revised evaluator uses absolute correlation when choosing a permutation and retains the signed correlation when testing consistency. For the clean export, the estimator fits two gains against the actual mixture, independently on alternating 100 ms blocks. Singular, sign-inconsistent and unstable estimates are rejected. Output scaling never sees a clean reference. The test distribution is reused, so the gain comparison is exploratory.

Per-set median SI-SDR gain ranged from 15.53 to 17.17 dB for the calibrated clean export and from 14.62 to 15.89 dB for noisy. Both damaged one of the 480 channels. That channel was never assigned. Two passes alone cost about 0.44–0.52 seconds per second of signal for the clean export on hosted Linux runners. Peak process RSS including data and enrollment models exceeded 600 MiB. These numbers do not establish speed on a phone. Limiting work to suspected overlap intervals is essential for the current approach.

## Sources and scope

The trials fetch only the explicitly selected, byte-pinned exports into runner scratch storage. [Clean export](https://huggingface.co/welcomyou/convtasnet-libri2mix-16k-onnx) and [noisy export](https://huggingface.co/iamdgarcia/ConvTasNet_Libri2Mix_sepnoisy_16k-onnx) use Joris Cosentino's Libri2Mix Conv-TasNet models and list CC BY-SA 4.0 for their weights. The larger candidate is an [ONNX export](https://huggingface.co/iazShadow/mossformer2-ss-16k-onnx) of [ClearerVoice MossFormer2](https://github.com/modelscope/ClearerVoice-Studio). The repository and phone package do not include these weights.

The next test must use room acoustics, near-silence, short interjections and mismatched speaker counts. A local [overlap reader](../portable/overlaps.md) exposes provisional channel text alongside links to the original mixture. It has no access to separated waveforms.
