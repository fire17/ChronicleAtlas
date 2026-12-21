#!/usr/bin/env bash
set -euo pipefail
adb install -r -t android/app/build/outputs/apk/debug/app-debug.apk
adb install -r -t android/app/build/outputs/apk/androidTest/debug/app-debug-androidTest.apk
bash android/device-metrics.sh > device-metrics.jsonl &
metrics=$!
finish() {
  rc=$?
  kill "$metrics" || true
  wait "$metrics" || true
  if ((rc!=0)); then
    adb logcat -d -s AtlasWatch ActivityManager AndroidRuntime chromium AtlasSpeech TestRunner | tail -450
  fi
}
trap finish EXIT
args=()
limit=180
if [[ "$1" == voice ]]; then
  limit=930
  args=(-e class org.chronicleatlas.app.SpeechTest -e modelTest yes)
fi
timeout --foreground -k 10 "$limit" adb shell am instrument -w "${args[@]}" org.chronicleatlas.app.test/androidx.test.runner.AndroidJUnitRunner | tee device-test.log
grep -E 'OK \([1-9][0-9]* tests?\)' device-test.log
if [[ "$1" == voice ]]; then
  grep -F '"stage":"transcribed"' device-test.log
fi
