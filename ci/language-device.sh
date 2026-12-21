#!/usr/bin/env bash
set -euo pipefail
[[ "$(adb get-serialno)" == emulator-* ]]
timeout -k 3 60 adb install -t android/app/build/outputs/apk/debug/app-debug.apk
timeout -k 3 60 adb install -t android/app/build/outputs/apk/androidTest/debug/app-debug-androidTest.apk
timeout --foreground -k 10 1000 adb shell am instrument -w -e class org.chronicleatlas.app.LanguageTimingTest -e languages yes org.chronicleatlas.app.test/androidx.test.runner.AndroidJUnitRunner | tee language.log
grep -F 'OK (1 test)' language.log
grep -F 'AtlasLanguage ' language.log | tee -a "$GITHUB_STEP_SUMMARY"
