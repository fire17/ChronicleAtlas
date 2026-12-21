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

In the alternate 225-word set, split recognition required 19 model calls instead of six. CPU RTF rose from 0.21 to 0.57 with small and from 0.84 to 2.34 with large-v3. On 81 Hebrew words with language specified, WER was 50.62% for small, 23.46% for large-v3 and 19.75% for [ivrit-turbo](https://huggingface.co/ivrit-ai/whisper-large-v3-turbo-ct2). The specialist's score on six clips motivates a separate dispatch experiment. A model's language probability is a model score without a calibration guarantee.

### 06 · Simultaneous speakers

[Known-overlap probe](https://github.com/fire17/ChronicleAtlas/actions/runs/50722397339) summed two independent English LibriSpeech voices at the start of each of four clips. [MossFormer2](https://huggingface.co/alibabasglab/MossFormer2_SS_16K) separated each mixture. The same tiny recognizer decoded the mixture and each output channel. The error metric minimizes summed word errors over the two possible speaker orders and divides by total reference words. The mixture supplies one transcript plus an empty second transcript.

Over 131 reference words, permutation-minimized WER fell from 79.39% to 9.92%. Scale-invariant signal-to-distortion ratio gains ranged from 17.6 to 23.8 dB. The separate channel assignment diagnostic used a different clean clip per reader as a prototype and assigned all eight channels correctly. No dual-energy output passed the gate on four solo controls. This small trial supplies the overlap window, the speaker count and clean comparison clips. A streaming recording supplies none of them. The separation step alone cost 2.49–2.59 times audio duration on that CPU runner. Restricting this to opt-in review of short overlaps protects the real-time path.
