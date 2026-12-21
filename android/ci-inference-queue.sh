#!/usr/bin/env bash
set -euo pipefail
test "${GITHUB_ACTIONS:-}" = true
test "${RUNNER_ENVIRONMENT:-}" = github-hosted
[[ "$(adb get-serialno)" == emulator-* ]]
test "$(adb shell getprop ro.kernel.qemu | tr -d '\r')" = 1
timeout -k 3 60 adb install -t android/app/build/outputs/apk/debug/app-debug.apk
timeout -k 3 60 adb install -t android/app/build/outputs/apk/androidTest/debug/app-debug-androidTest.apk
package=org.chronicleatlas.app
nonce="${GITHUB_RUN_ID}_$RANDOM"
runner="$package.test/androidx.test.runner.AndroidJUnitRunner"
args=(-e class "$package.InferenceScheduleTest" -e queueTest synthetic -e queueRun "$nonce")
create="$RUNNER_TEMP/queue-create.log"
verify="$RUNNER_TEMP/queue-verify.log"
finish() {
  grep -ho 'AtlasQueue {.*}' "$create" "$verify" 2>/dev/null | sed 's/^AtlasQueue //' > queue.jsonl || true
}
trap finish EXIT
timeout --foreground -k 10 1080 adb shell am instrument -w "${args[@]}" -e queuePhase create "$runner" > "$create" 2>&1 &
pid=$!
for second in $(seq 1 1075); do
  if grep -Fq '"stage":"force-stop"' "$create"; then
    adb shell am force-stop "$package"
    wait "$pid" || true
    grep -o 'AtlasQueue {.*}' "$create"
    timeout --foreground -k 10 900 adb shell am instrument -w "${args[@]}" -e queuePhase verify "$runner" | tee "$verify"
    grep -F 'OK (1 test)' "$verify"
    grep -F '"stage":"passed"' "$verify"
    {
      echo '### WorkManager handoff and process death'
      echo
      echo 'The first worker is deliberately held while concurrent requests arrive. The second exits its queue gate before a single late database insert, then remains visible as running to WorkManager. Force-stop occurs with one committed row lacking a wake, one sealed session blocked behind the test SQL writer and one open partial file. Relaunch must drain all three without microphone access. Disabling and reinstalling the engine must preserve edited evidence, discard old pending work and require explicit authorization for the imported session.'
      echo
      echo ' ```json'
      grep -ho 'AtlasQueue {.*}' "$create" "$verify" | sed 's/^AtlasQueue //'
      echo ' ```'
    } >> "$GITHUB_STEP_SUMMARY"
    exit 0
  fi
  if ! kill -0 "$pid" 2>/dev/null; then break; fi
  sleep 1
done
tail -80 "$create"
echo 'No durable synthetic checkpoint. No app was force-stopped.'
exit 1
