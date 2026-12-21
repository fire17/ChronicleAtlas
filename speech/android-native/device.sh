#!/usr/bin/env bash
set -euo pipefail
[[ "${GITHUB_ACTIONS:-false}" == true && -n "${RUNNER_TEMP:-}" ]]
work="$RUNNER_TEMP/chronicle-native-x86_64"
here="$(cd "$(dirname "$0")" && pwd)"
cd "$work"
adb wait-for-device
test "$(adb shell getprop ro.build.version.sdk | tr -d '\r')" = 33
test "$(adb shell getprop ro.product.cpu.abi | tr -d '\r')" = x86_64
target="/data/local/tmp/chronicle-diar-$GITHUB_RUN_ID-$GITHUB_RUN_ATTEMPT"
adb shell "mkdir -m 700 $target"
trap 'adb shell "rm -rf $target"' EXIT
adb push dex/classes.dex libchronicle_nemo.so model.gguf probe.pcm "$target/"
adb shell "chmod 400 $target/* && chmod 500 $target/libchronicle_nemo.so"
adb shell "CLASSPATH=$target/classes.dex LD_LIBRARY_PATH=$target app_process -Djava.library.path=$target /system/bin org.chronicleatlas.speech.ProbeKt $target/model.gguf $target/probe.pcm $target" | tee result.txt
grep -E '^(NATIVE_OK|REUSE_OK)' result.txt | tee -a "$GITHUB_STEP_SUMMARY"
adb pull "$target/scores.f32" "$target/bounds.tsv" .
abi="$(find "$work/host" -type f -name 'libnemo_speech_asr_c.so*' -print -quit)"
test -f "$abi"
LD_LIBRARY_PATH="$(dirname "$abi")" PYTHONPATH="$GITHUB_WORKSPACE" python3 -B "$here/parity.py" "$abi" | tee -a "$GITHUB_STEP_SUMMARY"
adb shell "CLASSPATH=$target/classes.dex LD_LIBRARY_PATH=$target app_process -Djava.library.path=$target /system/bin org.chronicleatlas.speech.bench.EpochProbeKt $target/model.gguf $target/probe.pcm" | tee epoch.txt
grep '^EPOCH_OK' epoch.txt | tee -a "$GITHUB_STEP_SUMMARY"
grep '^IDENTITY_OK' epoch.txt | tee -a "$GITHUB_STEP_SUMMARY"
if [[ "${BURST:-false}" == "true" ]]; then
  adb shell "CLASSPATH=$target/classes.dex LD_LIBRARY_PATH=$target app_process -Djava.library.path=$target /system/bin org.chronicleatlas.speech.bench.BurstProbeKt $target/model.gguf $target/probe.pcm" | tee burst.txt
  grep '^BURST_OK' burst.txt
  grep '^BURST_' burst.txt | tee -a "$GITHUB_STEP_SUMMARY"
fi
