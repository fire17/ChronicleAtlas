#!/usr/bin/env bash
set -euo pipefail
test "${GITHUB_ACTIONS:-}" = true
test "${RUNNER_ENVIRONMENT:-}" = github-hosted
[[ "$(adb get-serialno)" == emulator-* ]]
test "$(adb shell getprop ro.kernel.qemu | tr -d '\r')" = 1
case "$CATALOG_SIZE" in 100|1000|3000) ;; *) exit 1 ;; esac
timeout -k 3 60 adb install -t android/app/build/outputs/apk/debug/app-debug.apk
timeout -k 3 60 adb install -t android/app/build/outputs/apk/androidTest/debug/app-debug-androidTest.apk
adb shell pm grant org.chronicleatlas.app android.permission.RECORD_AUDIO
adb shell pm grant org.chronicleatlas.app android.permission.POST_NOTIFICATIONS
adb shell settings put system screen_off_timeout 600000
bash android/device-metrics.sh > device-metrics.jsonl &
metrics=$!
log="$RUNNER_TEMP/catalog.log"
finish() {
  kill "$metrics" || true
  wait "$metrics" || true
  grep -o 'AtlasCatalog {.*}' "$log" | sed 's/^AtlasCatalog //' > catalog.jsonl || true
}
trap finish EXIT
run_phase() {
  timeout --foreground -k 5 360 adb shell am instrument -w \
    -e class org.chronicleatlas.app.CatalogTest -e catalog synthetic-metadata \
    -e catalogSize "$CATALOG_SIZE" -e catalogPhase "$1" \
    org.chronicleatlas.app.test/androidx.test.runner.AndroidJUnitRunner | tee -a "$log"
}
run_phase create
grep -F '"stage":"ready-to-reboot"' "$log"
# Only a fresh, disposable emulator reaches this point. Verify a different Android boot.
before=$(adb shell settings get global boot_count | tr -d '\r')
[[ "$before" =~ ^[0-9]+$ ]]
adb reboot
timeout -k 5 180 adb wait-for-device
for attempt in {1..90}; do
  if [[ "$(adb shell getprop sys.boot_completed 2>/dev/null | tr -d '\r')" == 1 ]] &&
     [[ "$(adb shell settings get global boot_count 2>/dev/null | tr -d '\r')" != "$before" ]]; then
    break
  fi
  sleep 2
done
after=$(adb shell settings get global boot_count | tr -d '\r')
[[ "$after" =~ ^[0-9]+$ && "$after" -gt "$before" ]]
test "$(adb shell getprop sys.boot_completed | tr -d '\r')" = 1
adb shell input keyevent KEYCODE_WAKEUP
adb shell wm dismiss-keyguard
run_phase verify
grep -F '"stage":"reboot-passed"' "$log"
test "$(grep -Fc 'OK (1 test)' "$log")" -eq 2
{
  echo '### Android session metadata catalog'
  echo
  echo 'Each series makes 20 WebView requests through the app while synthetic audio records. The edits series updates one session before each request. CPU time includes the test and capture service. Elapsed bridge times include callback scheduling, JSON parsing and updates to a JavaScript map.'
  echo
  echo 'The test also checks pause, stop, deletion, expiry, externally damaged metadata, explicit refresh, reconstruction and a fresh boot.'
  echo
  echo ' ```json'
  grep -o 'AtlasCatalog {.*}' "$log" | sed 's/^AtlasCatalog //'
  echo ' ```'
} >> "$GITHUB_STEP_SUMMARY"
