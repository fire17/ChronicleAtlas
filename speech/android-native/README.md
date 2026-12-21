# Local Android diarization experiment

The standalone test harness is separate from the phone app. The app compiles the two Kotlin files in `src/` and checks for an optional native library at runtime. It contains an original JNI adapter, Kotlin caller, fixture generator and reproducible CI scripts. The probe emits anonymous frame scores. It opens no microphone, assigns no names and transcribes no words. It does not install an APK.

## Build and run

Run the [Native Android diarization prototype workflow](../../.github/workflows/speech-android-native.yml) on GitHub Actions. Two Ubuntu jobs cross-compile independently for ARM64 and x86-64. The x86-64 job also compiles the Kotlin probe, transfers a pinned local model and a generated 12 s waveform to an API 33 AVD, executes Android's ART runtime via `app_process` and removes that temporary device directory. The workflow publishes no binary artifacts. The [first cross-compile](https://github.com/fire17/ChronicleAtlas/actions/runs/50732147585) produced these stripped libraries before the device check was added.

| ABI | Library size | Checked |
|---|---:|---|
| arm64-v8a | 1,688,928 bytes | ELF architecture, JNI exports and 16 KiB load segment alignment |
| x86_64 | 2,000,600 bytes | ELF architecture, JNI exports and 16 KiB load segment alignment |

The NDK r29 target is API 26, with a static C++ runtime and CPU-only ggml. The JNI library needs only liblog, libandroid, libm, libdl and libc on these builds. The host deliberately disables native CPU detection, CUDA, Vulkan, OpenMP downloads and optional AVX extensions. Check the [Android NDK CMake guide](https://developer.android.com/ndk/guides/cmake) and [16 KiB packaging guidance](https://developer.android.com/guide/practices/page-sizes) before embedding the library. APK alignment and an actual 16 KiB device are separate tests. The upstream GGUF loader emitted a format warning for the tensor count log in both builds.

## Caller contract

```kotlin
import org.chronicleatlas.speech.NativeDiarizer

NativeDiarizer(modelPath, centerFrames = 100, epochMs = 120_000).use { model ->
    for (block in pcmBlocks) consume(model.push(block))
    consume(model.finish())
}
```

- Place the verified GGUF on a private, trusted, read-only path under app control. The constructor checks the file size and SHA-256 before native model load. Prevent replacement while the caller owns a handle. Supply no user-selected native library.
- Use one serialized worker off the recorder and UI threads. Each block contains 1–16,000 finite mono samples from −1 to 1, already resampled to exactly 16 kHz. The adapter passes the floats directly to the model. Stop at the declared epoch length. No automatic rollover occurs. New epochs require explicit identity review. Clocking and pause boundaries belong to the caller.
- Each result holds `firstFrame`, `speakerCount`, `probabilities` and `frameCount`. At zero-based local frame `j`, channel `k` has probability `probabilities[j * 8 + k]`. Its nominal start time in milliseconds is `10 * (firstFrame + j)`. Empty batches are normal until enough input has accumulated. Keep source duration separately so a final padded frame cannot extend a quotation beyond captured audio.
- Channels can overlap. They are anonymous and valid only in this epoch. Treat scores as uncalibrated model outputs. With the default 100 center frames, one right-context frame gives 8.08 s nominal input buffering before processing. A 50-frame center gives 4.08 s, while 264 gives 21.20 s. See [the CPU comparison](../RESEARCH.md).
- Call `finish()` once to flush remaining audio, then `close()` even on error. The Kotlin `use` block closes automatically. Closing early discards pending input. The epoch limit is ten minutes. Each call copies only new scores from native memory. No voice history is persisted.
- The test logs model initialization, aggregate and maximum push time, finish time, first result input position and elapsed wall clock. It rejects invalid samples, epoch overflow, repeated finalization and use after close. A synthetic emulator test does not establish phone latency, accuracy on a real conversation, thermal behavior or battery life. ARM64 requires a physical-device run.

## Dependencies and provenance

The repository provides only the integration source. Dependencies are fetched on temporary runners. The scripts do not publish a library, model, test signal or individual frames.

- [NeMo-Speech.cpp v0.3.1](https://github.com/NVIDIA/NeMo-Speech.cpp/tree/abb0523d8c9cd47737ebf0f6cbe389e5537ff0f8), NVIDIA and contributors. [Apache License 2.0](https://github.com/NVIDIA/NeMo-Speech.cpp/blob/v0.3.1/LICENSE), [NOTICE](https://github.com/NVIDIA/NeMo-Speech.cpp/blob/v0.3.1/NOTICE) and [third-party notices](https://github.com/NVIDIA/NeMo-Speech.cpp/blob/v0.3.1/THIRD_PARTY_NOTICES.md), including parakeet.cpp-derived portions by Jason Ni. The official desktop release is unsuitable as an Android binary. CMake compiles selected source files from that exact revision. The adapter uses the pinned C++ `DiarModel` and `DiarStream` API. Test compatibility again when changing versions.
- [llama.cpp and ggml](https://github.com/ggml-org/llama.cpp/tree/bd4f514db14d87fded667787a7a963bfbaa98e89), ggml authors, [MIT](https://github.com/ggml-org/llama.cpp/blob/bd4f514db14d87fded667787a7a963bfbaa98e89/LICENSE). The upstream NeMo patch series is applied to a temporary checkout at the exact submodule commit. A shipping build needs the applicable copyright and license notices, including linked runtime components.
- [NVIDIA Nemotron 3 Diarization Q8](https://huggingface.co/nvidia/Nemotron-3-Diarization/tree/52a432672732425e4c19765b9fec9b5810e6f4ba), 107,012,128 bytes, [OpenMDW 1.1](https://openmdw.ai/license/1-1/). The model is retrieved separately. Model distribution requires the agreement and applicable notices of origin. Its hash is pinned in the constructor and provisioner.
- [Kotlin compiler 2.1.20](https://github.com/JetBrains/kotlin/releases/tag/v2.1.20) is verified by SHA-256. Separate [eSpeak NG](https://github.com/espeak-ng/espeak-ng) and [FFmpeg](https://ffmpeg.org/) host commands synthesize and convert the temporary English fixture. See the [speech notices](../NOTICES.md).

## Android integration plan

Use [WindowReview.kt](src/WindowReview.kt) when the input already exists as one immutable AAC segment. The caller owns capture, decoding and the source clock. The prototype accepts a 16 kHz mono float array between 100 ms and 10 minutes. For long input, prefer the streaming API to avoid an extra full-window float array. A 120 s input occupies 7.68 MB before any acoustic inference. Run this on a worker thread.

```kotlin
val review = reviewWindow(privateModelPath, decodedMono16k, mediaStartMs)
when (review) {
    is WindowReview.Ready -> appendCandidate(review)
    is WindowReview.Unavailable -> recordFailureCode(review.reason)
}
```

Each successful call gets an independent anonymous epoch ID. Store it alongside the source session, segment ID, media offset and model version. A slot can be compared only within its own epoch. Record the whole window as a new evidence revision. Use the source segment and analysis version as the retry key. The clock is media-relative and half-open, with a 10 ms raw time grid, millisecond edge padding, and the end clipped to whole milliseconds of captured audio. Silence is omitted. A slot with concurrent or uncertain speech has no `suggestedSlot`. A suspected overlap with no primary activity has an empty slot list and `overlapRisk=true`. A positive suggestion is an anonymous acoustic hypothesis.

The adapter uses the primary activity thresholds from the pinned model runtime and an independent lower-threshold overlap check on the same scores. See [the meeting evidence](../RESEARCH.md#25--suppress-risky-single-speaker-claims-using-the-same-probabilities). It never rewrites speaker labels, verbatim text or prior annotations. The caller decides whether to present a review suggestion.

For an optional app implementation:

1. Keep the baseline analysis available. User opt-in and a verified app-private model path precede native startup. Package the production Kotlin files and matched libraries, excluding `Probe.kt`. Retain the [JNI method and class names during shrinking](https://developer.android.com/topic/performance/app-optimization/keep-rule-examples) and run an installed release-mode check.
2. Use a [nonexported Android service in a private process](https://developer.android.com/guide/topics/manifest/service-element) such as `android:process=":review"`. Keep the recorder, app UI and other native inference runtimes out of this worker. The [NDK runtime guidance](https://developer.android.com/ndk/guides/cpp-support) cautions against mixing multiple static C++ runtimes. A separate process still shares app permissions and does not establish a separate security principal.
3. Send compact internal session and segment references or a read-only [file descriptor](https://developer.android.com/reference/android/os/ParcelFileDescriptor). Decode in that process. The [shared Binder transaction buffer](https://developer.android.com/reference/android/os/TransactionTooLargeException) is limited. Thirty seconds of raw float PCM already occupy 1.92 MB. Persist results privately and return a compact completion ID for large responses.
4. Recheck consent, retention, segment revision and session status before starting and before committing. Discard a result if its source was deleted or replaced. Keep a bounded queue with one active inference. Defer optional work during thermal pressure and leave recording independent of queue capacity.
5. A model failure, missing library or invalid input returns a generic status. Cancellation propagates. Handle native process death, timeout, low memory and retries in the caller. Preserve the baseline and unresolved status on failure. A native abort cannot be made safe by Kotlin exception handling alone.

The [first API 33 run](https://github.com/fire17/ChronicleAtlas/actions/runs/50732553759) observed 1,201 frames on 12 seconds of generated speech, including a final 10 ms beyond the input. The 150 pushes took 4,486 ms in total, the longest took 4,458 ms, opening took 1,202 ms and finalization took 1,829 ms. The first frame arrived after 8.16 s of input and 12.62 s of wall clock from the start of paced playback, excluding initialization. Large inference bursts reinforce the need for asynchronous execution.

## Compatibility and notices

The [cross-platform check](https://github.com/fire17/ChronicleAtlas/actions/runs/50733148553) compared every score on the 12 s generated signal with the pinned Linux C API and compared anonymous activity and overlap flags at millisecond resolution. On that fixture the mean absolute score difference was 0.00003389, the maximum was 0.01148 and all 12,000 ms of derived activity matched. The guard rejects a mean absolute difference above 0.01 or timing disagreement beyond 2% of the input. It cannot detect effects outside that fixture or estimate human speaker accuracy.

The [notice staging script](notices.sh) runs in Actions after each native build. Its verified contents are in `$RUNNER_TEMP/chronicle-native-<ABI>/notices` and include a checksum manifest, upstream NeMo, ggml, [parakeet.cpp MIT](https://github.com/jason-ni/parakeet.cpp/blob/1675ee5b612b629645e3bb4b42f671da27a76d5b/LICENSE), Android NDK, LLVM toolchain, Kotlin, and [OpenMDW 1.1](https://github.com/OpenMDW/openmdw/blob/b26b32b34ad2edcc29a7707abb68dcfb25a538c1/1.1/LICENSE.OpenMDW-1.1) notices. The build corrects the 64-bit tensor-count logging format inside the temporary upstream checkout and records that change. Keep applicable notices visible in any distributed app. Check them against the actual final package. Keep the separate model opt-in explicit.

The [src directory](src) contains only the production adapter files `NativeDiarizer.kt` and `WindowReview.kt`. Both probe classes belong exclusively to CI. Use the same source revision for Kotlin and each ABI. A bridge version check rejects mismatches. The optional workflow input `burst` adds five longer timing variants on generated speech. The [held-out room study](../RESEARCH.md#27--shorter-native-bursts-and-speaker-state-cost) rejected all three reduced-context candidates on quality grounds.

## Repeated windows from one recording

```kotlin
SessionWindowReviewer(privateModelPath, sessionToken).use { worker ->
    for (chunk in readyChunks) {
        val review = worker.reviewWindow(sessionToken, chunk.pcm, chunk.mediaStartMs)
        storeReviewIfCurrent(chunk, review)
    }
}
```

Use a fresh opaque session token for each recording. The worker retains verified model weights and up to six compiled graph shapes within the process. Each completed epoch must flush before reuse. [The upstream reset](https://github.com/NVIDIA/NeMo-Speech.cpp/blob/v0.3.1/src/asr/diar/diar_pipeline.cpp) clears the logical speaker cache, timing, feature history, audio and probabilities. The next result has a different anonymous epoch ID. A mismatched token closes the worker. Check remaining recording permissions and model availability before each call and close the worker at deletion or session end. The adapter has no persistence. Logical reset does not securely erase previously allocated process memory or link a returning voice to its earlier anonymous slot.

The optional `rightFrames` and `cacheFrames` controls on the raw JNI class are for reproducible experiments. The higher-level window API keeps the full 264-frame speaker cache and one frame of right context. The [timing comparison](../RESEARCH.md#28--android-burst-timing-with-repeated-synthetic-speech) found shorter bursts on some smaller configurations alongside a substantial increase in assignment errors on the meeting evaluation.

## Research on continuous epochs

The [experimental reviewer](research/EpochReviewer.kt) and [emulator probe](research/EpochProbe.kt) are compiled only in the standalone test harness. They explore a second pass over consecutive sealed files. The app's existing single-file path is unchanged.

Each call consumes one decoded file and returns zero to two completed results in media order, plus at most one pending reference. The caller can immediately submit another file. This is important for clients that cannot wait for a later request while a first request is still outstanding. On pause or normal completion call `flush`. On withdrawal close and discard the pending reference. On rejection, service loss or a timeout, return to the previous durable file boundary and use the independent fallback.

The reviewer uses at most 95 s of uninterrupted media in a native stream. Each completed file result carries its own source offsets and a shared anonymous epoch ID. A media gap, wall-clock discontinuity beyond 1 ms, explicit route change or capacity limit starts a fresh native epoch. A token mismatch aborts the reviewer. The caller must check the file revision and current authorization before submission and again before publishing. No slot ID is meaningful after a reset. No acoustic state is checkpointed on disk.

The pending file can be released once scores extend 1,120 ms past its end. This margin covers the combined 229 ms onset padding, 79 ms offset padding, 296 ms merge gap and 511 ms minimum event duration. A short final input with insufficient context forces a full flush. The reviewer owns at most 9,510 × 8 float32 probabilities, or 304,320 bytes of score payload. It clears temporary Kotlin input packets and stored score arrays after use. The caller owns the original input array. Native runtime buffers, model weights, graph caches, Kotlin objects and output spans require additional memory. The adapter makes no secure-erasure guarantee.

The API 33 probe generates a continuous signal from a repeated synthetic fixture, splits it at the 16 kHz sample lengths of 234, 352 and 704 AAC frames and compares all emitted spans to a separate replay of the joined audio. It also exercises gap reset, terminal flush, owner isolation and invalid input. The probe operates on PCM and does not assess physical microphone recordings, AAC quality, battery use or anonymous speaker accuracy.
