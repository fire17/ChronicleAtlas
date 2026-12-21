#!/usr/bin/env bash
# Temporary model and synthetic speech only. The APK and repository never receive the model.
set -euo pipefail
[[ "${GITHUB_ACTIONS:-false}" == true && -n "${RUNNER_TEMP:-}" ]]
work="$RUNNER_TEMP/chronicle-native-x86_64"
here="$(cd "$(dirname "$0")" && pwd)"
test -f "$work/libchronicle_nemo.so"
cd "$work"
curl_safe=(curl --proto '=https' --proto-redir '=https' --retry 3 --fail --silent --show-error --location)
"${curl_safe[@]}" https://github.com/JetBrains/kotlin/releases/download/v2.1.20/kotlin-compiler-2.1.20.zip -o compiler.zip
echo "a118197b0de55ffab2bc8d5cd03a5e39033cfb53383d6931bc761dec0784891a  compiler.zip" | sha256sum -c -
unzip -q compiler.zip
kotlinc/bin/kotlinc -jvm-target 1.8 -classpath "$ANDROID_HOME/platforms/android-35/android.jar" \
  "$here/src/NativeDiarizer.kt" "$here/src/WindowReview.kt" "$here/Probe.kt" "$here/BurstProbe.kt" \
  "$here/research/EpochReviewer.kt" "$here/research/EpochProbe.kt" \
  -include-runtime -d probe.jar
mkdir dex
"$ANDROID_HOME/build-tools/35.0.1/d8" --release --min-api 26 --lib "$ANDROID_HOME/platforms/android-35/android.jar" --output dex probe.jar
test -f dex/classes.dex
test ! -e dex/classes2.dex
"${curl_safe[@]}" https://huggingface.co/nvidia/Nemotron-3-Diarization/resolve/52a432672732425e4c19765b9fec9b5810e6f4ba/Nemotron-3-Diarization.q8_0.gguf -o model.gguf
echo "08456d9e22cd9a323c0364d98375f3746d6e68507ebb705cd46438c534c7a3a1  model.gguf" | sha256sum -c -
host=nemo-speech-0.3.1-linux-x86_64-cpu.tar.gz
"${curl_safe[@]}" "https://github.com/NVIDIA/NeMo-Speech.cpp/releases/download/v0.3.1/$host" -o "$host"
echo "3613e32436ed8a760b6faafdb70121c53fe2a39341df33182fd946685d712e68  $host" | sha256sum -c -
mkdir host
tar -xzf "$host" --no-same-owner -C host
sudo apt-get update -qq
sudo apt-get install -y -qq espeak-ng ffmpeg
espeak-ng -v en-us -s 145 -w probe.wav 'A local experiment can report when a voice is active. The system hears this synthetic voice without turning on a microphone. Only a generated test pattern is present.'
ffmpeg -nostdin -n -v error -i probe.wav -af 'apad,volume=0.7' -t 12 -ar 16000 -ac 1 -f f32le probe.pcm
test "$(wc -c < probe.pcm)" -eq 768000
echo 'KERNEL=="kvm", GROUP="kvm", MODE="0666", OPTIONS+="static_node=kvm"' | sudo tee /etc/udev/rules.d/99-kvm4all.rules
sudo udevadm control --reload-rules
sudo udevadm trigger --name-match=kvm
