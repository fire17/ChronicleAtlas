#!/usr/bin/env bash
set -euo pipefail
test "${GITHUB_ACTIONS:-}" = true
test "${RUNNER_ENVIRONMENT:-}" = github-hosted
[[ "$(adb get-serialno)" == emulator-* ]]
test "$(adb shell getprop ro.kernel.qemu | tr -d '\r')" = 1
case "$API_LEVEL" in 29|33|35|36) ;; *) exit 1 ;; esac
test "$(adb shell getprop ro.build.version.sdk | tr -d '\r')" = "$API_LEVEL"
case "$STUDY" in
  inference|decoder|review) class=PhaseSweepTest ;;
  gate) class=SilentWorkerTest ;;
  tail) class=TailMarkersTest ;;
  *) exit 1 ;;
esac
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
  -e class "org.chronicleatlas.app.$class" -e phaseSweep synthetic \
  -e phaseApi "$API_LEVEL" -e phaseWindow "$WINDOW" -e phaseMode "$MODE" -e phaseStudy "$STUDY" \
  org.chronicleatlas.app.test/androidx.test.runner.AndroidJUnitRunner | tee "$log"
grep -F 'OK (1 test)' "$log"
grep -F '"stage":"passed"' "$log"
extract
python3 - <<'PY' >> "$GITHUB_STEP_SUMMARY"
import json
import os
from pathlib import Path

rows = [json.loads(line) for line in Path("phase-sweep.jsonl").read_text().splitlines()]
if os.environ["STUDY"] == "tail":
    markers = [r for r in rows if r["stage"] == "marker"]
    codecs = [r for r in rows if r["stage"] == "codec"]
    assert len(markers) == 16 and len(codecs) == 2
    timelines = [r for r in rows if r["stage"] == "timeline"]
    assert len(timelines) == 4 and all(r["segments"] == 4 and r["roundTrip"] for r in timelines)
    assert all(r["api"] == int(os.environ["API_LEVEL"]) for r in rows)
    print(f"### Pause and stop markers on API {markers[0]['api']}")
    print()
    print("Every run was also exported and read back through the timeline reader. "
          "All frame coordinates, wall anchors, playable durations and AAC bytes matched.")
    print()
    print("Production foreground recording of a synthetic two-tone sweep with no silent ending. "
          "Each session pauses three times then stops. The test optionally appends zero input frames "
          "after the marker. The encoder also pads a partial input packet to a whole frame. "
          "Correlation is measured after alignment on the middle of each marker. "
          "Unrepresented samples count the reference samples past the decoded endpoint.")
    print()
    print("| Action | Extra zero frames | Partial samples | Encoded packets | Lag | Unrepresented | Head 20 ms | Tail 20 ms | Tail 100 ms |")
    print("|---|---:|---:|---:|---:|---:|---:|---:|---:|")
    for r in markers:
        print(f"| {r['action']} | {r['extraInputFrames']} | {r['partialSamples']} | {r['packets']} | {r['lagSamples']} "
              f"| {r['unrepresentedSamples']} | {r['head20']:.3f} | {r['tail20']:.3f} | {r['tail100']:.3f} |")
    print()
    print("The stand-alone encoder comparison varies whether the EOS flag is sent with data. "
          "Independent trim probes drop one or two leading packets before decoding a padded signal.")
    print()
    print("```json")
    for r in rows:
        if r["stage"] in ("codec","trim"):
            print(json.dumps(r))
    print("```")
    raise SystemExit(0)
if os.environ["STUDY"] == "gate":
    from statistics import median

    workers = [r for r in rows if r["stage"] == "worker"]
    reference = [r for r in rows if r["stage"] == "reference"]
    expected = {"zero-first-0","zero-first-1","zero-first-2","zero-last-0","zero-last-1",
                "below-level","above-level","below-length","above-length","normal"}
    assert len(workers) == len(reference) == len(expected)
    assert {r["case"] for r in workers} == {r["case"] for r in reference} == expected
    assert all(r["exact"] and r["rows"] == r["referenceRows"] for r in reference)
    assert {r["case"] for r in workers if r["eligible"]} == {"above-level","above-length","normal"}
    row_counts = {r["case"]:r["rows"] for r in reference}
    assert row_counts["normal"] > 0
    quiet = [r for r in workers if r["case"].startswith("zero-")]
    print("### Isolated WorkManager starts on synthetic AAC")
    print()
    print(f"Five zero-signal windows had median wall time {median(r['wallMs'] for r in quiet)} ms, "
          f"median process CPU {median(r['cpuMs'] for r in quiet)} ms and median sampled increase in "
          f"allocated native heap {median(r['nativeHeapIncrease'] for r in quiet)/2**20:.2f} MiB.")
    print()
    print("| Case | Eligible | Samples | Peak | Wall ms | CPU ms | Heap MiB | Matching rows |")
    print("|---|---|---:|---:|---:|---:|---:|---:|")
    for r in workers:
        print(f"| {r['case']} | {r['eligible']} | {r['samples']} | {r['maxAbs']:.6f} | {r['wallMs']} "
              f"| {r['cpuMs']} | {r['nativeHeapIncrease']/2**20:.2f} | {row_counts[r['case']]} |")
    print()
    print("Each synthetic recording starts after the previous worker finishes. Timings include journal writes, "
          "WorkManager scheduling, media decoding, inference when eligible and the SQLite commit. Heap changes "
          "are sampled and can miss peaks. A direct model run using the original cutoff checks text, speaker, "
          "attribution, overlap and timing fields for every row. A matching empty result only demonstrates "
          "agreement with that reference.")
    raise SystemExit(0)
source = next(r for r in rows if r["stage"] == "source")
policies = ["fixed","early"] if os.environ["MODE"] == "both" else [os.environ["MODE"]]
windows = ["10","30"] if os.environ["WINDOW"] == "both" else [os.environ["WINDOW"]]
expected = {f"{p}-{w}" for p in policies for w in windows}
profiles = {r["profile"]:r for r in rows if r["stage"] == "profile"}
print("### Android speech boundary experiment")
print()
print(f"One {source['mediaMs']/1000:.3f} s synthetic stream encoded on the device. "
      f"The continuous reference decode lagged source PCM by {source['aacDelaySamples']} samples "
      f"({source['aacDelaySamples']/24:.2f} ms). The minimum normalized correlation across copies was "
      f"{min(source['similarityPermille'])/1000:.3f}. Each policy receives the same AAC packets. "
      "A forced seal in silence after every cell resets the phase for the next cell.")
print()
if os.environ["STUDY"] == "review":
    results = [r for r in rows if r["stage"] == "review"]
    assert {r["profile"] for r in results} == expected
    print("| Policy | Eligible / all | Zero / low / short | Spans eligible / excluded | Same / compared | Baseline | Precheck | Ratio |")
    print("|---|---:|---:|---:|---:|---:|---:|---:|")
    for row in results:
        same = row["comparisons"]-row["baselineDrift"]-row["candidateDrift"]
        print(f"| {row['profile']} | {row['eligible']} / {row['segments']} | {row['allZero']} / {row['belowThreshold']} / {row['sub200ms']} "
              f"| {row['eligibleSpans']} / {row['excludedSpans']} | {same} / {row['comparisons']} "
              f"| {row['meanBaselineMs']/1000:.2f} s | {row['meanPrecheckMs']/1000:.2f} s | {row['elapsedRatio']:.2f}× |")
    print()
    print("The same warmed service runs four passes per profile in baseline, precheck, precheck, baseline order. "
          "Both policies include the main-process PCM decode. The precheck skips a call when the ordinary engine "
          "would already exclude that window. All remaining time spans, slot masks and overlap flags must match "
          "the first pass. This measures service and decoding time only. The test does not run speech recognition.")
    raise SystemExit(0)
if os.environ["STUDY"] == "decoder":
    results = [r for r in rows if r["stage"] == "decoder"]
    assert {(r["profile"],r["priorPackets"]) for r in results} == {(p,k) for p in expected for k in (0,1,2)}
    print("| Policy | Prior packets | Active / measured | Skipped | First 20 ms | First 100 ms | After packet 1 | Relative 100 ms |")
    print("|---|---:|---:|---:|---:|---:|---:|---:|")
    for row in results:
        active = row["rightActive"]
        error = active["first100"]
        ratio = f"{error['relativeRmsError']:.4%}" if "relativeRmsError" in error else "n/a"
        def rms(key):
            return f"{active[key]['rmsError']:.2f}" if active["probes"] else "n/a"
        print(f"| {row['profile']} | {row['priorPackets']} | {active['probes']} / {row['all']['probes']} "
              f"| {row['skipped']} | {rms('first20')} | {rms('first100')} | {rms('afterPacket')} | {ratio} |")
    print()
    print("No speech model was installed for this study. Each cut was decoded with zero to two prior AAC packets. "
          "Prior PCM is discarded before scoring. Values are RMS differences in 24 kHz PCM16 samples relative "
          "to the continuous decode. Columns use the first 20 ms, first 100 ms and the portion of the first "
          "100 ms after sample 1,024. Active cuts require at least one of five 20 ms blocks in the next 100 ms "
          "to reach 184 RMS. All-cut metrics and each probe are retained in the artifact.")
    raise SystemExit(0)
assert set(profiles) == expected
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
