#!/usr/bin/env bash
set -euo pipefail
timeout -k 3 60 adb install -r -t android/app/build/outputs/apk/debug/app-debug.apk
timeout -k 3 60 adb install -r -t android/app/build/outputs/apk/androidTest/debug/app-debug-androidTest.apk
adb shell df -h /data
adb shell dumpsys meminfo | tail -18
bash android/device-metrics.sh > device-metrics.jsonl &
monitor=$!
adb logcat -v raw -s AtlasSoak:I > "$RUNNER_TEMP/soak.log" &
watcher=$!
trap 'kill "$watcher" "$monitor" || true; wait "$monitor" || true; grep "^{" "$RUNNER_TEMP/soak.log" > soak.jsonl || true' EXIT
adb shell am instrument -w -e class org.chronicleatlas.app.SoakTest -e soakSeconds "$DURATION" -e soakSpeed "$SPEED" org.chronicleatlas.app.test/androidx.test.runner.AndroidJUnitRunner | tee "$RUNNER_TEMP/instrument.log"
grep -F 'OK (1 test)' "$RUNNER_TEMP/instrument.log"
grep '"stage":"passed"' "$RUNNER_TEMP/soak.log" | tee -a "$GITHUB_STEP_SUMMARY"
if [[ "$DURATION" == 180 && "$SPEED" == 0 ]]; then timeout -k 5 130 bash android/ci-crash.sh; fi
