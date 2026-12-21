#!/usr/bin/env bash
set -euo pipefail
timeout -k 3 60 adb install -r -t android/app/build/outputs/apk/debug/app-debug.apk
timeout -k 3 60 adb install -r -t android/app/build/outputs/apk/androidTest/debug/app-debug-androidTest.apk
bash android/device-metrics.sh > device-metrics.jsonl &
metrics=$!
adb logcat -s AtlasWatch ActivityManager AndroidRuntime chromium AtlasSpeech TestRunner > "$RUNNER_TEMP/signals" &
watcher=$!
finish() {
  rc=$?
  kill "$watcher" "$metrics" || true
  wait "$metrics" || true
  if ((rc!=0)); then
    tail -450 "$RUNNER_TEMP/signals" || true
    timeout -k 3 10 adb logcat -d -s AtlasWatch ActivityManager AndroidRuntime chromium AtlasSpeech TestRunner | tail -90 || true
  fi
}
trap finish EXIT
args=()
limit=180
if [[ "$1" == voice || "$1" == voice-review ]]; then
  limit=930
  args=(-e class org.chronicleatlas.app.SpeechTest -e modelTest yes)
  if [[ "$1" == voice-review ]]; then
    args+=(-e acousticTest yes)
    limit=1320
  fi
fi
timeout --foreground -k 10 "$limit" adb shell am instrument -w "${args[@]}" org.chronicleatlas.app.test/androidx.test.runner.AndroidJUnitRunner | tee device-test.log
grep -E 'OK \([1-9][0-9]* tests?\)' device-test.log
if [[ "$1" == voice || "$1" == voice-review ]]; then
  grep -F '"stage":"transcribed"' device-test.log
fi
if [[ "$1" == voice-review ]]; then
  grep -F '"stage":"reviewed"' device-test.log
fi
