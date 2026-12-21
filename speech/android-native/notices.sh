#!/usr/bin/env bash
# Collect verified upstream notices next to the temporary library in Actions.
set -euo pipefail
[[ "${GITHUB_ACTIONS:-false}" == true && -n "${RUNNER_TEMP:-}" ]]
case "${1:-}" in arm64-v8a|x86_64) abi="$1";; *) exit 2;; esac
root="$RUNNER_TEMP/chronicle-native-$abi"
ndk="$ANDROID_HOME/ndk/29.0.14206865"
test -s "$root/libchronicle_nemo.so"
mkdir "$root/notices"
cd "$root/notices"
cp "$root/nemo/LICENSE" NeMo-Apache-2.0.txt
cp "$root/nemo/NOTICE" NeMo-NOTICE.txt
cp "$root/nemo/THIRD_PARTY_NOTICES.md" NeMo-third-party.txt
cp "$root/nemo/llama.cpp/LICENSE" ggml-MIT.txt
cp "$ndk/NOTICE" Android-NDK.txt
cp "$ndk/NOTICE.toolchain" Android-NDK-toolchain.txt
test -s Android-NDK.txt
test -s Android-NDK-toolchain.txt
fetch_notice() {
  curl --proto '=https' --proto-redir '=https' --fail --retry 3 --silent --show-error --location \
    "https://raw.githubusercontent.com/$1" -o "$2"
}
fetch_notice jason-ni/parakeet.cpp/1675ee5b612b629645e3bb4b42f671da27a76d5b/LICENSE parakeet-MIT.txt
fetch_notice OpenMDW/openmdw/b26b32b34ad2edcc29a7707abb68dcfb25a538c1/1.1/LICENSE.OpenMDW-1.1 OpenMDW-1.1.txt
fetch_notice JetBrains/kotlin/658a2010b15a22583f9841e1a2d4bddf1baac612/license/LICENSE.txt Kotlin-Apache-2.0.txt
sha256sum -c - <<'SUMS'
eaaca34b26b27c7be5a5099a0b9ddf9913f2db0aa96f6d5854435f2916d6fdc3  NeMo-Apache-2.0.txt
d5ea773d67035e676503579ecf7d5836a124649d7fe99d59ec3c50cd101e1a80  NeMo-NOTICE.txt
209012f6c9cef085efc58ebf3609d502eb8446db4580bd5267fa36b285b23d4f  NeMo-third-party.txt
94f29bbed6a22c35b992c5c6ebf0e7c92f13b836b90f36f461c9cf2f0f1d010d  ggml-MIT.txt
a1d976e0b0fa0eac239f45816ca35e42f94d6a72ca8af24ca357c9e932df14cc  parakeet-MIT.txt
2ab44b68365473c112f5092211a38f231cb23e50de68b75a13369adbd76a74df  OpenMDW-1.1.txt
cfc7749b96f63bd31c3c42b5c471bf756814053e847c10f3eb003417bc523d30  Kotlin-Apache-2.0.txt
SUMS
cat > Origins.txt <<'ORIGINS'
Chronicle Android diarization adapter
This optional CPU adapter builds selected source files from NeMo-Speech.cpp v0.3.1.
The build applies NVIDIA's upstream patch series to its pinned ggml and llama.cpp sources.
ChronicleAtlas adjusts the GGUF tensor count diagnostic for the 64-bit Android build.
NVIDIA Corporation and affiliates, NeMo-Speech.cpp
https://github.com/NVIDIA/NeMo-Speech.cpp/tree/abb0523d8c9cd47737ebf0f6cbe389e5537ff0f8
ggml authors, llama.cpp and ggml
https://github.com/ggml-org/llama.cpp/tree/bd4f514db14d87fded667787a7a963bfbaa98e89
Jason Ni, parakeet.cpp
https://github.com/jason-ni/parakeet.cpp/tree/1675ee5b612b629645e3bb4b42f671da27a76d5b
Android NDK 29.0.14206865, LLVM libc++ and linked runtime components
https://developer.android.com/ndk/guides/cpp-support
JetBrains and contributors, Kotlin runtime
https://github.com/JetBrains/kotlin/tree/658a2010b15a22583f9841e1a2d4bddf1baac612
NVIDIA Nemotron 3 Diarization, unmodified Q8 GGUF, separate model download
https://huggingface.co/nvidia/Nemotron-3-Diarization/tree/52a432672732425e4c19765b9fec9b5810e6f4ba
OpenMDW 1.1 applies to the model materials.
https://openmdw.ai/license/1-1/
ORIGINS
sha256sum -- *.txt > SHA256SUMS
wc -c -- *.txt
