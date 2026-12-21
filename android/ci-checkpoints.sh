#!/usr/bin/env bash
set -euo pipefail
test "${GITHUB_ACTIONS:-}" = true
test "${RUNNER_ENVIRONMENT:-}" = github-hosted
[[ "$(adb get-serialno)" == emulator-* ]]
test "$(adb shell getprop ro.kernel.qemu | tr -d '\r')" = 1
case "$DURATION" in 180|3600|36000|86400) ;; *) exit 1 ;; esac
case "$TEST_MODE" in tail|grant|inference|combined) ;; *) exit 1 ;; esac
package=org.chronicleatlas.app
runner="$package.test/androidx.test.runner.AndroidJUnitRunner"
suite="$package.CheckpointTest"
nonce="${GITHUB_RUN_ID}_$RANDOM"
test_args=(-e checkpointMode "$TEST_MODE" -e checkpointSeconds "$DURATION" -e checkpointNonce "$nonce")
timeout -k 3 60 adb install -t android/app/build/outputs/apk/debug/app-debug.apk
timeout -k 3 60 adb install -t android/app/build/outputs/apk/androidTest/debug/app-debug-androidTest.apk
adb shell pm grant "$package" android.permission.RECORD_AUDIO
adb shell pm grant "$package" android.permission.POST_NOTIFICATIONS
bash android/device-metrics.sh > device-metrics.jsonl &
metrics=$!
stage="$RUNNER_TEMP/checkpoint-stage.log"
verify="$RUNNER_TEMP/checkpoint-verify.log"
: > "$verify"
finish() {
  kill "$metrics" || true
  wait "$metrics" || true
  grep -h -o 'AtlasCheckpoint {.*}' "$stage" "$verify" | sed 's/^AtlasCheckpoint //' > checkpoint.jsonl || true
}
trap finish EXIT
limit=$((350 + DURATION / 15))
if [[ "$TEST_MODE" == inference || "$TEST_MODE" == combined ]]; then limit=$((limit + 720)); fi
timeout --foreground -k 10 "$limit" adb shell am instrument -w -e class "$suite#stageLongCapture" \
  -e checkpointPhase stage "${test_args[@]}" "$runner" > "$stage" 2>&1 &
capture=$!
last=0
while kill -0 "$capture" 2>/dev/null; do
  if grep -Fq "AtlasCheckpoint READY-$nonce" "$stage"; then break; fi
  if (( SECONDS >= last + 30 )); then
    grep -o 'AtlasCheckpoint {.*}' "$stage" | tail -1 || true
    last=$SECONDS
  fi
  sleep 1
done
if ! grep -Fq "AtlasCheckpoint READY-$nonce" "$stage"; then
  wait "$capture" || true
  tail -60 "$stage"
  echo "No matching synthetic checkpoint reached. No process interrupted."
  exit 1
fi
grep -F '"stage":"checkpoint"' "$stage"
adb shell am force-stop "$package"
wait "$capture" || true
adb shell pm revoke "$package" android.permission.RECORD_AUDIO
timeout --foreground -k 10 220 adb shell am instrument -w -e class "$suite#recoverWithRevokedMicrophone" \
  -e checkpointPhase verify "${test_args[@]}" "$runner" | tee "$verify"
grep -F 'OK (1 test)' "$verify"
grep -F '"stage":"recovered"' "$verify"
if [[ "$TEST_MODE" == inference || "$TEST_MODE" == combined ]]; then
  grep -F '"stage":"inference-complete"' "$stage"
fi
if [[ "$TEST_MODE" == grant || "$TEST_MODE" == combined ]]; then
  grep -F '"stage":"permission-lost"' "$stage"
fi
{
  echo '### Interrupted synthetic capture'
  echo
  echo 'Time is accelerated after any concurrent speech inference and folder tests. The last four synthetic bytes were appended to the open fragment after force-stop to model a torn write.'
  echo
  echo '```json'
  grep -h -o 'AtlasCheckpoint {.*}' "$stage" "$verify" | sed 's/^AtlasCheckpoint //' | grep -E '"stage":"(checkpoint|recovered)"'
  echo '```'
} >> "$GITHUB_STEP_SUMMARY"
