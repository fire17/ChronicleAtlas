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
## What happens during a short interruption

[Eight target conditions](https://github.com/fire17/ChronicleAtlas/actions/runs/50747079218) vary the target source inside a longer speech context. Four reader sets provide 40 mixtures per condition with simulated early reflections and added noise. The labels below are channel assignments on 80 opportunities per condition. Late, long, filtered, short and replacement contain two target speakers. Alternating, gap and single are separate negative controls. Neither generated reverberation nor a fixed test roster represents a real meeting.

In the replacement condition an enrolled speaker talks before and after the target but another speaker takes over inside it. The full-window method made 30 wrong calls in 31 assignments. Comparing energy and leakage locally still yielded 28 wrong calls in 29 assignments. Do not attach a name to an overlapping word based only on the context.

[Rechecking identity **inside** the target](https://github.com/fire17/ChronicleAtlas/actions/runs/50748052098) compares both CAM++ and TitaNet over two aligned views. The strict crop requires the same 0.43 cosine and 0.105 margin as the longer window. The relaxed crop uses 0.32 and 0.06. Both require the long-window result and the local acoustic checks to agree. The same examples informed the change.

| Condition | Context alone, correct / wrong | Strict crop, correct / wrong | Relaxed crop, correct / wrong |
| --- | ---: | ---: | ---: |
| Later speaker enters | 44 / 0 | 4 / 0 | 15 / 0 |
| Continuous mixture | 40 / 0 | 9 / 0 | 24 / 0 |
| Quieter filtered 600 ms | 33 / 1 | 1 / 0 | 6 / 0 |
| Short 400 ms | 29 / 5 | 0 / 0 | 1 / 0 |
| Replacement 1.1 s | 1 / 30 | 1 / 0 | 1 / 0 |

This leaves only 15 or 47 assignments among 400 opportunities. The relaxed crop still gave a simultaneous pair to one of 40 alternating controls. Neither crop claimed the missing identity during the 40 gap controls, compared with 13 such errors before the local checks. Report misses together with false links. Keep experimental identities out of quotations.

## A small harmonic detector

A low-cost experiment looks for coexisting voiced sounds before spending CPU on separation. [Subharmonic summation](https://praat.org/manual/Sound__To_Pitch__shs____.html) and [Klapuri's multipitch work](https://www.ee.columbia.edu/~dpwe/papers/Klap06-multif0.pdf) are precedents. Our [implementation](harmonics.py) projects an equalized spectrum on 130 periodic functions, attenuates a first set of harmonic peaks and tests a second pitch. Each pattern must survive suppressing the other. A separate causal check requires three adjacent frames with similar estimates. Pitch is not a speaker identifier. Unvoiced speech, close pitches and simple frequency ratios can hide concurrency. Music can trigger it.

In the [initial AMI trial](https://github.com/fire17/ChronicleAtlas/actions/runs/50751646890), three single-microphone meeting excerpts at 60–240 seconds yielded 26,991 analysis frames. Only 1,939 contained overlapping reference speech. Latency is relative to each frame center. The 64 ms window needs 32 ms of later audio before a result is available. Batching can add more delay. The timer includes frame extraction and tracking. It excludes loading and decoding. Processing 540 s took 0.445 s on the hosted CPU with one BLAS thread. This is an offline vectorized measurement.

| Decision | Overlap detections | Total flags | Recall | Fraction of solo frames flagged |
| --- | ---: | ---: | ---: | ---: |
| Single frame ≥ 0.04 | 841 | 6,283 | 43.37% | 29.79% |
| Single frame ≥ 0.10 | 118 | 379 | 6.09% | 1.44% |
| Three frames ≥ 0.10 | 7 | 12 | 0.36% | 0.03% |
| Three frames ≥ 0.12 | 3 | 3 | 0.15% | 0% |

Reject the standalone rule. Three positive frames at the strictest nonempty threshold cannot establish field precision. Simulated harmonic tones pass the stream-equivalence check, which tests chunking and consistency only. [Corpus attribution](../speech/NOTICES.md#public-room-recording-evaluation).

## A small temporal classifier

The [second experiment](patterns.py) combines 16 band energies, 16 measures of spectral concentration, 8 pitch statistics and 26 periodicity bins. Five dilated temporal layers with 24 channels look back up to 62 frames. A 64 ms analysis window advances by 20 ms, yielding 1.304 s of waveform context. The 10,443 trainable scalars occupy 41,772 bytes at float32. That excludes feature tables, normalization, the active history and runtime. Consecutive packets are processed incrementally. The context does not grow with recording duration. A fresh session clears the history. No identity labels are emitted.

[Unit tests](test_patterns.py) compare gradients with finite differences and replay the same signal across several packet sizes. Public AMI SDM training shards 0–3 provided 913,413 frames from 29 recordings. Training uses a weighted three-class objective on contiguous excerpts, with the same random seed and update count for each run. Sessions stay separate. Evaluation uses three different recordings on validation shard 0 from seconds 60 through 240, measuring reference concurrency every 20 ms without a collar. The held validation set has 1,267 positive frames out of 26,991. Adjacent frames are dependent. This table is exploratory and reuses a validation set. It does not establish accuracy on new rooms.

| Later audio beyond window end | Training shards | Features | Threshold | Precision | Recall | F1 | Solo frames flagged |
| --- | --- | --- | ---: | ---: | ---: | ---: | ---: |
| [100 ms](https://github.com/fire17/ChronicleAtlas/actions/runs/50753725352) | 0–1 | All | .70 | .212 | .236 | .223 | 4.99% |
| [0 ms](https://github.com/fire17/ChronicleAtlas/actions/runs/50754033941) | 0–3 | All | .60 | .331 | .253 | .287 | 2.86% |
| [100 ms](https://github.com/fire17/ChronicleAtlas/actions/runs/50754039508) | 0–3 | Energies | .60 | .123 | .253 | .166 | 10.20% |
| 100 ms | 0–3 | Energies and concentration | .60 | .158 | .154 | .156 | 4.66% |
| 100 ms | 0–3 | All | .60 | .350 | .274 | .307 | 2.85% |
| [200 ms](https://github.com/fire17/ChronicleAtlas/actions/runs/50754045137) | 0–3 | All | .60 | .364 | .303 | .331 | 2.96% |
| [100 ms](https://github.com/fire17/ChronicleAtlas/actions/runs/50754284219) | 0–3 | Vary gain and slope during training | .50 | .361 | .332 | .346 | 3.30% |
| 100 ms | 0–3 | Relative energy in each band | .60 | .437 | .394 | .415 | 2.84% |

[Relative energy](pattern_scale.py) subtracts two running log spectra, one with a 12-frame time scale and another with 200 frames. It initializes with the current observation. This reduces sensitivity to fixed channel gain. The relative model has 10,827 weights due to the extra 16 inputs. [Streaming checks](test_scale.py) test offsets and the lack of leakage from later samples. The reference measurement uses four frames per inference call. A call can wait an additional 60 ms for its block, plus the 32 ms from frame center to window end. The final missing frames count against recall.

The comparison on six additional rooms freezes the 100 ms relative version at .60. The reference segmenter uses two-second updates with up to two seconds of past audio. The two models have different temporal budgets. Neither the training procedure nor a trained network is installed on the phone. The temporary training job discards its parameters.

[Results on the other two validation shards](https://github.com/fire17/ChronicleAtlas/actions/runs/50754643561) for the 100 ms version, three new excerpts in each row. A union flags when either model fires. Agreement requires both. Precision and recall count 20 ms frames at the same centers for all rules.

| Shard | Rule | True flags / total flags | Recall | F1 | Solo frames flagged |
| --- | --- | ---: | ---: | ---: | ---: |
| 1 | Relative | 335 / 672 | .230 | .315 | 2.11% |
| 1 | Segmenter | 642 / 783 | .441 | .574 | 0.86% |
| 1 | Union | 783 / 1,241 | .538 | .581 | 2.84% |
| 1 | Agreement | 194 / 214 | .133 | .232 | 0.13% |
| 2 | Relative | 192 / 981 | .321 | .243 | 3.71% |
| 2 | Segmenter | 273 / 521 | .457 | .488 | 1.20% |
| 2 | Union | 321 / 1,284 | .537 | .341 | 4.55% |
| 2 | Agreement | 144 / 218 | .241 | .353 | 0.35% |

The small model processed 1,080 s in 3.42 s. The segmenter took 5.50 s on the same hosted runner. Independently triggered alerts recovered missed overlap but raised the solo false-positive rate on both shards. Agreement missed 1,716 of 2,054 positive frames across those excerpts. Keep both combinations experimental. The 100 ms model has no authority to assign a name.
