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
case "${MIC_SOURCE_KIND:-tone}" in
  tone)
    case "$DURATION" in 120|3600|14400) ;; *) exit 1 ;; esac
    source_kind=synthetic-997
    overhead=210
    screen_timeout=60000
    ;;
  synthetic-chirp)
    test "$DURATION" = 120
    case "$MIC_TRIAL" in control|blocked|buffered) ;; *) exit 1 ;; esac
    source_kind=synthetic-chirp
    overhead=260
    screen_timeout=120000
    ;;
  synthetic-english)
    case "$DURATION" in 180|900|3600|10800) ;; *) exit 1 ;; esac
    case "$WINDOW" in 10|30) ;; *) exit 1 ;; esac
    source_kind=synthetic-english
    for option in "$MIC_REVIEW" "$MIC_QUIET" "$MIC_CAPTIONS" "$MIC_BACKLOG"; do
      case "$option" in true|false) ;; *) exit 1 ;; esac
    done
    overhead=3300
    screen_timeout=1800000
    ;;
  *) exit 1 ;;
esac
xdpyinfo >/dev/null
echo "Isolated sound server clients at boot"
pactl list short clients | awk '{print $2,$3}'
timeout -k 3 60 adb install -t android/app/build/outputs/apk/debug/app-debug.apk
timeout -k 3 60 adb install -t android/app/build/outputs/apk/androidTest/debug/app-debug-androidTest.apk
adb shell locksettings set-disabled false
adb shell settings put secure lock_screen_lock_after_timeout 0
adb shell settings put global stay_on_while_plugged_in 0
adb shell settings put system screen_off_timeout "$screen_timeout"
adb shell input keyevent KEYCODE_WAKEUP
adb shell wm dismiss-keyguard
bash android/device-metrics.sh > device-metrics.jsonl &
metrics=$!
speech_pid=
finish() {
  timeout -k 3 8 adb emu avd hostmicoff || true
  if [[ -n "$speech_pid" ]]; then
    kill "$speech_pid" 2>/dev/null || true
    wait "$speech_pid" || true
  fi
  kill "$metrics" || true
  wait "$metrics" || true
  grep -o 'AtlasMic {.*}' "$RUNNER_TEMP/microphone.log" | sed 's/^AtlasMic //' > microphone.jsonl || true
  pactl list short source-outputs | wc -l || true
}
trap finish EXIT
# This maps the emulator's virtual microphone to our isolated generated signal.
adb emu avd hostmicon
if [[ "$source_kind" == synthetic-english || "$source_kind" == synthetic-chirp ]]; then
  python3 android/ci-locked-speech.py &
  speech_pid=$!
fi
timeout --foreground -k 10 "$((DURATION + overhead))" adb shell am instrument -w \
  -e class org.chronicleatlas.app.MicrophoneTest -e isolatedMic "$source_kind" \
  -e micReview "${MIC_REVIEW:-false}" -e micQuiet "${MIC_QUIET:-false}" -e micCaptions "${MIC_CAPTIONS:-false}" \
  -e micBacklog "${MIC_BACKLOG:-false}" -e micTrial "${MIC_TRIAL:-tone}" -e micWindow "${WINDOW:-30}" -e micSeconds "$DURATION" -e micRate "$MIC_RATE" \
  org.chronicleatlas.app.test/androidx.test.runner.AndroidJUnitRunner | tee "$RUNNER_TEMP/microphone.log"
grep -F '"stage":"passed"' "$RUNNER_TEMP/microphone.log"
if [[ -n "$speech_pid" ]]; then
  wait "$speech_pid"
  speech_pid=
fi
grep -F 'OK (1 test)' "$RUNNER_TEMP/microphone.log"
