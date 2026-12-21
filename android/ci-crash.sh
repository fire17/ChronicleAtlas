#!/usr/bin/env bash
# Run only in a fresh GitHub Actions emulator with the debug app + test app installed.
set -euo pipefail
[[ "${GITHUB_ACTIONS:-}" == "true" && "$(adb get-serialno)" == emulator-* ]]
[[ "$(adb shell getprop ro.kernel.qemu | tr -d '\r')" == 1 ||
   "$(adb shell getprop ro.boot.qemu | tr -d '\r')" == 1 ]]
nonce="${GITHUB_RUN_ID}_$RANDOM"
package=org.chronicleatlas.app
runner="$package.test/androidx.test.runner.AndroidJUnitRunner"
test="$package.CrashRecoveryTest"
log="$RUNNER_TEMP/crash-$nonce.log"
adb shell am instrument -w -e class "$test#recordUntilKilled" -e crashPhase capture \
    -e crashNonce "$nonce" "$runner" > "$log" 2>&1 &
pid=$!
for i in $(seq 1 75); do
    if grep -Fq "AtlasCrash READY-$nonce" "$log"; then
        adb shell am force-stop "$package"
        wait "$pid" || true
        adb shell am instrument -w -e class "$test#verifyAfterForceStop" -e crashPhase verify \
            -e crashNonce "$nonce" "$runner" | tee "$log.verified"
        grep -Fq 'OK (1 test)' "$log.verified"
        grep -F "AtlasCrash RECOVERED-$nonce" "$log.verified" | tee -a "$GITHUB_STEP_SUMMARY"
        exit 0
    fi
    if ! kill -0 "$pid" 2>/dev/null; then break; fi
    sleep 1
done
cat "$log"
echo "No live test checkpoint available. Did not force-stop anything."
exit 1
