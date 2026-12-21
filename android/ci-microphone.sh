#!/usr/bin/env bash
set -euo pipefail
test "${GITHUB_ACTIONS:-}" = true
test "${RUNNER_ENVIRONMENT:-}" = github-hosted
test ! -e /dev/snd && test ! -e /dev/dsp && test ! -e /dev/audio || exit 1
test "$(adb shell getprop ro.kernel.qemu | tr -d '\r')" = 1
test "$PULSE_SERVER" = "unix:$RUNNER_TEMP/atlas-audio/native"
test "$(pactl get-default-source)" = atlas_tone.monitor
pactl list short sources | awk '$2 != "atlas_silent.monitor" && $2 != "atlas_tone.monitor" {exit 1}'
case "$MIC_RATE" in auto|48000|44100) ;; *) exit 1 ;; esac
case "$DURATION" in 120|3600|14400) ;; *) exit 1 ;; esac
xdpyinfo >/dev/null
echo "Isolated sound server clients at boot"
pactl list short clients | awk '{print $2,$3}'
timeout -k 3 60 adb install -t android/app/build/outputs/apk/debug/app-debug.apk
timeout -k 3 60 adb install -t android/app/build/outputs/apk/androidTest/debug/app-debug-androidTest.apk
adb shell locksettings set-disabled false
adb shell settings put secure lock_screen_lock_after_timeout 0
adb shell settings put global stay_on_while_plugged_in 0
adb shell settings put system screen_off_timeout 60000
adb shell input keyevent KEYCODE_WAKEUP
adb shell wm dismiss-keyguard
bash android/device-metrics.sh > device-metrics.jsonl &
metrics=$!
finish() {
  timeout -k 3 8 adb emu avd hostmicoff || true
  kill "$metrics" || true
  wait "$metrics" || true
  grep -o 'AtlasMic {.*}' "$RUNNER_TEMP/microphone.log" | sed 's/^AtlasMic //' > microphone.jsonl || true
  pactl list short source-outputs | wc -l || true
}
trap finish EXIT
# This maps the emulator's virtual microphone to our isolated generated signal.
adb emu avd hostmicon
timeout --foreground -k 10 "$((DURATION + 210))" adb shell am instrument -w \
  -e class org.chronicleatlas.app.MicrophoneTest -e isolatedMic synthetic-997 -e micSeconds "$DURATION" -e micRate "$MIC_RATE" \
  org.chronicleatlas.app.test/androidx.test.runner.AndroidJUnitRunner | tee "$RUNNER_TEMP/microphone.log"
grep -F '"stage":"passed"' "$RUNNER_TEMP/microphone.log"
grep -F 'OK (1 test)' "$RUNNER_TEMP/microphone.log"
