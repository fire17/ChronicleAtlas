#!/usr/bin/env bash
set -euo pipefail
test "${GITHUB_ACTIONS:-}" = true
test "${RUNNER_ENVIRONMENT:-}" = github-hosted
test "$(adb shell getprop ro.kernel.qemu | tr -d '\r')" = 1
timeout -k 3 60 adb install -t android/app/build/outputs/apk/debug/app-debug.apk
timeout -k 3 60 adb install -t android/app/build/outputs/apk/androidTest/debug/app-debug-androidTest.apk
run_folder_phase() {
  local method=$1 phase=$2
  timeout --foreground -k 10 230 adb shell am instrument -w \
    -e class "org.chronicleatlas.app.FolderBackupTest#$method" -e folderTest yes -e phase "$phase" \
    org.chronicleatlas.app.test/androidx.test.runner.AndroidJUnitRunner | tee "$RUNNER_TEMP/folder-$phase.log"
  grep -F 'OK (1 test)' "$RUNNER_TEMP/folder-$phase.log"
}
run_folder_phase realDocumentsUiAndWorkManager stage
grep -F 'AtlasFolder staged' "$RUNNER_TEMP/folder-stage.log"
adb shell am force-stop org.chronicleatlas.app
run_folder_phase coldStartBackfillsOnlyTheUnqueuedSeal recover
grep -F 'AtlasFolder backfilled' "$RUNNER_TEMP/folder-recover.log"
grep -F 'AtlasFolder restored-complete' "$RUNNER_TEMP/folder-recover.log"
grep -F 'AtlasFolder restored-prefix' "$RUNNER_TEMP/folder-recover.log"
grep -F 'AtlasFolder passed' "$RUNNER_TEMP/folder-recover.log"
