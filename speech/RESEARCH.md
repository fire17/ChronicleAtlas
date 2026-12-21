# Speech research record

## Selection rationale

For the first implementation the short recording block, decoder and speaker tracker are separable. The decoder produces untouched ASR hypotheses while the diarizer keeps simultaneous speaker intervals. Each interval can be revised without rewriting the original quotation. A caller can switch the model, introduce a review pass, and retain both versions. ASR can hallucinate, and agreement between models alone cannot establish truth.

| Candidate | Intended use | Known limits and evidence |
|---|---|---|
| [Whisper](https://github.com/openai/whisper) via [faster-whisper](https://github.com/SYSTRAN/faster-whisper) | Multilingual transcription with token times on a local computer | The [language inventory](https://github.com/openai/whisper/blob/main/whisper/tokenizer.py) includes Hebrew, Arabic and English. Accuracy varies by model and language. Language switching within an utterance needs explicit evaluation. |
| [sherpa-onnx](https://k2-fsa.github.io/sherpa/onnx/speaker-diarization/models.html) with [pyannote segmentation 3.0](https://huggingface.co/pyannote/segmentation-3.0) and [WeSpeaker](https://github.com/wenet-e2e/wespeaker) | CPU ONNX deployment on desktop and phone with a shared model family | A segmentation context covers ten seconds and at most three distinct local voices, with up to two simultaneous voices per frame. The session tracker joins local clusters across windows. |
| [pyannote Community-1](https://huggingface.co/pyannote/speaker-diarization-community-1) | Candidate offline review pass with both overlapping and exclusive timelines | CC BY 4.0 model with gated acquisition. The exclusive view may aid text alignment but would remove evidence of overlap if stored alone. No automated license acceptance. |
| [Reverb v1](https://huggingface.co/Revai/reverb-diarization-v1) | Alternative segmentation model | Original card is gated with a separate license. Reported relative WDER gains use a different test mix. Not selected for automatic acquisition. |
| [NVIDIA Nemotron 3 Diarization](https://huggingface.co/nvidia/Nemotron-3-Diarization) | Alternative native streaming pass with an arrival-ordered speaker cache and up to eight speakers | The model card's buffer latency excludes compute. A [native CLI](https://github.com/NVIDIA/NeMo-Speech.cpp/blob/v0.3.1/docs/cli.md#diarize-audio) can run the Q8 model locally. Compare at equal ASR timestamps, with the same clips and no enrolled identities. |

## What we measure

- **Link F1** is pairwise F1 on synthetic cluster observations. A true pair belongs to the same generated source. A predicted pair shares a known assigned ID. Skipped items reduce recall. False-link rate counts incorrect pairs among predicted pairs. Coverage counts assigned observations. An empty assignment can never win by abstaining.
- **Duration error** uses a single maximum-overlap speaker permutation for the entire file. Missed speech, false alarms and identity confusion are divided by total reference speaker-time. Overlaps count every active speaker. The collar is zero. Unknown labels receive no identity credit. The generated mixes estimate speech boundaries from trimmed clip edges and retain internal pauses. These DER figures are diagnostics and cannot be compared directly with published gold-annotated corpora.
- **Word attribution** counts ASR words whose midpoint falls within one reference interval. It excludes overlap and gap midpoints. Coverage, mistakes among assigned words and correct fraction of eligible words are separate. This tests attribution, not whether the recognized word was lexically correct.
- **WER** uses case-folded word sequences with punctuation removed. Insertions, deletions and substitutions count. Serial WER on overlapping mixtures is sensitive to reference order. **RTF** divides measured inference seconds by audio seconds. Model acquisition and initialization are excluded unless specified.
- **Acceptance** requires independent seeds and recorded speech alongside the public development fixtures. A tuned result on the same examples is exploratory. Evaluate with a new held-out split before promoting a policy. Zero observed mistakes on a toy set do not imply zero false positives.

## Experiments

### 01 · Separating similar voices

The initial reference replaced a matching prototype with its latest observed vector. It fragmented recurring speakers when a noisy clip displaced a clean prototype. A conservative rolling prototype improved the public seed. Broader development testing exposed an opposite failure. If two related clusters competed for the first ID, the second could be refused its own profile for minutes and later be merged into the first.

The revised policy compares an incoming cluster against the clean, occupied observation in the same window and separately against previously enrolled profiles. The public sweep uses seeds 1–16 and lengths 40, 180 and 750 windows. The values below are macro means over 48 generated sessions. The first two prototyping policies can be reproduced from the history around [the registry change](https://github.com/fire17/ChronicleAtlas/commit/ca54196).

| Policy | Pair F1 | False-link rate | Coverage |
|---|---:|---:|---:|
| Last observation | 0.466514 | 0.065992 | 1.000000 |
| Initial rolling prototype | 0.810098 | 0.066040 | 0.825280 |
| Competing tracks handled separately | 0.916749 | 0.000000 | 0.904266 |

### 02 · A failed synthetic dialogue

[First real model run](https://github.com/fire17/ChronicleAtlas/actions/runs/50719412871) emitted only one profile for two eSpeak voices despite full word coverage. [Window and clustering experiments](https://github.com/fire17/ChronicleAtlas/actions/runs/50719760922) left the voices merged. Splitting on low energy reduced estimated false speech from 2,503 to 68 ms, while speaker confusion remained 5,477 ms. A [pitch and embedding probe](https://github.com/fire17/ChronicleAtlas/actions/runs/50720136352) abstained. The two nominal voices shared unusually close pitch and acoustic embeddings. A single-voice control had similar pitch variation. None of these probes justify forcing a speaker split.

### 03 · Two sets of recorded readers

[Public reader experiment](https://github.com/fire17/ChronicleAtlas/actions/runs/50720283040) used eight LibriSpeech readers in two groups, with clean and overlapping mixtures per group. A third speaker leaves partway through each recording. The stress mixtures introduce a quieter, filtered fourth voice and additive noise. Files last about 46–51 seconds. No room recording or phone inference is involved. These are English read-speech mixtures with estimated speech boundaries.

| 24 s decoder blocks, Whisper tiny | Estimated DER | Profiles / expected | Correct / assigned / eligible words |
|---|---:|---:|---:|
| Group 1 clean | 20.07% | 3 / 3 | 112 / 123 / 127 |
| Group 1 stress | 16.06% | 4 / 4 | 124 / 125 / 132 |
| Group 2 clean | 5.42% | 3 / 3 | 128 / 128 / 131 |
| Group 2 stress | 14.20% | 3 / 4 | 112 / 119 / 127 |

At 12 seconds the second stress case had 22 errors among 121 assigned words. At 24 seconds that fell to 7 among 119. Other cases moved differently. Group 1 clean went from 0 errors at 85.96% coverage to 11 at 96.85% coverage. Keeping uncertainty visible matters. Remaining tests include domain shifts, actual device microphones, long absences, multilingual overlap and private, consented human annotation outside public CI.

### 04 · Independent timing evidence and abstention

[Nemotron trial](https://github.com/fire17/ChronicleAtlas/actions/runs/50720928253) compared two native buffering presets to the same Whisper tiny word times. The larger buffer found the quiet fourth reader in group 2 stress and lowered estimated DER from 14.20% to 4.75%. In group 1 clean the fraction of wrong speaker assignments rose from 8.94% to 30.89%. Neither native preset reliably replaced the first recognizer.

[Cross-check](https://github.com/fire17/ChronicleAtlas/actions/runs/50721956392) aligns anonymous IDs by time and declines to attribute words where independent evidence is weak. The same policy then ran on [12 additional readers](https://github.com/fire17/ChronicleAtlas/actions/runs/50722548229) in three new groups with the same two conditions per group. All estimates exclude overlap and gap midpoints. An abstention keeps the text and removes its proposed speaker. Linguistic correctness is outside this metric.

| Mixtures | Eligible words | Policy | Assigned | Incorrect | Coverage |
|---|---:|---|---:|---:|---:|
| Initial four | 514 | Primary | 497 | 19 | 96.69% |
| Initial four | 514 | Streaming agreement | 433 | 0 | 84.24% |
| Additional six | 747 | Primary | 701 | 33 | 93.84% |
| Additional six | 747 | Streaming agreement | 658 | 0 | 88.09% |
| Additional six | 747 | Larger-buffer agreement | 657 | 0 | 87.95% |

These estimates have substantial dependence between words from the same reader and recording. Both methods shared the same failure on the eSpeak pair, despite agreement. Twenty-one of the 39 words there retained an incorrect assignment. Independent models can share blind spots. The corroboration pass is opt-in.

### 05 · Detecting language changes

Use [FLEURS](https://huggingface.co/datasets/google/fleurs) public development recordings for ASR only. [The collection paper](https://arxiv.org/abs/2205.12446) describes crowdsourced readings of supplied sentences. These tests do no voice matching or name inference. Each batch takes six distinct phrases per language from the 3.5–6.5 s duration range in table order. Each of the six language permutations occurs once with a 600 ms inserted pause between phrases. Switching language here also switches recording and usually speaker. Real multilingual conversation can switch mid-sentence without any pause.

The [first run](https://github.com/fire17/ChronicleAtlas/actions/runs/50721100245) showed that detecting a language for each pause-delimited clip can substantially reduce text errors, at additional inference cost. Scoring applies NFKC, case folding, combining mark removal and alphanumeric tokenization. CER omits spaces. Scores use beam one and a fixed temperature of zero. The CLI defaults differ. ASR output remains intact.

| Batch | Model | One-pass WER | Split WER | One-pass CER | Split CER |
|---|---|---:|---:|---:|---:|
| First | base | 92.21% | 61.90% | 78.70% | 29.75% |
| First | small | 95.67% | 43.29% | 86.78% | 20.57% |
| [Alternate](https://github.com/fire17/ChronicleAtlas/actions/runs/50721900438) | small | 84.00% | 29.78% | 78.48% | 11.47% |
| Alternate | large-v3 | 82.67% | 15.11% | 76.87% | 4.93% |
| Alternate | turbo | 80.44% | 14.22% | 74.41% | 4.74% |

In the alternate 225-word set, split recognition required 19 model calls instead of six. CPU RTF rose from 0.21 to 0.57 with small and from 0.84 to 2.34 with large-v3. On 81 Hebrew words with language specified, WER was 50.62% for small, 23.46% for large-v3 and 19.75% for [ivrit-turbo](https://huggingface.co/ivrit-ai/whisper-large-v3-turbo-ct2). The specialist's score on six clips motivates a separate dispatch experiment. A model's language probability is a model score without a calibration guarantee.

### 06 · Simultaneous speakers

[Known-overlap probe](https://github.com/fire17/ChronicleAtlas/actions/runs/50722397339) summed two independent English LibriSpeech voices at the start of each of four clips. [MossFormer2](https://huggingface.co/alibabasglab/MossFormer2_SS_16K) separated each mixture. The same tiny recognizer decoded the mixture and each output channel. The error metric minimizes summed word errors over the two possible speaker orders and divides by total reference words. The mixture supplies one transcript plus an empty second transcript.

Over 131 reference words, permutation-minimized WER fell from 79.39% to 9.92%. Scale-invariant signal-to-distortion ratio gains ranged from 17.6 to 23.8 dB. The separate channel assignment diagnostic used a different clean clip per reader as a prototype and assigned all eight channels correctly. No dual-energy output passed the gate on four solo controls. This small trial supplies the overlap window, the speaker count and clean comparison clips. A streaming recording supplies none of them. The separation step alone cost 2.49–2.59 times audio duration on that CPU runner. Restricting this to opt-in review of short overlaps protects the real-time path.

### 07 · Detected overlap with a delayed second source

[Six new pairs](https://github.com/fire17/ChronicleAtlas/actions/runs/50723267350) included three second voices delayed 350 ms at equal peak levels and three delayed 1,000 ms at half amplitude with added noise. The fixed detector triggered on all six pairs and none of six solo controls. Its two-voice intervals covered 90.89% of the estimated overlap, with 99.76% precision. Neither reference nor predictions use hand-labeled speech boundaries.

Whole-clip separation yielded 20 errors on 201 words (9.95% permutation-minimized WER). Direct decoding of the mixture yielded 361 errors on the same 201 words (179.60%). Insertions can drive WER above 100%. The score for quieter second voices was 16.09% after separation, compared with 5.26% at similar levels. The separation-only CPU RTF was 4.45. With independent clean comparison recordings, 10 of 12 channels received labels, all 10 correct. Under the actual local review policy there were 157 emitted words across the six clips and no confident speaker labels. The full-clip WER cannot be applied to this local review output, whose time windows differ.

### 08 · Dispatching language specialists

[Routing trial](https://github.com/fire17/ChronicleAtlas/actions/runs/50723537297) used 209 new FLEURS words in six trilingual sequences, trimmed by amplitude. Whisper small detects language. A prediction needs at least 1.2 seconds, a score of 0.75 and a 0.20 lead to request a language-specific decoder. The routes use ivrit-turbo for Hebrew, large-v3 for Arabic and small for English. For any abstention, small transcribes automatically. The wrong-language metric counts duration of source clips covered by an incorrect forced language, divided by all forced duration. It excludes the inserted gaps.

| Inserted pause | Policy | WER | CER | Wrong forced duration | CPU RTF |
|---|---|---:|---:|---:|---:|
| 600 ms | small split | 33.01% | 13.92% | — | 0.515 |
| 600 ms | specialist split | 11.96% | 7.34% | 5.30% | 1.370 |
| 600 ms | specialist rapid | 11.96% | 7.34% | 5.30% | 1.410 |
| 120 ms | small split | 35.89% | 19.09% | — | 0.553 |
| 120 ms | specialist split | 19.14% | 14.24% | 7.98% | 1.297 |
| 120 ms | specialist rapid | 14.35% | 8.41% | 5.75% | 1.541 |

Strong scores can hide two languages in a single analysis clip. The rapid strategy considers pauses of 128 ms or more and keeps at least two seconds per cut when possible. It remains an explicit choice. Neither switch timing nor transcription speed on a phone follows from these CPU measurements.

### 09 · Speaker encoders and linked identities

[Open-set comparison](https://github.com/fire17/ChronicleAtlas/actions/runs/50724326017) used one independent clean reference recording per enrolled reader. A query appeared once against a gallery containing its reader and once against one where the reader was absent. Conditions included clean speech, reduced bandwidth and bit depth, low-level speech with added noise, 720 ms and 1,100 ms excerpts, and interruption by a quieter second voice. Each louder reference in the interruption condition supplies the expected label for this isolated benchmark. The live worker separately abstains on detected overlaps.

Threshold and margin were chosen on eight readers for maximum recall subject to zero observed false links. The operating points were then evaluated on 12 different readers. Scores average normalized speaker cosines in the combinations. A closer raw match alone cannot determine whether the voice is absent from the gallery.

| Encoder | Cutoff / margin | Known and correct / 72 | False links to 72 absent voices | Encoder RTF |
|---|---|---:|---:|---:|
| WeSpeaker fixed | 0.50 / 0.10 | 34 | 0 | 0.0172 |
| WeSpeaker tuned | 0.42 / 0.20 | 47 | 2 | 0.0172 |
| CAM++ tuned | 0.32 / 0.20 | 58 | 0 | 0.0106 |
| TitaNet-S tuned | 0.32 / 0.20 | 48 | 6 | 0.0077 |
| WeSpeaker + CAM++ tuned | 0.34 / 0.20 | 53 | 2 | — |
| All three tuned | 0.30 / 0.16 | 56 | 4 | — |

[Full clustering comparison](https://github.com/fire17/ChronicleAtlas/actions/runs/50724983073) then held ASR output fixed on 12 further readers, with no known turn boundaries. All methods produced 19 profiles for 21 expected across six mixtures. WeSpeaker correctly attributed 675 of 718 eligible words at estimated DER 12.39% and diarization RTF 0.0985. CAM++ and TitaNet-S each correctly attributed 674 words at DER 12.61% and cost 0.0657 and 0.0562 RTF respectively. Fusion increased compute and retained WeSpeaker's results. Two quiet stress voices remained unrepresented. Changing CAM++ linking thresholds made no difference to the complete trial. The production CLI keeps the original thresholds and exposes alternative backends explicitly.

### 10 · Short interruptions and self-match bias

Each synthetic dialogue inserts an isolated 320, 640 or 1,100 ms excerpt. One condition uses a previously unseen reader, another uses a familiar reader, and a control plays a tone or noise. Half the cases use a lower level, shorter surrounding pauses and background noise. The denominator for a false link is total duration of the unseen reader's excerpt. A retained event requires detected activity over at least half of it and false attribution over at most a tenth. An unknown result is acceptable. No lexical accuracy claim follows from an activity test.

A second check combines local signal power with [Silero VAD](https://github.com/snakers4/silero-vad), then compares the isolated excerpt to its longer assigned track. The [first test](https://github.com/fire17/ChronicleAtlas/actions/runs/50723944660) reduced false links from 98.74% to 30.22%. False activation on the non-speech controls stayed at 18.91%. [Further readers](https://github.com/fire17/ChronicleAtlas/actions/runs/50724326013) exposed a failure on every 1,100 ms interruption. A suspected cause was comparing a snippet to an embedding that included the snippet itself. [Removing all such snippets and nearby audio](https://github.com/fire17/ChronicleAtlas/actions/runs/50724736765) from the reference improved the same batch. The opt-in guard uses this independent comparison.

| Batch | Policy | Retained events | False-link duration | Familiar duration correct |
|---|---|---:|---:|---:|
| Additional | Primary | 1 / 36 | 96.15% | 89.03% |
| Additional | Original comparison | 20 / 36 | 61.25% | 85.14% |
| Additional | Independent comparison | 27 / 36 | 26.22% | 86.44% |
| [Third](https://github.com/fire17/ChronicleAtlas/actions/runs/50725155750) | Primary WeSpeaker | 0 / 36 | 99.28% | 80.62% |
| Third | Independent WeSpeaker | 26 / 36 | 19.84% | 78.03% |
| Third | Independent CAM++ | 26 / 36 | 22.17% | 74.15% |
| Third | Independent WeSpeaker + CAM++ | 26 / 36 | 21.59% | 76.74% |

On the third batch the WeSpeaker guard added 0.0088 RTF. None of those non-speech controls triggered activity. Control outcomes varied considerably between batches. Short replies from a known speaker can still lose their labels. The guard does not create a new persistent identity.

### 11 · Arabic decoder check

[Forced-language trial](https://github.com/fire17/ChronicleAtlas/actions/runs/50725155742) scored 12 further FLEURS readings with 127 Arabic words. Multilingual small had WER 31.50%, multilingual turbo 7.09%, the Arabic small fine-tune 59.06% and Arabic turbo fine-tune 39.37%. The two specialized weights remain restricted to the research comparison. These numbers cannot establish accuracy on other dialects or spontaneous conversation.

### 12 · A bounded overlap detector

The [published pyannote segmentation model](https://huggingface.co/pyannote/segmentation-3.0) labels each frame with a probability over seven possibilities. One class is empty, three involve a single local speaker and three involve pairs. The sum of the last three class probabilities gives an identity-free overlap score. The [sherpa-onnx export](https://github.com/k2-fsa/sherpa-onnx/blob/master/scripts/pyannote/segmentation/export-onnx.py) gives the frame spacing and receptive field. The detector uses 10 ms interpolation, 0.50 onset, 0.35 offset, a 120 ms bridge for brief dips and a 180 ms minimum event. Local speaker slot numbers cannot be treated as identities across calls.

This study draws on [powerset segmentation](https://www.isca-archive.org/interspeech_2023/plaquet23_interspeech.html), [overlap-aware rolling diarization](https://arxiv.org/abs/2109.06483), and [DIART inference optimization](https://arxiv.org/abs/2408.02341). It measures a different task from [verification against a registered target](https://arxiv.org/abs/2608.17972). There is no user enrollment in these tests.

The experimental [stream](pulse.py) accepts 2 s blocks. One policy uses no history. A second keeps 2 s of previous audio and analyzes both parts together. A third rechecks a block with up to 4 s of preceding audio only when at least 120 ms of scores are ambiguous or overlap reaches the leading edge. The 10 s policy uses the original training duration for comparison. Shorter contexts are experimental. No future block participates in the posterior estimate. Hysteresis delays final event boundaries.

The reference pipeline processes 24 s of audio with full clustering, then discards identity labels for comparison. Timing that full pipeline against overlap-only inference cannot establish a speedup for speaker identification. Inference RTF excludes file I/O, loading and initialization. Hosted Linux CPU time cannot establish handset power consumption. Activity truth comes from estimated source clip intervals. The scenes include a second voice for 320, 650, 1,100 and 2,000 ms at different positions, plus single-voice, tone, noise and silence controls. An event is recovered if a detected interval or combination covers at least half its duration. A false event has no intersection with a reference event.

[Initial trial](https://github.com/fire17/ChronicleAtlas/actions/runs/50726310393) used eight readers and 64 overlap events. The [frozen comparison](https://github.com/fire17/ChronicleAtlas/actions/runs/50726603673) used twelve other readers and 96 events.

| Policy | Initial F1 | Additional F1 | Additional events recovered | Additional false events | Additional CPU RTF |
|---|---:|---:|---:|---:|---:|
| Full diarizer projected to overlap | 0.7349 | 0.7022 | 60 / 96 | 0 | 0.1217 |
| 10 s direct | 0.7567 | 0.8385 | 81 / 96 | 1 | 0.0027 |
| 2 s direct | 0.6733 | 0.7492 | 68 / 96 | 2 | 0.0027 |
| 2 s plus previous 2 s | 0.7431 | 0.8146 | 80 / 96 | 0 | 0.0052 |
| Selective second look | 0.7347 | 0.8030 | 79 / 96 | 2 | 0.0063 |

On the additional set, rolling 2 s evidence improved overlap duration recall from 59.53% to 79.57%. Precision fell from 85.58% to 83.45%. Even without a separate false event, extending a real event into solo time produces false-positive duration. The selective approach spent extra compute on 140 of 299 blocks. It offered no advantage here.

### 13 · Longer speaker context

[Sixteen mixtures](https://github.com/fire17/ChronicleAtlas/actions/runs/50725795989) tested whether a recording boundary splits a quiet speaker across adjacent clusters. Whisper tiny word timing stayed fixed. The original 24 s block and 0.50 clustering threshold yielded estimated DER 15.23%, 51 of 56 expected profiles, and 64 wrong assignments in 1,889 assigned words out of 1,987 eligible words. Grouping up to three blocks and using a 0.62 clustering threshold produced DER 12.30%, 54 profiles and 18 wrong assignments in 1,881 assigned words. RTF rose from 0.1697 to 0.2182. The 0.38 threshold matched the total expected profile count but worsened DER to 28.12%. Counts cannot determine whether an ID is correct. These results come from a small parameter search and require validation before deployment.

### 14 · Causal frame embeddings and speaker memory

[FASTDIAR v0.1.0](https://github.com/microsoft/fastdiar/tree/e7f9bbccf98865216f48a04868d74f1d53c8734e) small provides 192-dimensional speaker embeddings every 80 ms. The [CPU trial](https://github.com/fire17/ChronicleAtlas/actions/runs/50727063653) uses the official streaming implementation, two CPU threads, 320 ms input cadence, its default 960 ms clustering delay, and no whole-stream relabeling. Frame callbacks arrived a median of 1,120 ms and a 95th percentile of 1,280 ms of media after the corresponding frame ends. This excludes computation and the final flush.

The fourth batch contains eight previously unused readers in four simulated mixtures. DER includes overlap. For a single-speaker claim we separately score the fraction of solo duration assigned to one anonymous profile, incorrect duration among assignments and the fraction of concurrent speech presented as single-speaker speech. Overlap evidence can withhold an attribution, while the underlying diarizer and its DER are unchanged.

| Method | Estimated DER | Solo coverage | Wrong assigned | Concurrent time exposed | CPU RTF |
|---|---:|---:|---:|---:|---:|
| Native WeSpeaker | 22.65% | 83.87% | 4.93% | 53.94% | 0.1450 |
| FASTDIAR small | 26.03% | 91.93% | 16.19% | 100.00% | 0.0543 |
| FASTDIAR plus rolling overlap guard | 26.03% | 91.59% | 16.07% | 37.92% | 0.0592 |

The [upstream clustering code](https://github.com/microsoft/fastdiar/blob/e7f9bbccf98865216f48a04868d74f1d53c8734e/fastdiar/clustering.py) retains a growing embedding matrix and additional history for online medians. At 12.5 frames per second, 192 float32 components per frame imply about 34.56 MB of vector payload per hour, excluding spare capacity and Python objects. A [bounded centroid experiment](https://github.com/fire17/ChronicleAtlas/actions/runs/50727504222) used the same causal encoder and VAD with at most 48 anonymous profiles, 12 delayed frames and a capped pending queue. Replaying the upstream features and VAD through the new rule reproduced the new streaming decisions exactly. On the fourth batch the stored vector payload dropped from 417–449 kB per clip to 16.9–18.4 kB peak. Estimated DER worsened from 26.03% to 35.03% and solo coverage fell to 81.77%. This candidate remains experimental. There is no evidence here for deploying the replacement clustering rule.

### 15 · A failed noisy transition heuristic

The [noisy timing check](https://github.com/fire17/ChronicleAtlas/actions/runs/50725795804) used 6.5–9 s readings with sentence IDs disjoint from the earlier duration band. At a tolerance of 180 ms, the rapid language policy placed one correct boundary among twelve true changes in each condition. Adding acoustic pause screening and merging repeated language decisions placed none correctly. On the 120 ms gap set it reduced incorrect requested language duration among forced predictions from 27.62% to 18.93%, while correct requested duration over all speech slipped from 53.23% to 51.50%. The extra heuristic has no demonstrated net benefit.

### 16 · Single-pass rolling speaker evidence

The [direct-slot trial](https://github.com/fire17/ChronicleAtlas/actions/runs/50727931041) verified that the tested segmentation and WeSpeaker binaries matched the phone manifest digests. It computes a local speaker's activity by summing the powerset classes containing that slot. A slot index is meaningful only inside one model call. Each call uses up to two seconds of preceding samples and the current two or four seconds. Only the current portion is emitted. A clean single-slot interior supplies at most 2.4 seconds of audio for an anonymous identity comparison. The 48-profile cap is the same as the worker's. A previous ID may be reused only by the optional continuity experiment. A confirmed boundary-spanning slot and pitch continuity both have to agree.

The original and [additional reader tests](https://github.com/fire17/ChronicleAtlas/actions/runs/50728256887) compare delay, duration errors and compute with no ASR. All proportions in the table use time. “Wrong” is incorrect known assignment duration over assigned solo duration. DER includes overlap and counts unidentified speech as confusion.

| Group | Method | Profiles | DER | Solo coverage | Wrong | CPU RTF |
|---|---|---:|---:|---:|---:|---:|
| Initial | Native 24 s | 13 / 14 | 14.19% | 92.82% | 4.20% | 0.1370 |
| Initial | Direct WeSpeaker 2 s | 14 / 14 | 21.86% | 85.80% | 3.13% | 0.0342 |
| Initial | Direct CAM++ 2 s | 14 / 14 | 21.98% | 84.11% | 1.05% | 0.0236 |
| Initial | CAM++ 4 s, calibrated | 14 / 14 | 18.24% | 87.02% | 0.52% | 0.0151 |
| Additional | Native 24 s | 19 / 21 | 18.78% | 88.11% | 5.55% | 0.1743 |
| Additional | Direct WeSpeaker 2 s | 19 / 21 | 29.68% | 75.52% | 0.74% | 0.0419 |
| Additional | Direct CAM++ 2 s | 21 / 21 | 26.30% | 79.64% | 1.51% | 0.0263 |
| Additional | CAM++ 4 s, calibrated | 21 / 21 | 14.46% | 89.31% | 0.18% | 0.0188 |

The 4 s policy uses a 0.32 link threshold, 0.20 margin and 0.30 novelty threshold. At 2 s that calibration instead produced 17.66% wrong assignments on the initial batch. Pitch continuity saved 10 of 111 calls while nudging that error rate up to 17.79%. It stays disabled in the live probe. The best result on one group cannot be projected to a different room.

### 17 · Resolving an earlier unknown with a later observation

[Revisit trial](https://github.com/fire17/ChronicleAtlas/actions/runs/50728480511) reused the existing two-second history in the direct CAM++ policy. A slot must extend uninterrupted at least 650 ms into the new block. A correction needs at least 180 ms covering at least 65% of the earlier solo interval. Only the intersection can change. A previously known speaker can become unknown on conflict. Original overlapping intervals stay intact.

On the additional recordings the first-pass DER was 26.30% at 79.64% solo coverage and 1.51% wrong among assigned. Filling unknowns reached 17.14% DER at 88.86% coverage and 1.36% wrong. Withholding direct conflicts as well reached 17.24% DER at 87.75% coverage and 0.24% wrong. All three policies consumed the same neural output. The revision takes one extra block of input to become available. Scored with the original identity permutation, the additional group gained 22,481 ms correct, zero observed wrong solo assignments and 1,969 ms assigned outside solo speech. On the initial group the changes added 72 ms of wrong assignments. These are tentative interpretations.

### 18 · Android model stride

The [one-parameter approximation](https://github.com/fire17/ChronicleAtlas/actions/runs/50728256915) used the phone's pinned model bytes with one CPU thread, 24 kHz mono 48 kbps AAC and 704-frame rollovers. It reproduces the Android interpolation and anonymous profile rules with FFmpeg and Python on Linux. The [Kotlin API](https://github.com/k2-fsa/sherpa-onnx/blob/v2.0.4/sherpa-onnx/kotlin-api/OfflineSpeakerDiarization.kt) exposes the segmentation window shift. Changing it from 0.10 to 0.50 cut diarization RTF from 0.1579 to 0.0553. On stress cases wrong assignments increased from 3.60% to 12.98%. A shift of 1.00 was faster still, but overall wrong assignments rose from 7.43% to 13.30%. No default change is justified by that trial.

### 19 · Distant microphone meeting excerpts

[Room recording trial](https://github.com/fire17/ChronicleAtlas/actions/runs/50729006142) used the first three sessions in the pinned [AMI SDM test shard](https://huggingface.co/datasets/diarizers-community/ami/tree/8cdaae2eaf968f3b000b6eb1204ab9b8db006ed0/sdm), seconds 60–240 of each. The [AMI reference setup](https://github.com/pyannote/AMI-diarization-setup) derives speaker times from manual annotations. These numbers cover nine minutes with no UEM filter, no forgiveness collar and all annotated overlap. Sessions can share people or rooms. A fresh anonymous registry starts for each excerpt. CPU timing excludes file decoding and model initialization.

| Method | Profiles / expected | DER | Solo coverage | Wrong among assigned | Overlap F1 | RTF |
|---|---:|---:|---:|---:|---:|---:|
| Native WeSpeaker, 30 s | 5 / 11 | 66.84% | 41.47% | 3.37% | 0.6098 | 0.1598 |
| Direct WeSpeaker, 4 s | 14 / 11 | 69.34% | 46.94% | 12.91% | 0.6248 | 0.0194 |
| Direct CAM++, calibrated 4 s | 7 / 11 | 64.55% | 54.81% | 15.32% | 0.6248 | 0.0116 |
| Direct CAM++, 2 s with revision | 13 / 11 | 58.39% | 62.25% | 12.70% | 0.6384 | 0.0182 |

The raw rolling overlap detector reached F1 0.6339 and RTF 0.0068 on these excerpts. Short windows were fast on the runner, but the revised CAM++ labels were wrong during 60.10% of assigned solo speech on the third excerpt. The tracker misidentified or withheld 184.2 s of speaker time in total. Timing errors alone cannot explain that. A clean scripted mix is an unreliable guide to the risk of wrongly attributing a quote in a meeting.

### 20 · Repeated evidence for an ambiguous voice

[Room linking diagnosis](https://github.com/fire17/ChronicleAtlas/actions/runs/50729803686) repeated those three excerpts with cached, identical local observations. Real speaker labels were used only for scoring and cosine distributions. On the third excerpt, the bottom decile of same-speaker cosine scores was 0.369. The top decile of different-speaker scores began at 0.392. Close scores can represent different people.

The experimental reserve remembers at most 12 rejected observations for at most 60 seconds. Two matching observations must be at least two blocks apart to avoid counting the shared 2 s history twice. A sufficiently distinct pair can create a new profile. The reserve lifted coverage from 62.25% to 75.00%, reduced DER from 58.39% to 48.40% and reduced wrong assignments from 12.70% to 11.77%. On the third excerpt 33.10% of assignments were still wrong. Simply relaxing novelty from 0.34 to 0.44 reached 42.85% DER but generated 19 profiles for 11 expected. All these alternatives remain experimental. Adjusting to these three examples requires a new evaluation set before adoption.

### 21 · AAC input integrity and 4 s streaming comparison

The [first run](https://github.com/fire17/ChronicleAtlas/actions/runs/50728667967) is invalid. The harness reused a target path for subsequent FFmpeg encodes. A zero process exit code did not guarantee a new output. The corrected harness refuses an existing path, uses one path per mixture and checks decoded sample rate, duration, gain, priming delay, waveform similarity and uniqueness. Separate model instances receive the same immutable input. Both encoders must produce distinct vectors for the same probe and each run starts a fresh tracker.

[Corrected run](https://github.com/fire17/ChronicleAtlas/actions/runs/50729715126) used 20 more public LibriSpeech readers in ten scripted mixtures. The same ten mixtures were replayed at each rollover. All ten AAC byte sequences were unique. Minimum aligned correlation to the current source was 0.9752. The two direct models produced different timelines for 14 of the 30 comparisons. Agreement in a subset is possible because both use the same local segmentation, and some recordings pose little identity ambiguity.

| AAC frames | Method | DER | Solo coverage | Wrong among assigned | RTF |
|---:|---|---:|---:|---:|---:|
| 234 | Native | 22.58% | 83.27% | 3.89% | 0.0472 |
| 234 | Direct WeSpeaker | 19.29% | 85.68% | 2.82% | 0.0474 |
| 234 | Direct CAM++ | 19.66% | 84.50% | 2.14% | 0.0219 |
| 352 | Native | 22.95% | 87.87% | 9.43% | 0.2421 |
| 352 | Direct WeSpeaker | 17.55% | 88.08% | 3.46% | 0.0477 |
| 352 | Direct CAM++ | 19.57% | 84.77% | 2.14% | 0.0220 |
| 704 | Native | 21.66% | 83.40% | 3.30% | 0.3286 |
| 704 | Direct WeSpeaker | 18.83% | 85.41% | 2.13% | 0.0474 |
| 704 | Direct CAM++ | 19.68% | 84.43% | 2.16% | 0.0219 |

The 4 s CAM++ path used 114.2 ms at p95 for a full block with the 234-frame rollover. It was approximately 2.2 times as fast as the native path at 234 frames and 15 times as fast at 704 on this Linux runner. For the stress subset at 704 frames, wrong assignments increased from 2.74% to 3.16% with CAM++. These estimates omit codec, I/O and initialization costs. They provide no estimate of device temperature or battery use.

### 22 · Extra context at a fixed two-second cadence

[New recording trial](https://github.com/fire17/ChronicleAtlas/actions/runs/50730704146) used the next AMI SDM test shard, again its first three sessions at 60–240 s. Longer context preserves the two-second reporting cadence and the right to revise only the preceding block. Two controls distinguish the length of the segmentation input from the duration of the clean speech supplied to the speaker model. The bounded history check covers all 270 pushes per policy. New sessions may still include the same people or rooms.

| Input / clean cap | DER | Solo coverage | Wrong among assigned | Overlap F1 | RTF | p95 per block |
|---|---:|---:|---:|---:|---:|---:|
| 4 s / 2.4 s | 33.64% | 87.61% | 1.59% | 0.7302 | 0.0133 | 30.6 ms |
| 10 s / 2.4 s | 33.80% | 86.41% | 2.70% | 0.7022 | 0.0211 | 53.0 ms |
| 10 s / 6 s | 27.62% | 91.05% | 2.06% | 0.7022 | 0.0297 | 70.1 ms |

Additional segmentation history alone provided little benefit. The six-second clean cap improved coverage and DER while increasing the observed wrong fraction, reducing overlap recall and consuming over twice the processing time. The default live probe retains the short history. Combining rolling local segmentation with incremental clustering has precedent in [Coria et al.](https://arxiv.org/abs/2109.06483). Here the model receives concatenated solo speech interiors without changing its pooling layer.

### 23 · Independent native evidence on difficult excerpts

[Matched native comparison](https://github.com/fire17/ChronicleAtlas/actions/runs/50730223257) reused the first three AMI excerpts. Both [NeMo-Speech.cpp v0.3.1 presets](https://github.com/NVIDIA/NeMo-Speech.cpp/blob/v0.3.1/src/asr/diar/aosc_state.h) run a stateful stream. The larger preset uses 264 center frames and one right-context frame on an 80 ms grid. Its nominal input buffer is 21.2 s. The smaller preset uses 13 center frames and one right-context frame, or 1.12 s. The [Python model card](https://huggingface.co/nvidia/Nemotron-3-Diarization) lists a different set of recommended options. These numbers exclude compute time.

| Method | DER | Solo coverage | Wrong among assigned | Overlap exposed as solo | RTF |
|---|---:|---:|---:|---:|---:|
| Direct CAM++ 2 s, revised | 58.39% | 62.25% | 12.70% | 16.06% | 0.0251 |
| Same, with native large-buffer agreement | 58.39% | 43.58% | 0.01% | 7.08% | 0.0875 |
| Native small buffer | 27.88% | 80.43% | 1.77% | 40.55% | 0.7482 |
| Same, with native large-buffer agreement | 27.88% | 78.90% | 0.92% | 27.66% | 0.8106 |
| Native large buffer | 25.53% | 82.50% | 0.79% | 35.74% | 0.0624 |

Agreement masks suppress solo claims only. DER and the original anonymous speaker mapping stay fixed. Native timing includes a fresh CLI and model load per excerpt. Thread use differs. The large buffer reduced wrong assignments to 0.29% on the difficult third excerpt, but reported one speaker during 62.39% of concurrent speech there. Its main aggregate error was missed speech, 94.56 seconds. Combining reliable native IDs with better overlap evidence warrants a separate trial. None of the measured timings came from a phone.

### 24 · Native CPU cadence and delay

[Native stream trial](https://github.com/fire17/ChronicleAtlas/actions/runs/50731304292) used a [C ABI](https://github.com/NVIDIA/NeMo-Speech.cpp/blob/v0.3.1/include/nemo_speech/diar.h) stream per excerpt with 80 ms pushes and the first three AMI SDM sessions from the third test shard. Only the center chunk length changed within the larger-buffer preset. Durations are 180 seconds per excerpt. Raw lag counts the delay until the API first exposes each 10 ms frame. The serial simulation also adds measured inference time and queue delay on a single consumer. The final intervals were scored after flushing.

| Nominal input buffer | DER | Solo coverage | Wrong among assigned | Exposed overlap | Wall RTF | CPU s / audio s | Raw lag p95 | Serial p95 |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| 21.20 s | 17.81% | 85.76% | 0.46% | 39.72% | 0.0505 | 0.1982 | 20.15 s | 21.17 s |
| 8.08 s | 17.97% | 85.95% | 0.55% | 42.46% | 0.0832 | 0.3295 | 7.75 s | 8.39 s |
| 4.08 s | 19.36% | 84.82% | 0.96% | 41.64% | 0.1432 | 0.5685 | 3.95 s | 4.53 s |

The 8.08 s setting is a candidate for background review where the largest buffer would take too long. All three still reported one speaker during roughly two fifths of annotated overlap. These Linux numbers are independent of the Android JNI test.

### 25 · Suppress risky single-speaker claims using the same probabilities

[Overlap comparison](https://github.com/fire17/ChronicleAtlas/actions/runs/50731649457) applied two segmenters to a single native stream. The [v0.3.1 defaults](https://github.com/NVIDIA/NeMo-Speech.cpp/blob/v0.3.1/src/asr/diar/diar_pipeline.h) use 0.641 onset and 0.561 offset. The second pass uses 0.441 and 0.361 with all duration settings unchanged. Using its labels directly doubled wrong assignments on two additional recordings. Instead, the secondary intervals can mark suspected concurrent speech and withhold a primary solo claim there. A separate comparison uses the 2 s rolling pyannote overlap detector as the mask.

| Group | Solo policy | Coverage | Wrong among assigned | Exposed overlap | Overlap F1 |
|---|---|---:|---:|---:|---:|
| First three | Native | 81.85% | 0.80% | 33.65% | 0.5946 |
| First three | Lower thresholds only | 84.49% | 1.93% | 30.06% | 0.6799 |
| First three | Secondary native mask | 81.28% | 0.70% | 23.43% | 0.6799 |
| First three | Pyannote mask | 80.88% | 0.81% | 21.65% | 0.7163 |
| Two more | Native | 84.81% | 0.56% | 39.87% | 0.4879 |
| Two more | Lower thresholds only | 86.21% | 1.12% | 38.77% | 0.5021 |
| Two more | Secondary native mask | 84.62% | 0.56% | 31.58% | 0.5021 |
| Two more | Pyannote mask | 84.44% | 0.56% | 33.18% | 0.4705 |

The first three excerpts had 38.78 s annotated concurrency and the two additional excerpts only 3.74 s. The second native mask avoided 310 ms of exposed overlap in the additional group at a small coverage cost and without repeating inference. Overlap F1 uses the union of predicted concurrent speech and the mask. Raw speaker timelines stay available for review.

### 26 · From the native C API to Android

The [first NDK build](https://github.com/fire17/ChronicleAtlas/actions/runs/50732147585) checked the CPU JNI libraries for ARM64 and x86-64 at API 26, including 16 KiB ELF load alignment. The [first AVD check](https://github.com/fire17/ChronicleAtlas/actions/runs/50732553759) executed an x86-64 build through ART on API 33. The pinned 107,012,128-byte Q8 model processed a generated 12 s eSpeak signal in 150 input blocks. Initialization took 1.202 s. The first output came after 8.16 s of input and 12.618 s wall time from the start of paced playback. The longest push took 4.458 s and finishing took 1.829 s. A recorder thread cannot safely carry such bursts.

[Cross-implementation test](https://github.com/fire17/ChronicleAtlas/actions/runs/50733148553) compared 9,608 activity scores from Android with the official Linux C interface. Mean absolute deviation was 0.00003389 and maximum deviation was 0.01148. The anonymous activity and overlap flags agreed across all 12,000 whole milliseconds even after changing the Android input packet size. Both sides returned 1,201 frames, so the adapter clips output at actual captured duration. On the second AVD run the longest push was 7.843 s and inference RTF rose from 0.5262 to 1.0293. These are runtime and interoperability checks. A generated voice cannot establish diarization quality. Physical ARM64 throughput, memory pressure, battery life and installed-process behavior remain separate tests.

### 27 · Shorter native bursts and speaker-state cost

[Longer-state CPU study](https://github.com/fire17/ChronicleAtlas/actions/runs/50733475760) used the first three recordings in AMI SDM validation shard 0, seconds 60–240. These recordings had not been used in the preceding studies. Each variant consumed exactly the same samples through the Linux C API. Center frames, right context and speaker cache lengths are in 80 ms units. Productive calls return at least one new frame. Repeated p95 excludes the first productive call and final flush. The screen required a shorter repeated p95, at most one percentage point of DER or coverage degradation and at most half a point more wrong assignments.

| Center / right / cache | DER | Solo coverage | Wrong among assigned | Exposed overlap | RTF | Repeated p95 |
|---|---:|---:|---:|---:|---:|---:|
| 100 / 1 / 264 | 15.83% | 89.96% | 0.98% | 47.45% | 0.1071 | 909 ms |
| 50 / 1 / 264 | 17.22% | 89.94% | 2.34% | 52.36% | 0.1820 | 753 ms |
| 50 / 1 / 128 | 20.91% | 88.97% | 4.90% | 54.56% | 0.1069 | 439 ms |
| 50 / 4 / 128 | 20.88% | 89.90% | 5.81% | 54.74% | 0.1100 | 453 ms |

All three alternatives failed the quality screen. Halving the cache cut the repeated processing burst by approximately half, but the third recording had 18.97% wrong assignments with that policy. The 100 / 1 / 264 setting remains the default for this optional adapter. Overlap masking is evaluated separately from these raw baseline intervals.

### 28 · Android burst timing with repeated synthetic speech

[Matched AVD trial](https://github.com/fire17/ChronicleAtlas/actions/runs/50734120857) repeated the 12 s generated signal three times for each configuration. Each run used its own model and stream in the same Android emulator. Timing excludes initialization and includes the final flush. The serial queue uses observed inference time and simulated real-time packet arrivals. The fixed order and variable runner load limit inference about the cause of the timing differences.

| Center / right / cache | Packet | First input | Repeated median | Longest push | Flush | Wall RTF | CPU s / audio s |
|---|---:|---:|---:|---:|---:|---:|---:|
| 100 / 1 / 264 | 80 ms | 8.16 s | 3.63 s | 4.99 s | 5.64 s | 0.5149 | 0.5135 |
| 50 / 1 / 264 | 80 ms | 4.16 s | 2.68 s | 2.94 s | 7.95 s | 0.7251 | 0.8435 |
| 50 / 1 / 128 | 80 ms | 4.16 s | 1.95 s | 3.11 s | 3.17 s | 0.5546 | 0.5981 |
| 50 / 4 / 128 | 80 ms | 4.40 s | 2.51 s | 4.63 s | 4.40 s | 0.6335 | 0.6174 |
| 50 / 1 / 128 | 640 ms | 4.48 s | 1.62 s | 2.15 s | 2.68 s | 0.4035 | 0.5282 |

Smaller input packets do not guarantee shorter maximum blocking calls. The shortest median also depended on a compressed speaker cache that failed the independent quality screen. The default remains unchanged. A caller can reduce JNI call frequency without modifying the model configuration, subject to a separate parity check.

### 29 · Reusing verified weights inside one session

[First AVD validation](https://github.com/fire17/ChronicleAtlas/actions/runs/50734664244) and [repeated run](https://github.com/fire17/ChronicleAtlas/actions/runs/50735438746) processed 12 s of synthetic speech, then 2 s of silence, then the identical 12 s of speech. Between windows the engine reset its arrival-ordered speaker cache, raw frames, features and offsets. It retained verified model weights and at most six graph shapes. Both runs returned three distinct epoch IDs, zero silence activity, identical repeated speech spans and refused a new session token. Both matched the Linux reference on all 12,000 ms of activity and overlap flags.

| API 33 x86-64 | Verify and load | Reset | Open and review | Reset and review | Paced inference RTF |
|---|---:|---:|---:|---:|---:|
| First run | 414.68 ms | 0.983 ms | 7.890 s | 4.489 s | 1.1516 |
| Repeat | 1,182.52 ms | 1.437 ms | 10.455 s | 8.334 s | 0.8047 |

The warm reset avoids file verification and model initialization. It still pays the cost of every inference. The two full-review comparisons have fixed order and substantial timing noise. Keep the model private to one session and close it on withdrawal or session completion.

### 30 · Reducing API calls at fixed model geometry

[Packet trial](https://github.com/fire17/ChronicleAtlas/actions/runs/50735094446) used previously untested AMI SDM validation shard 1, the same 60–240 s range in its first three sessions. The 100 / 1 / 264 model configuration stayed fixed. An initial 160 ms packet followed by 1 s packets aligned deliveries with the observed 8.16 s first output boundary. Order rotated across recordings and every method got a fresh native stream per recording.

| Delivery | Calls in 9 min | Wall RTF | CPU s / audio s | Serial p95 |
|---|---:|---:|---:|---:|
| 80 ms | 6,750 | 0.0837 | 0.3308 | 8.399 s |
| 640 ms | 846 | 0.0838 | 0.3315 | 8.729 s |
| Aligned 1 s | 543 | 0.0837 | 0.3312 | 8.401 s |

All 432,024 raw scores per schedule matched exactly. Both threshold timelines were identical on all three recordings. DER was 26.00%, solo coverage 81.05%, and 0.64% of assigned solo speech was wrong. Fewer calls did not yield a measurable reduction in model compute here. The 640 ms schedule increased simulated delay.

### 31 · Reconnecting anonymous speakers after a reset

[Handoff trial](https://github.com/fire17/ChronicleAtlas/actions/runs/50735729811) used seconds 60–240 of the first three AMI SDM validation shard 2 recordings. We compared one continuous 180 s stream with artificial resets every 60 s. Both reset policies spent 9 s of extra input per boundary. One replayed the most recent audio. The other filled that duration with up to four distinct high-confidence solo excerpts of 2 s each and silence. The [speaker-tracing buffer](https://arxiv.org/abs/2006.02616) is a precedent for carrying selected acoustic context. This experiment feeds PCM and matches anonymous slot activity under a strict ambiguity rule.

| Policy | DER | Profiles / reference | Solo coverage | Wrong of assigned | Correct of solo | Overlap exposed | Wall RTF |
|---|---:|---:|---:|---:|---:|---:|---:|
| Continuous | 13.22% | 10 / 10 | 92.82% | 0.32% | 92.52% | 58.73% | 0.1077 |
| Recent tail | 43.60% | 10 / 10 | 65.52% | 5.84% | 61.70% | 47.49% | 0.1081 |
| Selected excerpts | 27.76% | 11 / 10 | 78.40% | 1.24% | 77.43% | 52.86% | 0.1080 |

The recent tail matched 6 of 14 candidate slots with 3 disputes. Selected excerpts matched 7 with 1 dispute. A disputed mapping withheld most of one later epoch. Only the third recording had eligible returnees who spoke earlier and were silent during the preceding 9 s. Of 9,210 ms of eligible solo speech, the continuous stream correctly assigned 7,352 ms, the recent tail 0 ms and selected excerpts 6,700 ms. These data are too sparse to estimate general return accuracy.

The excerpt bank retained at most 512,000 bytes of float32 audio compared with 576,000 for the recent tail. Both were ephemeral and scoped to one recording. Continuous state did best here and avoided the extra bank of voice samples. No replay policy was adopted.

### 32 · Android-like review on new public meeting excerpts

The [original attempt](https://github.com/fire17/ChronicleAtlas/actions/runs/50736154944) stopped before scoring. In the [corrected run](https://github.com/fire17/ChronicleAtlas/actions/runs/50736701628) even the version query for system FFmpeg failed when it inherited the Linux diarizer's bundled library path. Isolating the encoder fixed the conflict. Three fresh AAC outputs all had different hashes, and source correlations after delay compensation were 0.9864, 0.9980 and 0.9939.

This repeated the first three AMI SDM test shard 0 sessions over a new range of 240–420 s. Each was compressed to 24 kHz mono 48 kbps AAC and split at 704 ADTS frames. The [Linux approximation](app_trial.py) uses the Android projection and anonymous profile rules from commit [58d39c2](https://github.com/fire17/ChronicleAtlas/tree/58d39c2). It decodes the AAC once before splitting, so codec state at independent device file boundaries may differ. DER uses the underlying candidate tracks. Solo assertions suppress claims on a flagged overlap. All times exclude ASR, decoding, process startup and storage.

| Policy | DER | Profiles / reference | Solo coverage | Wrong of assigned | Correct of solo | Overlap exposed | Wall RTF |
|---|---:|---:|---:|---:|---:|---:|---:|
| Pyannote and WeSpeaker | 47.82% | 15 / 11 | 73.68% | 3.28% | 71.26% | 30.34% | 0.3256 |
| App review with native activity | 39.09% | 9 / 11 | 79.58% | 0.62% | 79.09% | 17.80% | 0.3982 |
| Native activity and WeSpeaker | 38.69% | 9 / 11 | 78.82% | 0.67% | 78.29% | 16.94% | 0.0947 |

The faster native-only path missed 137.81 speaker-seconds versus 88.20 under combined review. On the second recording only one anonymous profile appeared for three actual speakers under either native policy. Avoid treating low wrong rates among assignments as evidence that all speakers were identified.

Review fragmented the diarization timeline. Reusing its boundaries for a decoder requiring 300 ms would drop 152 short regions containing 23.70 annotated speaker-seconds, versus 21 regions containing 6.485 speaker-seconds under baseline. Simultaneous speakers count separately. The estimated number of longer decoder calls rose from 126 to 284. Keep decoder context and activity boundaries separate when the transcript provider supports word timestamps. These are scheduling diagnostics. No words were decoded in this study.

### 33 · Continuous acoustic state and anonymous identity

[Bounded replay](https://github.com/fire17/ChronicleAtlas/actions/runs/50737125324) reused trial 32's three AAC recordings across all three Android rollover lengths. Each row uses one profile mapping for each 180 s recording. Independent review repeats the app approximation. Continuous review keeps the native acoustic state across consecutive files for up to 95 s, with the original per-file WeSpeaker linker. Pinned slots keep the first eligible WeSpeaker assignment for the rest of the same epoch. The backlog variant waits for the epoch to end, then collects up to 8 s of the longest clean solo regions per slot for WeSpeaker. Each variant starts with an empty profile index at the beginning of a recording.

| AAC frames | Policy | DER | Profiles / reference | Correct of solo | Wrong of assigned | Exposed overlap | Wall RTF |
|---:|---|---:|---:|---:|---:|---:|---:|
| 234 | Independent | 49.40% | 12 / 11 | 72.57% | 0.98% | 11.23% | 0.0921 |
| 234 | Continuous | 50.02% | 10 / 11 | 72.71% | 0.07% | 10.08% | 0.1389 |
| 234 | Pinned | 33.12% | 9 / 11 | 83.72% | 0.62% | 19.87% | 0.1135 |
| 234 | Backlog | 31.70% | 7 / 11 | 81.82% | 0.35% | 20.16% | 0.1177 |
| 352 | Independent | 49.23% | 9 / 11 | 71.34% | 0.22% | 11.48% | 0.2680 |
| 352 | Continuous | 42.26% | 9 / 11 | 79.02% | 0.37% | 14.48% | 0.3229 |
| 352 | Pinned | 33.00% | 9 / 11 | 84.19% | 0.45% | 17.75% | 0.3047 |
| 352 | Backlog | 32.20% | 7 / 11 | 81.89% | 0.18% | 19.04% | 0.3080 |
| 704 | Independent | 39.09% | 9 / 11 | 79.09% | 0.62% | 17.80% | 0.3993 |
| 704 | Continuous | 37.10% | 11 / 11 | 80.31% | 0.87% | 18.16% | 0.4256 |
| 704 | Pinned | 32.83% | 9 / 11 | 83.81% | 0.81% | 19.67% | 0.4145 |
| 704 | Backlog | 32.58% | 7 / 11 | 81.67% | 0.19% | 19.07% | 0.4178 |

Continuous context alone did little for coverage at 234 frames. Reusing bindings made a larger difference there. Pinning also propagated errors. On the first recording at 352 frames the wrong fraction rose from 0.77% to 2.05%. All three backlog variants emitted two profiles for four reference speakers in the third recording. The same native slot number in a later epoch is insufficient evidence to connect two speakers. No strategy passed every quality and consistency concern.

The [study](room_epochs.py) retained at most one unresolved file between submissions. All 111 file timelines across 18 epochs agreed with their final replay at both native thresholds. The maximum additional media before release was 9.984 s, 15.019 s and 30.037 s for the respective sealed-file sizes. With one-second input packets the maxima were 9 s, 10 s and 5 s. These bounds describe activity release. They exclude computation and the backlog wait for identity pooling.

### 34 · Native Android epoch replay

[The emulator run](https://github.com/fire17/ChronicleAtlas/actions/runs/50737814296) fed a generated repeated voice using the decimated lengths of 234, 352 and 704 AAC frames. The three file results shared one epoch and exactly matched a separate replay of the joined 880,639 samples. The largest pending queue was one file. The score payload peaked at 176,128 bytes. The 55.04 s signal took 24.836 s of processing on API 33 x86-64. The test also confirmed a fresh epoch after a pause, terminal flush and refusal of a mismatched session token. This [standalone experiment](android-native/EPOCHS.md) is separate from production code and omits codec, recognition, storage, IPC and phone battery costs.

### 35 · Short interruptions in existing activity scores

[Short-overlap study](https://github.com/fire17/ChronicleAtlas/actions/runs/50738204043) measured 240–420 s in the first three recordings of AMI SDM test shard 1, then validation shard 1. These time ranges were new to these experiments. Each 90 s epoch started a fresh 100 / 1 / 264 stream. All variants retained the same candidate tracks, mapping and DER, adding a mask only to suppress a solo claim. The original mask includes overlap at the primary and secondary native thresholds. Three policies check the second-highest probability over 60 consecutive milliseconds, then extend confirmed events by 120 ms before and 40 ms after. The paired variant also requires a top-two sum of at least 1.10. The predeclared screen required a relative exposure reduction of 25%, a loss of no more than one point in both solo coverage and correct solo duration, and no higher fraction of wrong assignments.

| Group | Minimum second score | Solo coverage | Wrong of assigned | Exposed overlap | Exposed under 511 ms | Overlap F1 |
|---|---|---:|---:|---:|---:|---:|
| Screen | Original | 89.58% | 0.55% | 23.64% | 1,612 / 6,860 ms | 0.6930 |
| Screen | 0.441 | 89.57% | 0.55% | 22.96% | 1,342 / 6,860 ms | 0.6971 |
| Screen | 0.24 paired | 89.43% | 0.51% | 21.64% | 1,222 / 6,860 ms | 0.7033 |
| Screen | 0.24 | 88.86% | 0.50% | 18.69% | 1,062 / 6,860 ms | 0.7138 |
| Replication | Original | 84.70% | 1.34% | 32.17% | 131 / 4,310 ms | 0.5886 |
| Replication | 0.441 | 84.69% | 1.32% | 31.50% | 131 / 4,310 ms | 0.5925 |
| Replication | 0.24 paired | 84.54% | 1.34% | 31.95% | 131 / 4,310 ms | 0.5845 |
| Replication | 0.24 | 84.05% | 1.33% | 28.32% | 131 / 4,310 ms | 0.5745 |

All three policies failed the screen. The 0.24 variant reduced overall exposure by 21% and 12% relative, but lost precision on the replication group and recovered none of its remaining short exposures. It remains a research tool. The variant read 1,728,000 bytes of float32 payload per 540 s group. The Linux C ABI copied 1,728,192 bytes per group including extra final frames. On Linux its Python scan took 0.743 and 0.794 ms at the 95th percentile per packet of up to 8 s. The lookback is 180 ms of model scores. Device timing, cache traffic and total working memory remain unmeasured.

### 36 · A departing speaker, a newcomer and the original speaker's return

The [entry challenge](https://github.com/fire17/ChronicleAtlas/actions/runs/50739564893) used 40 LibriSpeech validation readers outside the previous set of 40 test readers. Five clean and five other sessions had four distinct readers each. The [fixed script](entry_fixtures.py) begins with three people, drops one after 30 s, then adds 320, 640 and 1,100 ms interjections from a fourth person, an overlapping entrance and sustained turns from that person. The original third speaker returns near the end. The runner used trimmed read speech, a filtered quieter phone-like channel for the first interjections, background noise, 24 kHz 48 kbps mono AAC and 234-frame rollovers. The source correlations ranged from 0.9598 to 0.9951. Inserted intervals approximate actual speech and can contain pauses. No natural conversation, physical phone, or verified word attribution is implied.

All four strategies use the same conventional pyannote activity evidence and WeSpeaker model. Independent review restarts native state at every file. Per-file linking carries native state for up to 95 s but estimates identity from each file. Pinned keeps the first eligible session identity for each native slot during the epoch. Supported requires fresh eligible evidence whenever a bound slot recurs. Its cosine to the stored profile must reach 0.42 and beat all other profiles by 0.05. Already-bound proposals leave profiles unchanged. All continuous variants use the same extracted observations, including their cost in timing.

| Group | Review | DER | Correct of solo | Wrong of assigned | Exposed overlap | Entrant assigned an opening profile | Departed ID used while absent | Correct return |
|---|---|---:|---:|---:|---:|---:|---:|---:|
| Clean | Independent | 24.97% | 82.24% | 1.10% | 8.74% | 0 ms | 42 ms | 12,710 ms |
| Clean | Per file | 21.18% | 86.81% | 0.17% | 21.28% | 278 ms | 26 ms | 6,952 ms |
| Clean | Pinned | 21.19% | 86.66% | 0.32% | 21.28% | 934 ms | 682 ms | 6,952 ms |
| Clean | Supported | 21.19% | 86.66% | 0.17% | 21.28% | 278 ms | 26 ms | 6,952 ms |
| Other | Independent | 28.04% | 79.08% | 0.18% | 22.88% | 350 ms | 0 ms | 7,008 ms |
| Other | Per file | 20.93% | 87.20% | 0.30% | 32.50% | 888 ms | 0 ms | 9,400 ms |
| Other | Pinned | 16.77% | 90.93% | 0.32% | 37.18% | 888 ms | 0 ms | 9,400 ms |
| Other | Supported | 17.06% | 90.64% | 0.32% | 37.18% | 888 ms | 0 ms | 9,400 ms |

DER uses the optimal one-to-one mapping over each complete recording. A separate scorer attributes an opening profile only when at least 1,000 ms of assigned solo speech during the first 30 s agrees with one speaker at least 80% of the time. This yielded all 15 expected opening speakers in each group. Per group there were 46,100 ms of entrant solo time, 332,150 ms of solo time during the third speaker's absence, and 13,000 ms of returnee solo speech. Each method emitted 20 profiles per group. The continuous per-file links showed no explicit slot-to-profile switches or ID reuse. Yet some intervals still put an established person's profile on a newcomer. A logical mapping check cannot guarantee that the model's slot is acoustically consistent.

The [conflicting-vector regression](tests/test_epoch_policy.py) verifies that a rejected proposal changes neither of the two existing profile vectors. The [emulator audit](https://github.com/fire17/ChronicleAtlas/actions/runs/50738908831) also rejected duplicate replies, risk-only proposals and incompatible assignments. Automatic pinning remains unsuitable for default use here despite the gains in correctly assigned duration.

### 37 · Temporal checks without adding speaker claims

[Matched veto study](https://github.com/fire17/ChronicleAtlas/actions/runs/50740888096) repeated trial 36's ten sessions and added six sessions with 24 previously unused validation readers. The new scripts begin 3,270 ms into the recording, shifting entrances and exits relative to file cuts. The checks can withhold solo claims but cannot create or relabel a speaker. All three use the supported policy's original tracks. Temporal alignment needs at least 600 ms of common solo time and a lead over competing mappings. Full replays each file in a fresh native stream. Existing uses the pyannote segmentation already obtained for the app approximation. Boundary uses 750 ms on each side of a sealed file join in an additional pyannote pass.

Raw DER scores the underlying candidates with overlap. Assertion DER additionally changes all masked labels to unknown, retains multiplicity and recomputes a single mapping over the recording. The latter penalizes withholding, including justifiable uncertainty about overlaps. The opening anchors for entrant contamination stay fixed across all veto variants, even if an additional mask would have removed them.

| Script | Policy | Raw DER | Assertion DER | Correct of solo | Wrong of assigned | Exposed overlap | Entrant on prior ID | Wall RTF |
|---|---|---:|---:|---:|---:|---:|---:|---:|
| Paired | Independent | 26.51% | 30.29% | 80.66% | 0.65% | 15.81% | 350 ms | 0.0814 |
| Paired | Supported | 19.12% | 22.66% | 88.65% | 0.24% | 29.23% | 1,166 ms | 0.1169 |
| Paired | Full | 19.12% | 28.37% | 82.99% | 0.13% | 15.69% | 344 ms | 0.1598 |
| Paired | Existing | 19.12% | 42.06% | 68.56% | 0.12% | 21.88% | 652 ms | 0.1169 |
| Paired | Boundary | 19.12% | 26.76% | 84.38% | 0.26% | 29.23% | 1,166 ms | 0.1174 |
| Shifted | Independent | 25.60% | 29.71% | 82.69% | 0.21% | 10.01% | 880 ms | 0.0806 |
| Shifted | Supported | 22.24% | 26.26% | 86.23% | 1.73% | 11.92% | 1,724 ms | 0.1147 |
| Shifted | Full | 22.24% | 29.55% | 82.84% | 1.40% | 9.67% | 526 ms | 0.1568 |
| Shifted | Existing | 22.24% | 38.46% | 73.49% | 1.54% | 11.92% | 19 ms | 0.1147 |
| Shifted | Boundary | 22.24% | 27.69% | 84.74% | 1.58% | 11.92% | 1,186 ms | 0.1152 |

The 1.5 s probe consumed at most 96,000 bytes of input samples per join, with Linux p95 times of 6.47 and 5.80 ms in the two groups. Full replay p95 was 452.30 and 438.20 ms. The shorter check left exposed overlap unchanged. Reusing existing activity cost less than 0.08 ms p95 but lost substantial coverage. A full check rescued some errors on both scripts. One shifted session still had 7.77% wrong assignments after a full check, with only two trusted opening anchors for three voices. Across all shifted sessions the supported index had 17 of 18 such anchors. Agreement on local timing does not guarantee a speaker retains the correct identity over time. No automatic veto was adopted.

### 38 · WeSpeaker preprocessing and near-identical vectors

The [crossed frontend diagnostic](https://github.com/fire17/ChronicleAtlas/actions/runs/50742468282) used the same 24 utterances from eight public LibriSpeech readers in separate jobs running sherpa-onnx 1.13.8 and 2.0.4. Three distinct clips per reader give 24 same-reader pairs and 252 different-reader pairs per condition. A SHA and URL check matched the current ResNet34 to the actual [Android manifest](../android/app/src/main/assets/voicepack.json). Both [current model files](https://github.com/k2-fsa/sherpa-onnx/releases/tag/speaker-recongition-models) declare 16 kHz, internal rescaling and `feature_normalize_type=global-mean`. Their [earlier counterparts](https://huggingface.co/csukuangfj/speaker-embedding-models/tree/a8055d6daef723a6a4ecf4de233708575bf4994f) are each 39 bytes shorter and lack the feature-normalization field. The workflow rejects unexpected metadata.

Sherpa's [model loader](https://github.com/k2-fsa/sherpa-onnx/blob/v2.0.4/sherpa-onnx/csrc/speaker-embedding-extractor-model.cc#L98-L104) defaults missing feature normalization to an empty string. Its [extractor](https://github.com/k2-fsa/sherpa-onnx/blob/v2.0.4/sherpa-onnx/csrc/speaker-embedding-extractor-general-impl.h#L69-L83) subtracts the per-feature mean over time only when the field requests it. The [older loader](https://github.com/k2-fsa/sherpa-onnx/blob/v1.13.8/sherpa-onnx/csrc/speaker-embedding-extractor-model.cc) used that rule too. Normalizing a final speaker vector to unit length does not perform this preprocessing.

| 3 s clean speech | Same median | Different median | Different p95 | Different max | Different ≥0.55 | Nearest correct |
|---|---:|---:|---:|---:|---:|---:|
| Phone ResNet34 | 0.7522 | 0.1231 | 0.3083 | 0.4051 | 0 / 252 | 100% |
| Earlier ResNet34 | 0.8016 | 0.4816 | 0.6758 | 0.7696 | 65 / 252 | 100% |
| Current ResNet293 LM | 0.7340 | 0.0600 | 0.2824 | 0.3851 | 0 / 252 | 100% |
| Earlier ResNet293 LM | 0.8154 | 0.5800 | 0.7691 | 0.8711 | 157 / 252 | 83.33% |

Both runtime versions reproduced these summary values to four decimals. With identical input filterbanks, direct ONNX runs of the corresponding current and earlier exports gave minimum paired cosine rounding to 1.0000 for all three feature recipes. Removing mean subtraction from the direct recipe raised the ResNet293 different-reader median from 0.0832 to 0.5401. Centered Hamming features gave 0.0798. The direct Kaldi frontend used default frequency limits while [Sherpa's defaults](https://github.com/k2-fsa/sherpa-onnx/blob/v2.0.4/sherpa-onnx/csrc/features.h#L28-L62) use a high cutoff 400 Hz below Nyquist. The direct control does not establish cross-frontend vector parity.

Clean three-second current ResNet34 took Linux RTF 0.0219, versus 0.1376 for current ResNet293 in the 2.0.4 job. With one second the current ResNet34 same-reader median was 0.5306. At 250 ms it was only 0.1597. Reducing gain 100-fold on three-second clean speech left the current phone median at 0.7522. Padding 250 ms of speech with silence to three seconds instead raised the *different-reader* median to 0.9613 and put 248 of 252 pairs at or above 0.90. Current ResNet293 reached 0.8946 and 115 of 252. Overwhelming quiet speech with the same seeded noise pushed all 252 different-reader pairs over 0.90 under both current models. A high cosine in these conditions is unreliable. Profile updates require actual speech support.

### 39 · Rejecting poor evidence before speaker enrollment

[The Kotlin signal test](https://github.com/fire17/ChronicleAtlas/actions/runs/50743825736) used the actual [JVM function](signal-guard/src/VoiceSupport.kt) with 24 utterances from the previous eight readers and 36 from twelve further readers. The function accepts 1–8 s of 16 kHz mono floats. It checks 20 ms frames for changing energy, sufficient active duration and positive lag-one correlation. Its threshold is relative to the recording level. The trial measured a simulated veto before profile enrollment and comparison. A rejection leaves any transcript and activity evidence intact.

| Conditions | Accepted / tested | Different-reader pairs reaching 0.55 | Remaining after veto |
|---|---:|---:|---:|
| Clean, 100-fold lower gain, 1 s at either gain, saturated, filtered, moderate noise | 420 / 420 | 1 | 1 |
| 250 ms alone | 0 / 60 | 0 | 0 |
| 250 ms padded to 3 s | 0 / 60 | 846 | 0 |
| Low speech under a common white noise waveform | 0 / 60 | 846 | 0 |
| Low speech under common filtered noise | 0 / 60 | 846 | 0 |
| Low speech under unrelated white noise | 0 / 60 | 846 | 0 |
| Low speech with a fixed tone | 0 / 60 | 0 | 0 |

Across 780 calls the median JVM time was 0.229 ms and p95 0.503 ms. This excludes JVM startup and packet transfer. Every same-reader pair reaching 0.55 in the seven ordinary conditions retained both observations. The short-clip rejection already follows from the phone's one-second minimum. Near-identical noise embeddings also occurred across independently generated noise samples. The test does not establish that varying interference, overlapping voices or whispered speech are distinguishable.

### 40 · Disagreements across files in one recording

[Session test](https://github.com/fire17/ChronicleAtlas/actions/runs/50742820065) repeated trial 37 and added two more clean groups with eight new readers and a 6,300 ms shift. The [causal table](session_veto.py) pairs anonymous IDs of the supported and independent strategies only during mutually asserted solo speech. Through the current sealed file it accumulates a 32 × 32 table of milliseconds, halving counts together when a cell reaches 120 s. This uses a 4 KiB counter payload on the tested platform. Each current pair needs at least 600 ms and more than 1.25 times the strongest competing row or column entry. Causal suppresses disputed pairs. Strict also requires a known companion. Joint combines the causal and full temporal vetoes. None can add a voice identity.

| Group | Check | Assertion DER | Correct of solo | Wrong of assigned | Exposed overlap | Entrant on prior ID | Wall RTF |
|---|---|---:|---:|---:|---:|---:|---:|
| Paired | Independent | 30.29% | 80.66% | 0.65% | 15.81% | 350 ms | 0.1039 |
| Paired | Causal | 22.78% | 88.53% | 0.24% | 29.23% | 1,148 ms | 0.2439 |
| Paired | Strict | 33.32% | 77.82% | 0.14% | 15.69% | 344 ms | 0.2439 |
| Paired | Joint | 28.37% | 82.99% | 0.13% | 15.69% | 344 ms | 0.2440 |
| Shifted | Independent | 29.71% | 82.69% | 0.21% | 10.01% | 880 ms | 0.1034 |
| Shifted | Causal | 27.36% | 85.07% | 0.58% | 11.92% | 1,724 ms | 0.2398 |
| Shifted | Strict | 32.60% | 79.66% | 0.20% | 9.67% | 526 ms | 0.2398 |
| Shifted | Joint | 30.25% | 82.11% | 0.20% | 9.67% | 526 ms | 0.2398 |
| Fresh | Independent | 44.76% | 66.46% | 0.06% | 16.61% | 0 ms | 0.0965 |
| Fresh | Causal | 48.04% | 63.37% | 0.78% | 11.21% | 928 ms | 0.2351 |
| Fresh | Strict | 64.64% | 46.15% | 0.06% | 6.21% | 0 ms | 0.2351 |
| Fresh | Joint | 62.57% | 48.31% | 1.03% | 6.21% | 928 ms | 0.2351 |

The shifted outlier from trial 37 dropped from 7.77% wrong assignments under local replay to 0.51% under the joint rule. Its formerly correct 2,211 ms returnee speech became unassigned. In the two new sessions the independent strategy retained all six opening anchors versus five in the supported strategy. The table itself cost under 0.1 ms p95 per file in all groups. Obtaining two separate indexes still required a second analysis. Independent review remains the better-supported choice.

### 41 · Whisper, overlap and changing interference

[Independent Kotlin validation](https://github.com/fire17/ChronicleAtlas/actions/runs/50744690027) and the [shared-source rerun](https://github.com/fire17/ChronicleAtlas/actions/runs/50745368692) used 16 quiet, 17 fan and 16 whispered English recordings from one consenting [Hey Lemon reader](NOTICES.md#voice-support-validation). Audio was cut into complete fixed windows. Counts measure eligibility for speaker evidence and include intra-message pauses. The dictation set was used only for signal checks. No ASR accuracy or word recall was measured.

| Condition | Basic 1 s | Basic 3 s | Basic 8 s | Extra variation 3 s |
|---|---:|---:|---:|---:|
| Quiet dictation | 705 / 752 | 240 / 244 | 84 / 84 | 215 / 244 |
| With fan | 514 / 515 | 167 / 167 | 55 / 55 | 7 / 167 |
| Whispered | 656 / 656 | 214 / 214 | 75 / 75 | 211 / 214 |
| Generated non-speech | 3 / 109 | 0 / 34 | 0 / 10 | 0 / 34 |

The separate LibriSpeech validation used 20 readers new to the guard test, one enrollment clip and two disjoint queries each. The basic check retained 40 of 40 correct clean links, 20 of 20 correct links at 0.001× gain quantized to PCM16, and 25 of 26 correct links for one-second crops. All 40 quiet queries passed the signal check. A pass did not guarantee a successful speaker link.

Static filtered noise, moving white noise and one second padded with two seconds of zeros each yielded 760 impostor pairs above the 0.55 diagnostic threshold. Basic removed them all. Moving filtered noise produced 760 high pairs with one common noise source and 760 with independent sources. All survived the basic check. An extra absolute lag-correlation spread of 0.10 removed them, with severe losses on fan-noise speech. Keep this extra condition out of the app.

When the overlap indicator was deliberately omitted, 19 of 40 equal-level mixtures and 38 of 40 mixtures with one source at quarter amplitude received a single speaker claim. The basic gate preserved those mistakes. The phone uses the basic test only to skip profile extraction and updates from weak inputs. It keeps voice activity, transcript processing, overlap rules and unknown attributions independent of this decision.

### 42 · Weak speech, filtered noise and ordinary distant-microphone speech

[One-thread room comparison](https://github.com/fire17/ChronicleAtlas/actions/runs/50745677028) tested a [relative variation rule](signal-guard/Relative.kt) on top of the shared basic veto. For each active 20 ms frame it measures the ratio of successive-sample squared differences to DC-corrected energy. The 90th percentile must be at least 1.8 times the 10th. Every dictation, fan, whisper and generated non-speech acceptance count matched the basic rule from trial 41. On the same 20 readers, four moving-noise conditions lost all 3,040 high impostor pairs, including the new three- and eleven-tap filters. A 29-tap smoother and changing filter still leaked 1,520. Worse, all 35 correct links under a moving 160 Hz hum disappeared. Keep the extra rule experimental.

The room check used 420–600 s from each of the first three AMI SDM test shard 0 sessions. Solo required one annotated speaker for at least 80% of the window, quiet allowed up to 50 ms speech, and overlap required at least 20% simultaneous speech. The remaining windows were mixed. Low solo indicates the lowest RMS quartile per excerpt. Counts are accepted windows, including pauses.

| Fixed window | Solo | Low solo | Quiet | Overlap | Mixed | WeSpeaker RTF | Basic p95 | Projected RTF with basic |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| 1 s | 311 / 311 | 79 / 79 | 48 / 48 | 117 / 117 | 64 / 64 | 0.0503 | 0.166 ms | 0.0504 |
| 3 s | 74 / 74 | 20 / 20 | 7 / 7 | 51 / 51 | 48 / 48 | 0.0494 | 0.516 ms | 0.0495 |

Neither veto rejected any AMI window. Both preserve lower-volume speech here and neither can identify silence or overlap reliably. Within-session solo pairs above or equal to 0.55 comprised 399 of 13,163 same-speaker and 0 of 4,396 different-speaker pairs at one second. Three-second windows yielded 430 of 968 and 0 of 142 respectively. The window populations differ and pairs reuse the same observations. The counts measure the difficulty of linking short turns, without evaluating a complete index. RTF covers ResNet34 extraction on Linux CPU. Projected RTF adds measured JVM calls and excludes initialization, transfer, segmentation, phone decoding and ASR.

### 43 · Natural background noise and phantom profiles

[Public environmental trial](https://github.com/fire17/ChronicleAtlas/actions/runs/50746531750) mixed two disjoint 3 s queries from each of twenty LibriSpeech readers with non-repeating [MUSAN background excerpts](NOTICES.md#environmental-background-trial). The two queries per reader used different sources. Different readers shared the same recording only via separate halves. The sequential index started each condition with one other clean clip per reader. It used the phone's 0.55 match threshold, 0.08 margin, novelty below 0.32 and 32-profile limit. The selected path used the largest eligible solo proposal returned by the pinned sherpa diarizer before the basic Kotlin veto. No clip produced multiple eligible slots.

| Speech / noise RMS | Selected of 40 | Correct links | Wrong links | New profiles | Selected but unknown |
|---|---:|---:|---:|---:|---:|
| Clean | 40 | 39 | 0 | 0 | 1 |
| +10 dB | 40 | 37 | 0 | 0 | 3 |
| 0 dB | 40 | 19 | 0 | 2 | 19 |
| −12 dB | 21 | 4 | 0 | 6 | 11 |
| Background only | 2 | 0 | 1 | 1 | 0 |

By design any link on background alone counted as wrong. The remaining two proposals came from the same recording. Its ambient label does not rule out incidental voices. The room-style index would have created an anonymous ID and linked another clip to it. Without selection or either veto, 29 of 40 background clips linked and two created new IDs. Basic alone reduced these links to 21. Relative alone reduced them to 20. Once the speech selector was applied, neither veto changed any result in this trial. Discriminating low-quality target speech from interfering sound remains unresolved. The test used Linux, fixed single-voice queries and uncompressed audio, without transcription.

### 44 · One short turn against longer references

[Matched retrieval experiment](https://github.com/fire17/ChronicleAtlas/actions/runs/50746996014) used the first three AMI SDM sessions in validation and test shard 2. For each session, annotations defined solo segments with 50 ms trimmed from each end. Seconds 240–330 supplied the enrollment material, sorted by decreasing solo length. Enrollment required 8 s total per speaker for every comparison. Seconds 330–420 supplied continuous, non-overlapping 1 s or 3 s queries per duration. The center second of each 3 s query forms a matched shorter observation. No profile was updated. [Duration mismatch](https://arxiv.org/abs/2606.16115) and [multi-enrollment scoring](https://arxiv.org/abs/2302.09523) are known difficulties in speaker verification. This evaluation compares fixed untrained pooling rules at the app's thresholds.

| Test reference | Correct on 1 s | Correct on center 1 s | Correct on 3 s | Average extraction per reference |
|---|---:|---:|---:|---:|
| 1 s | 3 / 109 | 1 / 28 | 4 / 28 | 50 ms |
| Concatenate 3 s | 15 / 109 | 4 / 28 | 13 / 28 | 148 ms |
| Pool three 1 s embeddings | 16 / 109 | 5 / 28 | 7 / 28 | 150 ms |
| Concatenate 8 s | 27 / 109 | 7 / 28 | 23 / 28 | 390 ms |
| Pool eight 1 s embeddings | 31 / 109 | 7 / 28 | 17 / 28 | 401 ms |
| Pool four 2 s embeddings | 27 / 109 | 7 / 28 | 19 / 28 | 395 ms |

Only seven of eleven test participants met the precondition, including three whose references needed fragments from distinct turns. The validation sessions each supplied only one eligible participant. For them, 8 s concatenation linked 48 of 51 three-second queries and 19 of 51 center seconds, versus 45 and 22 with eight separate embeddings. With the target removed, the test galleries made no false claims on 140 one-second or 34 three-second probes per method. Validation had just 14 and two eligible probes respectively. No enrolled query was linked to a different participant. Reusing the same speakers and material makes these counts correlated. The timing uses a single Linux CPU thread and excludes any activity inference. Pooling short embeddings does not merit changing the app based on this evidence.

### 45 · One wrong prior excerpt in a three-reference cache

[Matched cache trial](https://github.com/fire17/ChronicleAtlas/actions/runs/50747572323) compared three disjoint 2 s reference embeddings per identity. The synthetic enrollment error used 20 public LibriSpeech validation-other readers and four separate utterances per reader. For each of the 380 ordered pairs, the guest had no profile. In the mistake condition one of the owner's three anchors was replaced by a recording of the guest. Both conditions tested the original owner and the guest using the fourth utterance. One-second queries crop the center of the three-second queries. The 380 comparisons reuse just twenty unique queries at each duration.

The same substitution used the first three AMI SDM sessions in test shard 2 and validation shard 0. The owner and guest were selected only when there was sufficient prior support at 240–330 s and query material at 330–420 s. First six seconds of the trial 44 enrollment stream supplied three anchors, sometimes within the same turn. Seven profiles across all three test sessions and two in one validation session qualified. The other two validation sessions lacked enough profiles. All methods used the same 0.55 link and 0.08 margin rules.

| Three-second queries | Clean owner correct | Mistaken owner correct | Mistaken owner abstention | Guest falsely linked after mistake |
|---|---:|---:|---:|---:|
| LibriSpeech centroid | 361 / 380 | 314 / 380 | 17.37% | 8 / 380 |
| Maximum individual score | 342 / 380 | 342 / 380 | 10.00% | 342 / 380 |
| Median individual score | 342 / 380 | 266 / 380 | 30.00% | 0 / 380 |
| Two nearest to query, pooled | 361 / 380 | 361 / 380 | 5.00% | 150 / 380 |
| Two most similar to each other, pooled | 361 / 380 | 360 / 380 | 5.26% | 0 / 380 |
| AMI test centroid | 28 / 40 | 15 / 40 | 62.50% | 0 / 40 |
| AMI test most similar pair | 22 / 40 | 22 / 40 | 45.00% | 0 / 40 |
| AMI validation centroid | 10 / 12 | 8 / 12 | 33.33% | 3 / 12 |
| AMI validation most similar pair | 7 / 12 | 9 / 12 | 25.00% | 0 / 12 |

Owner-only precision was 100% for every listed row. That number alone would conceal the severe false acceptance problem on absent speakers. For 1 s LibriSpeech probes with one mistake, the centroid gave 136 correct owner claims and two guest links. The most similar pair gave 190 and zero, and maximum score gave 190 and 209. Always discarding one reference reduced correct clean-room claims. No cache policy was adopted.

The [experimental cache](anchor_cache.py) stores three unit vectors per profile. Median time to score all five policies for twenty profiles in the same Python call was 0.446 ms, excluding embedding inference. The equivalent 256-dimensional float32 vector payload would be 3,072 bytes per profile, 96 KiB at the 32-profile cap. Python object overhead is excluded.

### 46 · Drop a reference only when it disagrees with both others

[Conditional outlier check](https://github.com/fire17/ChronicleAtlas/actions/runs/50748111135) used a fixed rule established before the new recordings. Among three anchor pairs, if exactly one pair has cosine at least 0.32, pool that pair. Otherwise keep the normalized centroid of all three. This uses the existing novelty boundary. The choice depends only on the three prior excerpts. It can be made when refreshing the profile.

The matched conditions repeated trial 45. Additional material came from twenty LibriSpeech validation-clean readers and the first three AMI SDM recordings in both test and validation shard 1. For each AMI recording, enrollment used seconds 420–510 and retrieval 510–600. Three of the six new AMI sessions had two eligible prior profiles. Only two sessions supplied usable probes for both parties, yielding two ordered substitutions per split. These are limited tests of new material within the cache study. Some readers or rooms may have been used in earlier, separate experiments.

| Three-second probes | Clean owner correct, both rules | Mistaken owner correct, centroid → conditional | Owner abstention after mistake | Guest false links after mistake |
|---|---:|---:|---:|---:|
| Matched LibriSpeech | 361 / 380 | 314 → 345 | 17.37% → 9.21% | 8 → 5 |
| Additional LibriSpeech | 380 / 380 | 373 → 380 | 1.84% → 0% | 22 → 5 |
| Matched AMI test | 28 / 40 | 15 → 21 | 62.5% → 47.5% | 0 → 0 |
| Matched AMI validation | 10 / 12 | 8 → 8 | 33.33% → 33.33% | 3 → 3 |
| Further AMI test | 13 / 13 | 10 → 12 | 23.08% → 7.69% | 0 → 0 |
| Further AMI validation | 3 / 14 | 0 → 1 | 100% → 92.86% | 0 → 0 |

Clean-owner counts were unchanged for both query lengths in all groups. Conditional removal detected 361 of 380 injected mistakes in the additional LibriSpeech group and kept the correct pair each time. The matched group had one incorrect pair among 349 removals. On one-second queries with one mistake, the additional LibriSpeech group improved from 197 to 284 correct owner claims and from three to one false guest claim. Neither method matched any one-second owner query in the additional AMI validation group.

These comparisons deliberately reuse one held-out utterance per LibriSpeech reader across nineteen possible guests. The numbers measure sensitivity to the choice of an interfering person. They do not yield hundreds of independent utterances. Conditional removal is a useful candidate for profile maintenance, with remaining guest false matches and low room coverage limiting deployment.

### 47 · Checking the speaker in the center of an interruption

[The isolated rerun](https://github.com/fire17/ChronicleAtlas/actions/runs/50748512397) imported the original [interruption fixtures and model choices](https://github.com/fire17/ChronicleAtlas/tree/9e66468789592517a61200f5aea1e8579171b96c/acoustics) into a separate CI checkout. It asserted all eighty issued and wrong assignment counts from the [original baseline](https://github.com/fire17/ChronicleAtlas/actions/runs/50747079218) before reporting candidate results. The four groups contain 40 public LibriSpeech test-clean readers. The [Conv-TasNet weights and attribution](../acoustics/README.md) are unchanged. Reference sources were used only for scoring.

After the original region check, one WeSpeaker ResNet34 instance checked continuity on the primary separated channel. The comparison uses no enrolled voices. It can only remove a claim. A candidate needed at least 350 ms in the target and 500 ms of audio on each side after excluding 80 ms near each boundary. Each side needed RMS at least 12% of target RMS. The joined method rejects a center-to-concatenated-context cosine below 0.32. Separate flanks reject only if they agree with each other at 0.32 or above, both disagree with the center below 0.32 and the difference is at least 0.08. Both requires both conditions to discard an assignment.

| Check | Ordinary correct / wrong | Replacement correct / wrong | Pairs on controls | Absent claims on single or gap | Additional RTF |
|---|---:|---:|---:|---:|---:|
| Whole context | 146 / 6 | 1 / 30 | 19 | 13 | — |
| Original region | 135 / 5 | 1 / 28 | 12 | 5 | — |
| Joined | 94 / 1 | 1 / 0 | 7 | 0 | 0.0203 |
| Separate flanks | 110 / 1 | 1 / 2 | 9 | 2 | 0.0207 |
| Both | 111 / 1 | 1 / 2 | 9 | 2 | 0.0359 |

Ordinary covers the 160 long, late, short and phone cases. Replacement uses forty cases in which the main speaker is absent from a known 1.1 s center interval. Controls use single, gap and alternating cases. The joined method preserved just four of the 24 correct region assignments in 400 ms interruptions. The [separate roster-based confirmation study](https://github.com/fire17/ChronicleAtlas/actions/runs/50748052098) retained 46 correct ordinary assignments, one correct replacement assignment and no observed wrong assignment under its guard setting. These are different coverage and error tradeoffs. Neither result establishes correct words during overlap.

Of 235 primary channel claims after the original region filter, 199 met the extra signal and duration conditions. Timing sums actual CPU calls needed for each option and divides by 1,229.53 s of input, excluding roster-held-out counterfactuals. P95 for the joined option varied from 86.8 to 189.3 ms across four Linux runners. A silent or missing side disables the continuity check. Additional evaluation must vary replacement lengths, positions and uncertain region boundaries.

### 48 · Conditional trimming against the phone's full waveform baseline

[Full-waveform comparison](https://github.com/fire17/ChronicleAtlas/actions/runs/50749187658) repeated the previous two enrollment-error groups with the app's eight-second cap, shared [Kotlin gate](signal-guard/src/VoiceSupport.kt) and the pinned WeSpeaker ResNet34. The full method encoded one concatenation. Trim compared three non-overlapping excerpts of 3, 3 and 2 s using the conditional rule from trial 46 and then encoded the retained waveform. Mistakes replaced the last two seconds with another reader whose correct profile was absent. On LibriSpeech, enrollment used three separate utterances. On AMI, annotation-defined solo intervals were ordered longest first. Probe timing and speaker grouping came from the public annotations. This isolates the linking procedure and omits the phone's segmentation, AAC and ASR.

| Three-second probes with mistaken enrollment | Owner correct, full → trim | Guest false links, full → trim |
|---|---:|---:|
| LibriSpeech validation-other | 363 → 379 / 380 | 1 → 1 / 380 |
| LibriSpeech validation-clean | 373 → 380 / 380 | 14 → 2 / 380 |
| AMI test shard 2, 240–420 s | 24 → 28 / 40 | 0 → 0 / 40 |
| AMI validation shard 0, 240–420 s | 9 → 9 / 12 | 9 → 9 / 12 |
| AMI test shard 1, 420–600 s | 12 → 13 / 13 | 0 → 0 / 13 |
| AMI validation shard 1, 420–600 s | 1 → 2 / 14 | 0 → 0 / 14 |

In a separate chronological AMI replay the first 90 s supplied all roles meeting the eight-second prior minimum. The next 90 s included every eligible solo query in time order, including naturally unregistered speakers. The index created, updated and matched IDs using the phone's rules. Each query length starts a fresh replay. These counts cover twelve excerpts with no deliberately contaminated profiles.

| Query | Attempts | Correct existing link | Correct first ID | Duplicate ID | Wrong link | Unknown |
|---|---:|---:|---:|---:|---:|---:|
| 1 s | 637 | 194 | 20 | 63 | 0 | 360 |
| 3 s | 159 | 131 | 11 | 2 | 0 | 15 |

Both methods gave the same totals. Trimming gained one correct one-second link in test shard 2 and lost one in validation shard 1. The clean enrollment cost was 1.96–2.03 times the full method. This ratio sums timed encoder calls per simulated update and excludes gate, startup and transfer time. Repeated comparisons reuse measured embeddings for identical material. The high residual guest error in one AMI group and the additional work argue against routine trimming.

### 49 · Combining local confirmation with the surrounding voice check

[Five-way rerun](https://github.com/fire17/ChronicleAtlas/actions/runs/50749823337) froze the [original separation, region and local model code](https://github.com/fire17/ChronicleAtlas/tree/5a8a330b3558b29de8dc077c0b389f24f20d1174/acoustics). All four earlier groups reproduced the predeclared [local counts](joint_baseline.py) and trial 47 assignment counts. The additional group contains sixteen [LibriSpeech test-other readers](NOTICES.md#independent-interruption-evaluation), excluding earlier test-clean reader IDs. Selection took the first sixteen groups with three utterances lasting at least 3.9 s each. Rules were fixed before scoring that group.

Strict requires CAM++ and TitaNet to confirm the existing label on both shifted views of the isolated target, with cosine at least 0.43 and margin at least 0.105. Relaxed uses 0.32 and 0.06. Partial permits one encoder to confirm strongly in both shifts if no other view votes strongly for another identity, only at 600–1,100 ms. At 400 ms partial reverts to strict. Union accepts partial or relaxed confirmation. Joined adds trial 47's WeSpeaker veto against concatenated flanks. No method can create a label. Timing sums the measured separation, full-context encoding, required local checks and optional veto embeddings on one Linux CPU thread. It excludes model loading, ASR, scoring against reference sources and held-out roster replays.

Every positive case offers two identity slots. Eligibility counts only slots surviving the region filter. Controls count events. The independent group yielded 86 eligible of 96 ordinary slots (600, 820 and 1,100 ms), 28 of 32 short slots (400 ms), 22 of 32 replacement slots and 21 of 48 controls. Loss is the number of formerly correct ordinary claims withheld relative to region alone. Control pairs are erroneous simultaneous claims. A wrong single is one claim to a person absent from that control interval. Alternating speech permits either actual voice individually.

| Independent method | Ordinary correct / wrong | Lost | 400 ms correct / wrong | Replacement correct / wrong | Control pairs | Single controls, wrong / total | RTF |
|---|---:|---:|---:|---:|---:|---:|---:|
| Region | 60 / 0 | 0 | 13 / 0 | 2 / 8 | 8 | 2 / 13 | 0.3382 |
| Joined | 52 / 0 | 8 | 2 / 0 | 2 / 0 | 6 | 1 / 14 | 0.3502 |
| Strict | 8 / 0 | 52 | 0 / 0 | 2 / 0 | 0 | 0 / 10 | 0.3506 |
| Strict + joined | 8 / 0 | 52 | 0 / 0 | 2 / 0 | 0 | 0 / 10 | 0.3526 |
| Relaxed | 26 / 0 | 34 | 0 / 0 | 2 / 0 | 2 | 0 / 11 | 0.3506 |
| Relaxed + joined | 23 / 0 | 37 | 0 / 0 | 2 / 0 | 2 | 0 / 11 | 0.3550 |
| Partial | 28 / 0 | 32 | 0 / 0 | 2 / 0 | 2 | 0 / 13 | 0.3506 |
| Partial + joined | 26 / 0 | 34 | 0 / 0 | 2 / 0 | 2 | 0 / 13 | 0.3552 |
| Union | 34 / 0 | 26 | 0 / 0 | 2 / 0 | 2 | 0 / 14 | 0.3506 |
| Union + joined | 31 / 0 | 29 | 0 / 0 | 2 / 0 | 2 | 0 / 14 | 0.3560 |

The repeated forty readers yielded 196 eligible of 240 ordinary slots, 56 of 80 short slots, 72 of 80 replacement slots and 61 of 120 controls. With the second speaker deliberately removed from the roster the original region rule still proposed an identity for that channel on 18 repeated positives and five independent positives. No corroborated rule made such a proposal on either group.

| Repeated method | Ordinary correct / wrong | Lost | 400 ms correct / wrong | Replacement correct / wrong | Control pairs | Single controls, wrong / total | RTF |
|---|---:|---:|---:|---:|---:|---:|---:|
| Region | 111 / 1 | 0 | 24 / 4 | 1 / 28 | 12 | 2 / 42 | 0.5012 |
| Joined | 90 / 1 | 21 | 4 / 0 | 1 / 0 | 7 | 0 / 41 | 0.5206 |
| Strict | 14 / 0 | 97 | 0 / 0 | 1 / 0 | 0 | 0 / 19 | 0.5198 |
| Strict + joined | 14 / 0 | 97 | 0 / 0 | 1 / 0 | 0 | 0 / 18 | 0.5225 |
| Relaxed | 45 / 0 | 66 | 1 / 0 | 1 / 0 | 1 | 0 / 39 | 0.5198 |
| Relaxed + joined | 43 / 0 | 68 | 1 / 0 | 1 / 0 | 1 | 0 / 36 | 0.5267 |
| Partial | 51 / 0 | 60 | 0 / 0 | 1 / 0 | 1 | 0 / 41 | 0.5198 |
| Partial + joined | 48 / 0 | 63 | 0 / 0 | 1 / 0 | 1 | 0 / 39 | 0.5274 |
| Union | 61 / 0 | 50 | 1 / 0 | 1 / 0 | 3 | 0 / 42 | 0.5198 |
| Union + joined | 57 / 0 | 54 | 1 / 0 | 1 / 0 | 3 | 0 / 39 | 0.5287 |

Across both groups joining the flank veto to the local checks took more work and discarded correct claims without reducing observed errors. The partial option recovered some longer utterances. Its false pairs on controls and its inability to retain a short interruption preclude treating these claims as verified words.

### 50 · Fewer duplicate anonymous IDs at what cost to new voices?

[Arrival and duplicate trial](https://github.com/fire17/ChronicleAtlas/actions/runs/50750645603) froze the [waveform replay implementation](https://github.com/fire17/ChronicleAtlas/tree/b2dbb29d07510cf0534f438558572b41b558b70b/speech) and reproduced all eight original one- and three-second AMI result rows. Six additional recordings used the first three sessions of test and validation shard 2, seconds 420–510 for prior support and 510–600 for queries. The [evaluation](birth_trial.py) made no decisions from speaker annotations. They supplied the same ideal solo intervals as trial 48 and the labels needed to score outcomes.

The [ablations](birth.py) affected proposed new IDs shorter than two seconds only when the gallery already contained a voice. Minimum refused every such proposal. Novelty required the best cosine to be below 0.20, instead of 0.32. CAM++ vetoed a new ID only when a second encoder identified a prior profile at 0.55 and a margin of 0.08. A veto leaves an observation unknown. New-voice coverage and latency are compared person by person to the frozen control. An increase in wrong links or any first IDs lost or delayed disqualified a method.

| One-second AMI probes | Correct existing | Duplicates | Wrong | Unknown | First IDs / arrivals | Lost / delayed first IDs |
|---|---:|---:|---:|---:|---:|---:|
| Matched, original | 194 | 63 | 0 | 360 | 20 / 20 | 0 / 0 |
| Matched, minimum | 182 | 0 | 0 | 455 | 0 / 20 | 20 / 0 |
| Matched, novelty | 187 | 15 | 0 | 415 | 20 / 20 | 0 / 4 |
| Matched, CAM++ | 194 | 63 | 0 | 360 | 20 / 20 | 0 / 0 |
| Additional, original | 61 | 31 | 1 | 165 | 7 / 8 | 0 / 0 |
| Additional, minimum | 52 | 0 | 0 | 213 | 0 / 8 | 7 / 0 |
| Additional, novelty | 60 | 8 | 0 | 190 | 7 / 8 | 0 / 2 |
| Additional, CAM++ | 61 | 31 | 1 | 165 | 7 / 8 | 0 / 0 |

Time to first ID runs from the first eligible solo query's start to the end of the first correctly issued ID, in media time. Undetected arrivals were counted separately. For the additional test shard, p95 rose from 2.0 to 3.8 s with stricter novelty. In the additional validation shard it stayed at 1.0 s for the two detected people, while one remained missing. Estimated one-second service p95 on the two additional excerpt groups under Linux rose from 24.9 and 25.8 ms to 34.4 and 36.7 ms with CAM++. This sums required measured encoder and index calls and excludes loading, JVM transfer and gate costs.

A second check gave each of forty public LibriSpeech validation readers a one-second introduction and a disjoint three-second return starting at second five. Against three prior profiles, the original method detected 39 of 40 guests. Novelty lost one and delayed eight, with delayed arrivals waiting until second eight. Against nineteen prior profiles, the original detected 30 of 40. Novelty lost nine and delayed eleven. CAM++ changed no decisions in either set. A broad novelty restriction or minimum duration would hide genuinely new voices. No change was adopted.

### 51 · Agreement across two encoders before suppressing a new ID

[Evidence-backed registration check](https://github.com/fire17/ChronicleAtlas/actions/runs/50751360672) repeated the frozen control. It would suppress a proposed sub-two-second registration only with at least two existing profiles, the same nearest profile from WeSpeaker and CAM++, margins of at least 0.08 and respective cosine scores at least 0.20 and 0.32. A second encoder could never assign an identity.

| One-second probes | Duplicates, original → agreement | Correct existing links | Wrong links |
|---|---:|---:|---:|
| 637 matched AMI | 63 → 56 | 194 → 193 | 0 → 0 |
| 265 held-out AMI | 31 → 31 | 61 → 61 | 1 → 1 |
| 139 additional AMI | 7 → 6 | 45 → 45 | 0 → 0 |

The extra room material came from the fourth and fifth sessions of AMI test shard 0, seconds 240–420. No new speakers arrived in those one-second queries. The additional public LibriSpeech test-other check reserved twelve guests outside trial 49's sixteen readers. Both methods detected all twelve against three prior profiles and ten against nineteen prior profiles. The prior forty guests exposed a real regression. One guest among three prior profiles had to wait until second eight instead of second one. One among nineteen profiles was missed entirely. On the held-out AMI test and validation excerpts, query p95 increased from 24.2 and 24.9 ms to 35.2 and 36.0 ms. The hard arrival guard failed, so the decision rule remains unchanged.

### 52 · Can later speech reveal duplicate anonymous profiles?

[Post-session review study](https://github.com/fire17/ChronicleAtlas/actions/runs/50752146359) kept the index fixed before scoring later speech. The AMI material repeated the eighteen recording excerpts from trial 50. The first 90 s supplied references. The next 30 s supplied one-second registrations. The final 60 s supplied twenty consecutive three-second windows, including pauses and overlapping speakers. No later annotations informed the proposal. The separate LibriSpeech validation sets supplied groups of five readers. Two rounds of one-second turns preceded two rounds of longer turns using separate utterances. A challenge condition inserted 600 ms of a second voice at half RMS in each later window.

A three-second witness needed a dominant solo pyannote slot, a best WeSpeaker cosine of at least 0.55, a second score of at least 0.32 and a gap of at least 0.08 above any third profile. Repeated evidence required two witnesses for the same pair, with at least a one-second gap between the windows. Known co-activity always blocks the pair. The ordinary veto rejects five consecutive pyannote frames at overlap probability 0.50 or above. The cautious version uses 0.20. An exposed suggestion cites at least one window containing at least 80 ms of actual simultaneous speech.

| Set | Rule | Correct / possible pairs | Wrong suggestions | Exposed suggestions |
|---|---|---:|---:|---:|
| 18 AMI excerpts | One witness | 8 / 48 | 2 | 4 |
| 18 AMI excerpts | Repeated | 4 / 48 | 1 | 3 |
| 18 AMI excerpts | Repeated and cautious | 4 / 48 | 1 | 2 |
| 8 interleaved reading sessions | One witness | 0 / 2 | 2 | 0 |
| 8 interleaved reading sessions | Repeated, either veto | 0 / 2 | 1 | 0 |
| Same sessions with interruptions | One witness | 0 / 2 | 1 | 1 |
| Same sessions with interruptions | Repeated, either veto | 0 / 2 | 0 | 0 |

A true pair required both profiles' original assignments to come entirely from the same speaker. AMI review occupied 0.024 CPU seconds per second of reviewed audio. The weaker overlap veto reduced exposure but preserved false suggestions. Keep this out of automatic use.

The [research projection](alias_review.py) illustrates how manual review could be reversible. The immutable proposal points to a specific recording, index generation, two original local IDs and two supporting intervals. Only an explicit acceptance creates a display alias. Revocation and historical replay leave the original claims intact. A single witness, conflicting pair, stale generation, transitive chain or repeated acceptance cannot produce a valid new decision. This code is isolated from the app.

### 53 · Separate AAC rollovers and actual Kotlin profile decisions

[Six matched runner jobs](https://github.com/fire17/ChronicleAtlas/actions/runs/50752981770) compiled the frozen [Android index and interval partition](https://github.com/fire17/ChronicleAtlas/blob/f5871f53d9bf17c79e91dd984939b6c366420228/android/app/src/main/java/org/chronicleatlas/app/Hypothesis.kt) and [Kotlin signal check](signal-guard/src/VoiceSupport.kt). The [runner adapter](registration/Replay.kt) compared every disjoint interval, local slot, group order and selected waveform CRC32 with the external encoder's input. The JVM applied the same signal guard, exclusions, centroid updates and group cap. Raw embeddings came from the pinned one-thread sherpa Linux runtime. There was no ASR or optional second pass.

Two inputs shared the Android-style low-pass filter, 24 kHz sample clock and file boundaries. One carried linear PCM. The other used mono AAC-LC at 48 kbps with an independent decoder reset per file. FFmpeg adds 1,024 leading samples here. A fixed 43 ms shift applied to both references gave matched signal correlations between 0.9948 and 0.9991. This is specific to the runner codec. The [API 33 device test](https://github.com/fire17/ChronicleAtlas/actions/runs/50752206855) measured a different 2,048-sample lag. The trial makes no Android alignment or battery claim.

The three room sessions use AMI SDM test shard 2 at seconds 240–420. The three visitor sessions use twelve LibriSpeech validation-other readers and the [fixed interleaving pattern](entry_fixtures.py). Each speaker sequence changes from three to two active participants, adds a guest and then brings back the departed speaker. The guest has short, filtered, lower-level appearances before unfiltered speech. Percentages below are correctly assigned solo time after one-to-one identity mapping across the whole session. The reference path supplies annotated activity and local groups, but still requires the actual anonymous index to connect groups across files.

| Material | Frames | Reference PCM | Reference AAC | Detected PCM | Detected AAC | Detected AAC DER | Wrong of assigned | Exposed overlap |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| AMI | 234 | 68.26% | 70.56% | 68.06% | 71.73% | 41.04% | 2.16% | 36.32% |
| AMI | 352 | 80.49% | 80.49% | 77.39% | 64.36% | 46.45% | 4.28% | 59.78% |
| AMI | 704 | 78.54% | 78.54% | 77.69% | 72.72% | 36.48% | 3.52% | 47.76% |
| Visitor | 234 | 88.11% | 85.85% | 54.52% | 51.48% | 52.67% | 11.40% | 36.20% |
| Visitor | 352 | 92.38% | 92.55% | 61.35% | 63.92% | 41.15% | 12.05% | 43.19% |
| Visitor | 704 | 99.67% | 99.67% | 63.86% | 63.67% | 41.01% | 7.65% | 35.76% |

An additional audit froze the scoring owner at the time of each new registration. At least 80% of sampled duration had to be one reference person's solo speech. Less pure samples counted as ambiguous. A second new ID for the same owner counted as a duplicate. Time to first ID runs from first annotated speech until the recording file containing the first qualifying registration is sealed, including any gap waiting for an eligible observation. Speakers without an anchor are counted separately. RTF includes active model, guard and index work on each Linux runner. It excludes audio decode, JVM startup, transfer, confidence evaluation and transcription.

| Detected AAC | Frames | New IDs | Ambiguous | Duplicate | Speakers lacking anchor | First ID p95 | RTF |
|---|---:|---:|---:|---:|---:|---:|---:|
| AMI | 234 | 15 | 5 | 1 | 2 / 11 | 131.2 s | 0.0175 |
| AMI | 352 | 12 | 4 | 0 | 3 / 11 | 129.3 s | 0.1988 |
| AMI | 704 | 12 | 3 | 0 | 2 / 11 | 137.6 s | 0.3016 |
| Visitor | 234 | 9 | 2 | 0 | 5 / 12 | 42.6 s | 0.0464 |
| Visitor | 352 | 10 | 3 | 0 | 5 / 12 | 30.5 s | 0.1215 |
| Visitor | 704 | 9 | 2 | 0 | 5 / 12 | 41.0 s | 0.1933 |

None of the short detected AAC registrations created a duplicate. In contrast, five of twelve visitor-session speakers lacked a qualifying anchor at every file size. All twelve acquired one under annotation-defined grouping. Across 4,260 ms of brief solo phone-like speech (320 and 1,100 ms per recording), 3,903, 2,060 and 1,420 ms were attributed to an ID anchored to another speaker at 234, 352 and 704 frames respectively. The 640 ms interruption is entirely concurrent and excluded from this solo calculation. Improving local speaker grouping and withholding conflicting claims are stronger targets here than a broad registration veto.

### 54 · Recheck each file against local speaker slots

[Direct slot review](https://github.com/fire17/ChronicleAtlas/actions/runs/50754099630) replayed trial 53 under its frozen code. One initial model request was rate limited and the job succeeded on retry. The matched counts reproduced exactly. Two additional sets were held apart for this comparison. They use AMI SDM test shard 1 at 420–600s and twelve LibriSpeech validation-clean readers under the same visitor schedule. Earlier investigations have used these public corpora.

The [reviewer](slot_disagreement.py) examined 10 ms ticks with a solo posterior of at least 0.65 using independent views up to ten seconds long. A reference to a local slot required one second of support and twice the runner-up count. At least 160 ms of contrary evidence with no supporting view triggered a mask. The display experiment hid identity through that interval. The profile experiment also omitted the interval from the identity sample. Both kept the audio. Neither used annotation information to pick a mask.

| 352 frames | Method | Correct of solo | Wrong of assigned | Exposed overlap | DER | RTF |
|---|---|---:|---:|---:|---:|---:|
| AMI | Existing | 64.36% | 4.28% | 59.78% | 46.45% | 0.1606 |
| AMI | Display | 63.85% | 2.65% | 58.13% | 47.03% | 0.1675 |
| AMI | Profile | 73.77% | 2.67% | 61.62% | 38.86% | 0.1674 |
| Held AMI | Existing | 89.06% | 4.51% | 57.21% | 24.19% | 0.1001 |
| Held AMI | Display / profile | 89.05% | 3.55% | 55.09% | 24.37% | 0.1053 / 0.1052 |
| Visitor | Existing | 63.92% | 12.05% | 43.19% | 41.15% | 0.1062 |
| Visitor | Display / profile | 63.92% | 11.80% | 43.19% | 41.15% | 0.1113 / 0.1113 |
| Held visitor | Existing | 51.20% | 22.88% | 20.44% | 55.11% | 0.1141 |
| Held visitor | Display / profile | 51.20% | 21.63% | 20.44% | 55.11% | 0.1195 / 0.1195 |

At 234 frames neither method masked any time in any set. The measured incremental Linux RTF of the display rule was 0.0026–0.0035. At 352 frames both rules left the brief guest's foreign attribution unchanged at 2,060 / 4,260 ms on the original visitors and 1,420 / 4,260 ms on the held visitors. The profile gain on the original AMI set also increased overlap exposure and did not replicate. Keep both methods experimental.

The 234-frame result has an architectural explanation. In sherpa-onnx v2.0.4 the [segmentation path](https://github.com/k2-fsa/sherpa-onnx/blob/4d40f91e0ddedf4bc7937aee5a2ca5862785a745/sherpa-onnx/csrc/offline-speaker-diarization-pyannote-impl.h#L392-L404) pads inputs of at most one model window and [returns immediately](https://github.com/k2-fsa/sherpa-onnx/blob/4d40f91e0ddedf4bc7937aee5a2ca5862785a745/sherpa-onnx/csrc/offline-speaker-diarization-pyannote-impl.h#L142-L160) without the embedding clustering stage or its silhouette confidence. The app still computes separate embeddings for its session index. Rechecking the same view provides very little independent information.

### 55 · Can the existing mobile segmenter challenge its own decisions?

[Six-second views](https://github.com/fire17/ChronicleAtlas/actions/runs/50755359695) reproduced the eight trial 54 baselines and verified the model metadata at 160,000 samples and 16 kHz. Each file with an assigned solo claim received six-second views spaced by at most 3.1 seconds. Each view used the same sherpa processor. Separate slot numbers never needed to match. A supported, dominant slot that switched locally could challenge the original solo attribution, unless any other view agreed with it. The veto hid claims after indexing and left all registration state unchanged.

| AAC frames | Group | Correct solo, before → after | Wrong of assigned | Overlap exposed | DER |
|---:|---|---:|---:|---:|---:|
| 234 | AMI | 71.73 → 71.38% | 2.16 → 2.17% | 36.32 → 36.05% | 41.04 → 41.33% |
| 234 | Held AMI | 82.34 → 82.33% | 2.13 → 2.00% | 29.36 → 29.29% | 32.23 → 32.24% |
| 234 | Visitor | 51.48 → 51.29% | 11.40 → 11.44% | 36.20 → 36.20% | 52.67 → 52.85% |
| 234 | Held visitor | 57.27 → 56.85% | 27.88 → 27.30% | 26.64 → 26.64% | 48.30 → 48.71% |
| 352 | AMI | 64.36 → 64.17% | 4.28 → 4.08% | 59.78 → 54.44% | 46.45 → 47.27% |
| 352 | Held AMI | 89.06 → 88.91% | 4.51 → 3.46% | 57.21 → 55.71% | 24.19 → 24.41% |
| 352 | Visitor | 63.92 → 63.92% | 12.05 → 10.08% | 43.19 → 35.40% | 41.15 → 41.31% |
| 352 | Held visitor | 51.20 → 50.92% | 22.88 → 22.03% | 20.44 → 20.44% | 55.11 → 55.38% |

A separate audit groups by actual input length. This puts short tails from the 352-frame job with other short inputs. CPU RTF uses process CPU seconds divided by total media seconds. It isolates the base segmentation/diarization call and the added view pass, excluding the session index. The last column lists lost correct claims and removed foreign claims in ms using original enrollment owners. Claims on ambiguous enrollments are tracked separately in the run. The overlap figures above use the original, session-wide scoring definition.

| Actual input | Group | Probed / total | Base CPU RTF | Added CPU RTF | Added wall p95 | Correct / foreign hidden |
|---|---|---:|---:|---:|---:|---:|
| ≤10 s | AMI | 43 / 57 | 0.0034 | 0.0070 | 91 ms | 1270 / 0 |
| ≤10 s | Held AMI | 50 / 57 | 0.0058 | 0.0147 | 161 ms | 23 / 477 |
| ≤10 s | Visitor | 29 / 39 | 0.0046 | 0.0098 | 117 ms | 557 / 0 |
| ≤10 s | Held visitor | 33 / 39 | 0.0042 | 0.0100 | 106 ms | 519 / 247 |
| >10 s | AMI | 29 / 36 | 0.0786 | 0.0062 | 119 ms | 688 / 0 |
| >10 s | Held AMI | 34 / 36 | 0.1903 | 0.0133 | 213 ms | 659 / 4202 |
| >10 s | Visitor | 21 / 21 | 0.1641 | 0.0104 | 156 ms | 0 / 3410 |
| >10 s | Held visitor | 20 / 21 | 0.1161 | 0.0089 | 142 ms | 629 / 221 |

Under the short-input branch, 2,369 ms of correctly anchored speech were lost for 724 ms of foreign claims hidden. The additional cost exceeded twice the base diarization CPU work. Under the longer branch 1,976 ms correct and 7,833 ms foreign were hidden. At 352 frames, wrong guest assignments on brief speech fell from 2,060 to 960 ms on original visitors but stayed at 1,420 ms on the held group. All eight DER rates increased. The experiment rules out an unconditional pass for short files and leaves the long-file version unshipped. The CPU timings are Linux runner observations, with variation between jobs. No device power claim follows from them.

### 56 · Separating voice verification from confidence in a whole segment

[Long-file comparison](https://github.com/fire17/ChronicleAtlas/actions/runs/50756528250) used the same four groups at 352 and 704 frames. Every available historical control reproduced the fourteen frozen counts. Held AMI and held visitors at 704 frames were additional controls. The six- and ten-second methods re-ran the same engine on shifted views of files longer than ten seconds, withholding conflicting solo claims after the index had made its decisions. A supporting view kept an original claim. The [confidence methods](confidence_veto.py) used sherpa's optional silhouette, with valid values through 0.15 marked weak. A missing value of −2 was neutral. The combined test required weak evidence and a ten-second contradiction in the same interval.

| Group | Frames | Wrong of assigned, base / 6 s / 10 s | Correct solo, base → 10 s | Overlap exposed, base → 10 s | DER, base → 10 s | Added CPU RTF, 6 s / 10 s |
|---|---:|---:|---:|---:|---:|---:|
| AMI | 352 | 4.28 / 4.08 / 2.35% | 64.36 → 63.77% | 59.78 → 52.95% | 46.45 → 47.57% | 0.0064 / 0.0034 |
| AMI | 704 | 3.52 / 3.38 / 2.35% | 72.72 → 72.58% | 47.76 → 39.60% | 36.48 → 37.59% | 0.0077 / 0.0046 |
| Held AMI | 352 | 4.51 / 3.46 / 3.08% | 89.06 → 88.80% | 57.21 → 54.25% | 24.19 → 24.65% | 0.0073 / 0.0039 |
| Held AMI | 704 | 2.92 / 1.86 / 1.65% | 89.18 → 88.96% | 50.61 → 47.69% | 24.77 → 25.19% | 0.0082 / 0.0049 |
| Visitor | 352 | 12.05 / 10.08 / 11.84% | 63.92 → 63.69% | 43.19 → 43.19% | 41.15 → 41.37% | 0.0077 / 0.0041 |
| Visitor | 704 | 7.65 / 6.60 / 7.68% | 63.67 → 63.44% | 35.76 → 35.76% | 41.01 → 41.23% | 0.0091 / 0.0053 |
| Held visitor | 352 | 22.88 / 22.03 / 21.24% | 51.20 → 51.09% | 20.44 → 19.52% | 55.11 → 55.24% | 0.0095 / 0.0051 |
| Held visitor | 704 | 22.27 / 22.21 / 22.09% | 56.42 → 55.74% | 22.62 → 22.62% | 49.88 → 50.53% | 0.0117 / 0.0068 |

Added CPU uses each job's full media duration including skipped tails. Ten-second p95 additional elapsed time was 62–84 ms at 352 frames and 157–209 ms at 704 frames. This is Linux-only. Against fixed original owners, the ten-second method hid 18,247 ms foreign and 4,557 ms correct across the four AMI rows. It hid just 928 ms foreign and 678 ms correct across the four visitor rows, and removed only 320 ms of wrong labels on brief guests in one group. These include the same recordings replayed at two file sizes. All eight ten-second DER rates increased.

The silhouette-only method hid 5,271 ms of correctly anchored speech on 704-frame held visitors without removing a foreign claim. Its only direct foreign reduction was 1,206 ms on original AMI, 704 frames. Requiring a contradiction as well reduced that to 1,172 ms and made no measurable improvement on the other seven rows. The conservative gate misses many errors.

#### Verification diagnostics

[Verification code](verification.py) compared a candidate embedding against every earlier clean sample in a different file of the **same** recording, before identity decisions. The inputs were the one-to-eight-second signal excerpts selected by the grouping algorithm. For the clean class at least 95% had to be one annotated solo speaker with zero time from another speaker. For the mixed class a single speaker had to own more than half, with at least 80 ms of another speaker or overlap. Other mixtures and long silences were excluded. Equal error rate (EER) interpolates between distinct cosine scores where false acceptance and false rejection rates coincide. Parentheses show genuine / impostor pair counts. Repeated probes against the same anchor are correlated.

| Group | Frames | Clean cosine EER | Mixed cosine EER | Segment silhouette EER |
|---|---:|---:|---:|---:|
| AMI | 352 | 0% (4 / 8) | 11.11% (27 / 27) | 16.62% |
| AMI | 704 | unavailable (3 / 0) | 0% (4 / 2) | 32.78% |
| Held AMI | 352 | 0% (44 / 21) | 0% (18 / 30) | 25.06% |
| Held AMI | 704 | 0% (9 / 10) | 0% (12 / 13) | 24.32% |
| Visitor | 352 | 0% (15 / 32) | 0% (14 / 47) | 28.90% |
| Visitor | 704 | 0% (6 / 5) | 0% (6 / 20) | 25.60% |
| Held visitor | 352 | 0% (13 / 27) | 5.26% (16 / 38) | 18.95% |
| Held visitor | 704 | unavailable (1 / 0) | 0% (8 / 17) | 37.04% |

Silhouette EER is a different diagnostic. It compares assigned solo time that agrees with the registration owner to solo time assigned to a different owner, weighted by milliseconds where a score exists. At 352 frames the AMI groups excluded 172,060 and 269,844 ms of owner-known solo claims without a silhouette. A segment's confidence is a particularly incomplete source for this task. Clean-pair EER relies on tiny selected samples, annotation-based inclusion and a separate crossing per row. It establishes neither an operating threshold nor perfect attribution. The nonzero end-to-end errors remain decisive. None of these experiments changes the Android path.

### 57 · Check disputed solo intervals in a second context

[Selective review](https://github.com/fire17/ChronicleAtlas/actions/runs/50758077441) used original trial 53 AAC sessions and fresh controls. The four additional AMI SDM recordings are zero-based rows 3 and 4 of validation parts 0 and 1 at seconds 60–240. They were outside earlier room comparisons. The other three mixes use twelve new LibriSpeech train-clean-100 readers from part 0001, with starts shifted by 0, 730 or 1,460 ms. These controls do not establish separation from upstream model training data.

For files longer than ten seconds, the [reviewer](selective.py) centered an extra six-second call on each of up to three long contradictions found by trial 56. A veto required at least 160 ms of coincident masks in the two contexts. The views use the same network and are correlated. Only assigned solo intervals were eligible. A veto cleared the local label after registration, preserving the original audio and all profile updates. CPU RTF and p95 elapsed time are incremental review costs.

| Group | Frames | Wrong of assigned, base → selective | Correct solo, base → selective | DER, base → selective | Added CPU RTF | Added p95 |
|---|---:|---:|---:|---:|---:|---:|
| AMI | 352 | 4.28 → 3.96% | 64.36 → 64.30% | 46.45 → 46.63% | 0.0052 | 148 ms |
| AMI | 704 | 3.52 → 3.24% | 72.72 → 72.70% | 36.48 → 36.83% | 0.0066 | 270 ms |
| Visitor | 352 | 12.05 → 11.80% | 63.92 → 63.92% | 41.15 → 41.15% | 0.0035 | 73 ms |
| Visitor | 704 | 7.65 → 7.65% | 63.67 → 63.67% | 41.01 → 41.01% | 0.0042 | 137 ms |
| Fresh visitor | 352 | 23.04 → 21.56% | 57.15 → 56.97% | 49.21 → 49.37% | 0.0061 | 122 ms |
| Fresh visitor | 704 | 15.46 → 15.46% | 63.88 → 63.88% | 42.50 → 42.50% | 0.0071 | 229 ms |
| Fresh AMI | 352 | 3.06 → 2.80% | 70.77 → 70.72% | 35.57 → 35.62% | 0.0070 | 166 ms |
| Fresh AMI | 704 | 1.30 → 1.12% | 74.85 → 74.85% | 31.60 → 31.60% | 0.0093 | 337 ms |

[The Kotlin probe](registration/WordProbe.kt) applied the frozen app's direct and guarded attribution functions to a grid of 200 ms intervals. No transcript was decoded. A solo opportunity needed at least 160 ms from a single reference speaker and no contradictory activity. Probes touching any simultaneous speech formed the overlap group. Correct and foreign claims refer to the original enrollment owner. Ambiguous enrollments are listed separately. These counts pool eight rows with two different replays of the same audio.

| Policy | Correct / 14,603 solo probes | Foreign | Ambiguous | Single claim over 1,307 overlap probes |
|---|---:|---:|---:|---:|
| Direct baseline | 9,055 | 292 | 1,396 | 708 |
| Direct with ten-second veto | 9,004 | 225 | 1,358 | 635 |
| Direct with selective veto | 9,050 | 269 | 1,380 | 693 |
| Guarded baseline | 8,961 | 273 | 1,368 | 655 |
| Guarded with ten-second veto | 8,887 | 208 | 1,332 | 567 |
| Guarded with selective veto | 8,951 | 251 | 1,352 | 635 |

The selective gate removed 22 foreign and 20 overlap claims at a cost of ten correctly anchored guarded probes. On the additional room sessions it removed 7 foreign and 3 overlap claims for three correct probes lost. It left brief foreign guest time unchanged in all four visitor rows. On the new 352-frame visitors 553 of 1,406 solo probes had ambiguous profile origins before review. A highly selective veto cannot repair those enrollments. Keep this method experimental pending stronger end-use evidence.
