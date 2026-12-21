# Local Android diarization experiment

This directory is isolated from the phone app. It contains an original JNI adapter, Kotlin caller, fixture generator and reproducible CI scripts. The probe emits anonymous frame scores. It opens no microphone, assigns no names and transcribes no words. It does not install an APK.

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
