#!/usr/bin/env bash
set -euo pipefail
test "${GITHUB_ACTIONS:-}" = true
test "$(adb shell getprop ro.kernel.qemu | tr -d '\r')" = 1
timeout -k 3 60 adb install -r -t android/app/build/outputs/apk/debug/app-debug.apk
timeout -k 3 60 adb install -r -t android/app/build/outputs/apk/androidTest/debug/app-debug-androidTest.apk
timeout --foreground -k 10 230 adb shell am instrument -w \
  -e class org.chronicleatlas.app.FolderBackupTest -e folderTest yes \
  org.chronicleatlas.app.test/androidx.test.runner.AndroidJUnitRunner | tee folder-test.log
grep -F 'AtlasFolder passed' folder-test.log
grep -F 'OK (1 test)' folder-test.log
