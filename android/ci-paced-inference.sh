#!/usr/bin/env bash
set -euo pipefail
test "${GITHUB_ACTIONS:-}" = true
test "${RUNNER_ENVIRONMENT:-}" = github-hosted
[[ "$(adb get-serialno)" == emulator-* ]]
test "$(adb shell getprop ro.kernel.qemu | tr -d '\r')" = 1
case "$DURATION" in 180|900|3600) ;; *) exit 1 ;; esac
case "$CADENCE" in per-window|fixed30|fixed30-1500|fixed30-8000) ;; *) exit 1 ;; esac
case "$QUIET" in true|false) ;; *) exit 1 ;; esac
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
  -e paceSeconds "$DURATION" -e paceWindow "$WINDOW" -e paceCadence "$CADENCE" -e paceQuiet "$QUIET" \
  org.chronicleatlas.app.test/androidx.test.runner.AndroidJUnitRunner | tee "$log"
grep -F 'OK (1 test)' "$log"
grep -F '"stage":"passed"' "$log"
{
  echo '### Paced Android speech fixture'
  echo
  echo 'The whole run uses the regular on-device analysis queue. Each complete fixture repeats the same two synthetic English clips. The rest is intentional digital silence. Results estimate throughput on this emulator and cannot establish the accuracy of natural conversation transcriptions.'
  echo
  echo 'The fixed30 cadence repeats an identical pair every 720,000 PCM samples. A recording rollover can split the pair. The per-window stress cadence starts a pair in each full nominal window, changing speech density when window size changes.'
  echo
  echo 'The fixed30 suffix changes the lead from 250 ms to 1500 or 8000 ms. Cuts use actual sealed boundaries. The cuts object uses submitted PCM. The alignedCuts object adds the measured lag of the first AAC copy. A 20 ms source block with RMS at least 184 PCM16 units is active. A side is active over 100 ms if any of five such blocks is active. These energy measurements cannot identify speech. Timestamp shifts during a recording are outside this test.'
  echo
  echo 'Completion latency starts at the first observed queue entry. Fixture end lag includes waiting for rollover after each complete pair. Both end at an observed database completion with quarter-second polls.'
  echo
  echo 'Clip starts use exact opening token matches after edit alignment. Only word starts and actual row starts count. Merged untimed rows contribute at most one start. The best one-to-one match of two synthetic voices to session labels is counted over matching tokens with an assigned speaker. Unknowns and unmatched tokens are reported separately.'
  echo
  echo '```json'
  grep -o 'AtlasPaced {.*}' "$log" | sed 's/^AtlasPaced //' | grep -F '"stage":"passed"' | tail -1
  echo '```'
} >> "$GITHUB_STEP_SUMMARY"
