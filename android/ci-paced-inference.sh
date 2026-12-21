#!/usr/bin/env bash
set -euo pipefail
test "${GITHUB_ACTIONS:-}" = true
test "${RUNNER_ENVIRONMENT:-}" = github-hosted
[[ "$(adb get-serialno)" == emulator-* ]]
test "$(adb shell getprop ro.kernel.qemu | tr -d '\r')" = 1
case "$DURATION" in 180|900|3600) ;; *) exit 1 ;; esac
case "$WINDOW" in 10|30) ;; *) exit 1 ;; esac
timeout -k 3 60 adb install -t android/app/build/outputs/apk/debug/app-debug.apk
timeout -k 3 60 adb install -t android/app/build/outputs/apk/androidTest/debug/app-debug-androidTest.apk
bash android/device-metrics.sh > device-metrics.jsonl &
metrics=$!
log="$RUNNER_TEMP/paced-inference.log"
finish() {
  kill "$metrics" || true
  wait "$metrics" || true
  grep -o 'AtlasPaced {.*}' "$log" | sed 's/^AtlasPaced //' > paced-inference.jsonl || true
}
trap finish EXIT
timeout --foreground -k 10 "$((DURATION+1550))" adb shell am instrument -w \
  -e class org.chronicleatlas.app.PacedInferenceTest -e pacedInference synthetic \
  -e paceSeconds "$DURATION" -e paceWindow "$WINDOW" \
  org.chronicleatlas.app.test/androidx.test.runner.AndroidJUnitRunner | tee "$log"
grep -F 'OK (1 test)' "$log"
grep -F '"stage":"passed"' "$log"
{
  echo '### Paced Android speech fixture'
  echo
  echo 'The whole run uses the regular on-device analysis queue. Each complete fixture repeats the same two synthetic English clips. The rest is intentional digital silence. Results estimate throughput on this emulator and cannot establish the accuracy of natural conversation transcriptions.'
  echo
  echo 'Completion latency runs from the first observation of a queued segment through the first observation of its database completion. A quarter-second poll can miss short delays. Clip start deltas use phrase keywords and generated clip positions. They are not word alignment scores.'
  echo
  echo '```json'
  grep -o 'AtlasPaced {.*}' "$log" | sed 's/^AtlasPaced //' | grep -F '"stage":"passed"' | tail -1
  echo '```'
} >> "$GITHUB_STEP_SUMMARY"
