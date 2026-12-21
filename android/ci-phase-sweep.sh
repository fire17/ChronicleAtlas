#!/usr/bin/env bash
set -euo pipefail
test "${GITHUB_ACTIONS:-}" = true
test "${RUNNER_ENVIRONMENT:-}" = github-hosted
[[ "$(adb get-serialno)" == emulator-* ]]
test "$(adb shell getprop ro.kernel.qemu | tr -d '\r')" = 1
case "$MODE" in fixed|early|both) ;; *) exit 1 ;; esac
case "$WINDOW" in 10|30|both) ;; *) exit 1 ;; esac
timeout -k 3 60 adb install -t android/app/build/outputs/apk/debug/app-debug.apk
timeout -k 3 60 adb install -t android/app/build/outputs/apk/androidTest/debug/app-debug-androidTest.apk
bash android/device-metrics.sh > device-metrics.jsonl &
metrics=$!
log="$RUNNER_TEMP/phase-sweep.log"
extract() {
  grep -o 'AtlasPhase {.*}' "$log" | sed 's/^AtlasPhase //' > phase-sweep.jsonl
}
finish() {
  kill "$metrics" || true
  wait "$metrics" || true
  extract || true
}
trap finish EXIT
timeout --foreground -k 10 3850 adb shell am instrument -w \
  -e class org.chronicleatlas.app.PhaseSweepTest -e phaseSweep synthetic \
  -e phaseWindow "$WINDOW" -e phaseMode "$MODE" \
  org.chronicleatlas.app.test/androidx.test.runner.AndroidJUnitRunner | tee "$log"
grep -F 'OK (1 test)' "$log"
grep -F '"stage":"passed"' "$log"
extract
python3 - <<'PY' >> "$GITHUB_STEP_SUMMARY"
import json
import os
from pathlib import Path

rows = [json.loads(line) for line in Path("phase-sweep.jsonl").read_text().splitlines()]
source = next(r for r in rows if r["stage"] == "source")
policies = ["fixed","early"] if os.environ["MODE"] == "both" else [os.environ["MODE"]]
windows = ["10","30"] if os.environ["WINDOW"] == "both" else [os.environ["WINDOW"]]
expected = {f"{p}-{w}" for p in policies for w in windows}
profiles = {r["profile"]:r for r in rows if r["stage"] == "profile"}
assert set(profiles) == expected
print("### Android speech boundary experiment")
print()
print(f"One {source['mediaMs']/1000:.3f} s synthetic stream encoded on the device. "
      f"The continuous reference decode lagged source PCM by {source['aacDelaySamples']} samples "
      f"({source['aacDelaySamples']/24:.2f} ms). The minimum normalized correlation across copies was "
      f"{min(source['similarityPermille'])/1000:.3f}. Each policy receives the same AAC packets. "
      "A forced seal in silence after every cell resets the phase for the next cell.")
print()
print("| Policy | Segments | Active 20 / 100 ms | Token edits | Insert / omit / substitute | Repeated boundary words | Silent tokens | Elapsed / CPU |")
print("|---|---:|---:|---:|---:|---:|---:|---:|")
for p,r in profiles.items():
    print(f"| {p} | {r['segments']} | {r['active20']} / {r['active100']} | {r['tokenEdits']} / {r['referenceTokens']} "
          f"| {r['insertionCount']} / {r['omissionCount']} / {r['substitutionCount']} | {r['repeatedBoundaryWords']} "
          f"| {r['silentTokens']} | {r['wallMs']/1000:.2f} / {r['processCpuMs']/1000:.2f} s |")
print()
print("| Policy | Cell | Cuts inside pair | Active 20 / 100 ms | Edits | Opening p95 | End to seal | Repeated words |")
print("|---|---|---:|---:|---:|---:|---:|---:|")
for profile in profiles:
    cells = [r for r in rows if r["stage"] == "cell" and r["profile"] == profile]
    assert len(cells) == source["cellCount"] == len({r["cell"] for r in cells})
    for r in cells:
        opening = r["clipStartDeltaP95Ms"]
        label = f"{opening} ms" if opening >= 0 else "unavailable"
        print(f"| {profile} | {r['cell']} | {r['splitCount']} | {r['active20']} / {r['active100']} "
              f"| {r['tokenEdits']} | {label} | {r['expectedEndToSealMs']} ms | {r['repeatedBoundaryWords']} |")
print()
print("The active column counts cuts with energy on both flanks in decoded AAC. "
      "Within each flank, one 20 ms block must reach 184 PCM16 RMS units. "
      "The 100 ms measure uses five blocks per flank. A repeated boundary word is an exact suffix of one segment "
      "matching the next segment’s prefix. End to seal is the remaining media duration after the aligned pair ends, "
      "excluding inference. Timings reflect accelerated replay on this runner. The test uses two generated phrases.")
PY
