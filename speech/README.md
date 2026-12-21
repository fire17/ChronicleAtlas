# Local speech worker

This optional Python worker reads an exported recording. The phone can continue recording while a different machine processes completed audio. There is no cloud endpoint or automatic audio upload. User recordings belong outside this repository.

## Run privately

Use Python 3.11 in a private environment. Install dependencies once, download a selected model, then process audio offline. The cache is under `$XDG_CACHE_HOME/chronicle-atlas` or `~/.cache/chronicle-atlas`. Override it with `--cache /private/path`. Pinned model files and their sizes are listed in [versions.py](versions.py) and [models.py](models.py). See [attribution and terms](NOTICES.md).

```sh
python -m pip install -r speech/requirements.txt
python -m speech fetch --model small
umask 077
python -m speech transcribe /private/Chronicle-EXAMPLE.aac --model small \
  --turns /private/turns.jsonl > /private/transcript.jsonl
```

* For Android ZIP archives use the same command with the ZIP as input. The worker streams the AAC entry directly. For extracted AAC use `--timeline /private/timeline.json`. It validates frame offsets, cuts at capture-clock discontinuities and adds `wall_start_ms` and `wall_end_ms` to each row and word, plus `wall_spans` on intervals crossing segments.
* For other filenames pass `--session EXAMPLE`. Input supports local AAC/ADTS, WAV, M4A, MP4, FLAC, MP3, OGG, Opus and WebM. A stereo signal is mixed down to mono.
* Defaults use two CPU threads, int8 and multilingual Whisper small. Use `--model tiny` for quick compatibility checks, `base` for a lighter model or `large-v3` on capable hardware. Fetch that same size first. CUDA requires a compatible local CTranslate2 environment. Add `--allow-download` to explicitly permit model fetching during a run.
* The model transcribes speech in its original language. Automatic language detection is attempted for each window and decoder segment. Force a single language with `--language he`, `ar` or `en`. Use `--language-mode split` to re-detect the language after speech pauses. `--expected-languages he,ar,en` marks unexpected language hypotheses for review. The worker retains the decoder text when it declines a language label. Automatic labels below `--min-language-score` (default 0.65), with a narrow top-two margin or script disagreement are marked unknown. Forced languages carry no fabricated confidence. Mixed-language word boundaries and language hints can be wrong.
* The default 24-second block looks for a quieter cut in its final two seconds. `--window` accepts 10 to 30 seconds. Playback offsets advance by decoded samples. Pauses absent from concatenated audio cannot be inferred. A window cut can split a word.
* Every window emits UTF-8 JSONL on stdout. `--turns` optionally saves overlapping speech regions to a new file including regions without recognized words. No voice templates are saved by default. To reduce idle memory, stop the worker after processing the last completed file.

### Choose what to process

Both `fetch` and `transcribe` accept `--mode`. Use the same mode for model preparation and inference. The default `combined` mode runs both branches. `asr-only` skips the speaker models and refuses voice state. It emits text labeled with an unknown speaker. `diarization-only` skips the speech recognizer and emits anonymous active speaker intervals to stdout, without words or transcripts. Separate review files require combined mode. Files from previous runs are not deleted automatically.

Both commands also accept `--speaker-model` with `wespeaker` (default), `campplus`, `titanet`, `wespeaker+campplus` or `wespeaker+campplus+titanet`. The first encoder forms window-local clusters. With multiple encoders, normalized embeddings are joined for session tracking and optional reviews. Every component must supply valid evidence. Changing the set requires a new checkpoint. Model names, source links and licenses appear in the [notices](NOTICES.md). These are experimental alternatives, especially for short or interrupted speech. Speaker linking thresholds remain conservative for every option.

### Experimental live speaker stream

The separate `speech.live` probe accepts raw signed 16-bit little-endian mono PCM at exactly 16 kHz through standard input. It opens no microphone itself. Prepare the models once, then supply the PCM stream from a consenting capture or local file. Read JSONL from standard output as it arrives. The example uses FFmpeg to decode a local recording.

```sh
python -m speech fetch --mode diarization-only --speaker-model campplus
umask 077
ffmpeg -v error -i /private/example.aac -ac 1 -ar 16000 -f s16le - | \
  python -m speech.live --session EXAMPLE --mode review2 > /private/activity.jsonl
```

* `review2` emits a provisional result after two seconds of input. The next block supplies a second look. Clear continuous evidence can resolve an unknown. A direct conflict can remove a label. An earlier known ID never changes directly to a different known ID. End of input finalizes the remaining block.
* `rolling4` emits once per four seconds with two seconds of prior context. This mode uses different linking thresholds for CAM++. Use `--speaker-model wespeaker` after fetching that encoder to compare the original voice model.
* Preserve each `(id, revision)` pair and display the highest revision per block. `--final-only` skips provisional emissions. `final` means processing finished. `verified` stays false. The independent `chronicle.activity.v1` format contains sample counts, intervals, anonymous speaker lists and overlap flags. Empty intervals represent no detected activity. These are unverified acoustic hypotheses and carry no text.
* The live process uses local verified models with no online fallback. Working memory holds only recent audio, pending activity and up to 48 anonymous session profiles. It writes no audio or profiles. Choose a fresh session ID on each restart. Raw PCM cannot carry pause timing, so use a new stream after an acoustic discontinuity. Protect any saved JSONL as sensitive. CPU experiments do not establish mobile battery life or real-world accuracy.

### Review brief interruptions

With `--short-voice-guard`, a second pass checks isolated 240–1,600 ms fragments. It requires energy and voice activity evidence, restores missed activity as `unknown` and withholds a solo speaker assignment if the fragment embedding disagrees with the longer track. Affected words and rows carry a `short_voice` review flag. The optional turn file keeps overlapping primary estimates in `original`. Track -1 denotes an abstention, never a new identity. This mode may also abstain on real short replies from a known speaker. It leaves already overlapping speakers intact. See the [controlled experiments](RESEARCH.md).

### Switch languages on a private desktop

Repeated `--route` options select optional decoders. Use the same options for model preparation and inference. The example requires about 5.2 GB of ASR files plus runtime memory for three models. All models run locally.

```sh
python -m speech fetch --model small --route he=ivrit-turbo --route ar=large-v3 --route en=small
umask 077
python -m speech transcribe /private/Chronicle-EXAMPLE.zip --model small \
  --route he=ivrit-turbo --route ar=large-v3 --route en=small --beam 1 \
  --short-voice-guard --turns /private/turns.jsonl > /private/transcript.jsonl
```

Routing enables pause splitting by default. The base model detects a language for each clip. The selected decoder requires at least 1.2 seconds of audio, a top score of at least 0.75 or the configured language threshold if higher, and a lead of 0.20. For short, ambiguous or unmapped speech the base model transcribes automatically. The row's `routing` object includes the detector, its score and its decision. `language_requested` records any language chosen for the decoder. A confident route can still miss a language switch within one clip. Experimental `--language-mode rapid` considers shorter pauses while limiting very small fragments. The optional overlap review pass uses the base model.

### Continuing a session

For completed segments, reuse one `Worker` and one `Registry` per session. Pass the start of each segment on the recording's **media** clock. A registry holds at most 48 active profiles by default and has no global roster. Incoming local clusters may be renumbered on every window.

```python
from speech.adapter import Worker
from speech.core import Registry

worker = Worker("/private/models", model="small")
registry = Registry()
for source, media_ms in completed_segments:
    for row in worker.transcribe(source, "EXAMPLE", offset_ms=media_ms, registry=registry):
        ingest(row)
```

For separate CLI invocations, `--state /private/session.state` opts into a local JSON checkpoint containing voice embeddings, session ID, embedding version, analysis settings and next media offset. New checkpoints reject changes to stored settings. Store it as sensitive data on a private encrypted volume. It is plaintext. The worker uses replacement files and owner-only permissions on POSIX. Use a different path for each session and run one writer at a time. Delete the state when no longer needed.

Replaying a source with the same state skips fully processed windows. Use `--offset-ms` for each subsequent segment. Preserve the same audio, model and window settings for retries. Append stdout to the original private JSONL, never truncate it. Because a sink and a cursor can commit separately, consumers should upsert by `id`, keep conflicting hypotheses for review and retain audio for recovery. A checkpoint confirms stdout flush, not durable delivery to another process.

### Interpreting each row

| Field | Meaning |
|---|---|
| `id`, `session` | Source ID based on session, window and segment ordinal. Separate model reruns require revision tracking. |
| `utterance_id`, `part`, `parts` | Reassemble one original decoder segment in ascending zero-based part order, without spaces added between parts. |
| `start_ms`, `end_ms` | Half-open media offsets. ASR timing is approximate. |
| `speaker` | Anonymous, session-scoped cluster such as `S001`, or `unknown`. No name is inferred. |
| `text`, `kind`, `verified` | The decoder's exact string, tagged `asr` and `false`. Only a reviewer listening to audio can certify a quotation. |
| `words` | Decoder tokens, offsets, token probability, speaker hypothesis, alternatives and overlap duration. Token probability measures ASR confidence only. |
| `alignment` | `word` when token strings recover the segment. Otherwise the original segment is preserved as `partial`, with its speaker left unknown. |
| `language_hint`, `model` | Language hint of the block and ASR model used. |

The worker excludes overlapped speech from new speaker templates and trims edges before embedding. It abstains on weak profile evidence, tied profiles, overlapping words and words straddling speakers. An `assigned` word can still be wrong. Labels must remain reviewable, especially for interruptions or a distant phone. Unheard people cannot be counted from a microphone. One mixed microphone signal also cannot recover every word of simultaneous voices.

## Validation

```sh
python -m unittest discover -s speech/tests -v
python -m speech.benchmark --seed 42
python -m speech.benchmark --sweep
```

These commands require only the Python standard library. The synthetic benchmark operates on generated **vectors**, independent of microphones, ASR or diarizer models. [Research notes](RESEARCH.md) separate it from neural-model evaluations. The `speech.smoke`, `speech.readers` and `speech.nemotron_bench` experiments require model downloads and are designed for disposable runners. No user data is used for those experiments.

## Optional second opinions

For an independent speaker check, install a trusted [NeMo-Speech.cpp](https://github.com/NVIDIA/NeMo-Speech.cpp/releases/tag/v0.3.1) CLI. Use a local mono WAV with the **same session, media origin and sample timeline** as the transcript and turn files. The session ID is checked on both JSONL inputs. Confirm WAV provenance separately. Treat the output as an alternative rendition sharing source IDs.

```sh
umask 077
python -m speech.consensus /private/source.wav --session EXAMPLE \
  --transcript /private/transcript.jsonl --turns /private/turns.jsonl \
  --cli /trusted/bin/nemo-speech --preset v3-streaming --allow-download \
  > /private/second-opinion.jsonl
```

The first opt-in fetch verifies a pinned 107 MB Q8 model. The extra pass uses full-session speaker alignment and abstains on conflicting or ambiguous assignments. Original tags remain in `primary_speaker`. Both models can make the same mistake. The result always remains unverified.

For optional two-voice reconstruction, fetch the additional 228 MB separator and use a new, private sidecar file. This pass applies only to detected two-voice spans of at least 500 ms, split into at most 8-second requests with context. It consumes additional CPU and memory.

```sh
python -m speech fetch --model small --with-separation
umask 077
python -m speech transcribe /private/Chronicle-EXAMPLE.zip --model small \
  --overlap-candidates /private/overlap-review.jsonl > /private/original-asr.jsonl
```

The main output preserves the mixed recording hypothesis. The separate `overlap_candidate` rows are reconstructed speech requiring listening review. Each row carries the source interval, context, decoder words and proposed speaker or unknown. Channel numbers can flip between windows. Filtered speech may omit, duplicate or invent words. Never import these candidates as confirmed speech.

For higher-capacity desktop ASR, `--model turbo` selects multilingual Whisper large-v3-turbo. `--model ivrit-turbo --language he` selects a Hebrew fine-tune for recordings known to be in Hebrew. Each optional checkpoint is about 1.62 GB and must be fetched separately.

### Compare two local ASR hypotheses

If you have two JSONL outputs from the **same audio and media origin**, you can compare their timed words without rerunning any model.

```sh
umask 077
python -m speech.audit /private/first.jsonl /private/second.jsonl --session EXAMPLE \
  > /private/word-review.jsonl
```

Use different decoder revisions and keep both source files. Inputs must be chronologically ordered, unverified ASR rows. The comparison aligns normalized words in order, permits at most 650 ms of midpoint drift, and never uses one comparison word twice. Original text and speaker tags stay intact. Each proposed match points to the corresponding row ID and zero-based word index in the second file. The review object distinguishes missing words, conflicting evidence, overlap or weak confidence, duplicated decoder versions and supported matches. A supported match is still unverified. The comparison can miss agreement across batch boundaries and cannot find a word absent from both transcripts. The session ID check cannot verify that the recordings are identical.
