#!/usr/bin/env bash
set -euo pipefail
[[ "${GITHUB_ACTIONS:-false}" == true && -n "${RUNNER_TEMP:-}" ]]
work="$RUNNER_TEMP/chronicle-native-x86_64"
cd "$work"
adb wait-for-device
test "$(adb shell getprop ro.build.version.sdk | tr -d '\r')" = 33
test "$(adb shell getprop ro.product.cpu.abi | tr -d '\r')" = x86_64
target="/data/local/tmp/chronicle-diar-$GITHUB_RUN_ID-$GITHUB_RUN_ATTEMPT"
adb shell "mkdir -m 700 $target"
trap 'adb shell "rm -rf $target"' EXIT
adb push dex/classes.dex libchronicle_nemo.so model.gguf probe.pcm "$target/"
adb shell "chmod 400 $target/* && chmod 500 $target/libchronicle_nemo.so"
adb shell "CLASSPATH=$target/classes.dex LD_LIBRARY_PATH=$target app_process -Djava.library.path=$target /system/bin org.chronicleatlas.speech.ProbeKt $target/model.gguf $target/probe.pcm" | tee result.txt
grep '^NATIVE_OK' result.txt | tee -a "$GITHUB_STEP_SUMMARY"
