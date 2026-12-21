#!/usr/bin/env bash
set -euo pipefail
gradle -p android :app:installDebug :app:installDebugAndroidTest --parallel --build-cache --console=plain
adb logcat -v raw -s AtlasSoak:I > "$RUNNER_TEMP/soak.log" &
watcher=$!
trap 'kill "$watcher" || true; grep "^{" "$RUNNER_TEMP/soak.log" > soak.jsonl || true' EXIT
adb shell am instrument -w -e class org.chronicleatlas.app.SoakTest -e soakSeconds "$DURATION" -e soakSpeed "$SPEED" org.chronicleatlas.app.test/androidx.test.runner.AndroidJUnitRunner | tee "$RUNNER_TEMP/instrument.log"
grep -F 'OK (1 test)' "$RUNNER_TEMP/instrument.log"
grep '"stage":"passed"' "$RUNNER_TEMP/soak.log" | tee -a "$GITHUB_STEP_SUMMARY"
if [[ "$DURATION" == 180 && "$SPEED" == 0 ]]; then bash android/ci-crash.sh; fi
