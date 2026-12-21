"""Reduce aggregate Android virtual microphone diagnostics on an ephemeral runner.

The input contains no audio, transcript or session identifiers. The clock deltas compare the
recorder's media position with the test observer on that emulator. They are not hardware latency.
"""
import json
import math
from pathlib import Path
import statistics


def nonempty(rows, key):
    return [item[key] for item in rows if isinstance(item.get(key), (int, float))]


def percentile(values, fraction):
    ordered = sorted(values)
    return ordered[max(0, math.ceil(fraction * len(ordered)) - 1)] if ordered else None


def ratio(a, b):
    return None if a is None or not b else round(a / b, 6)


def span(values):
    if not values:
        return {}
    return dict(samples=len(values), minimum=min(values), median=statistics.median(values),
                p95=percentile(values, .95), maximum=max(values))


def quarters(values):
    if len(values) < 4:
        return []
    n = len(values)
    return [statistics.median(values[i*n//4:(i+1)*n//4]) for i in range(4)]


def reduce_rows(events, device):
    final = next((row for row in reversed(events) if row.get("stage") in {"passed", "verified"}), {})
    signal = next((row["inputSignal"] for row in reversed(events) if "inputSignal" in row), {})
    active = [row for row in events if row.get("stage") in
              {"progress", "locked", "sleep", "awake", "recreated", "caption-closed"} and row.get("elapsedMs", 0) > 0]
    intervals = [(b["wallMs"] - a["wallMs"], b["elapsedMs"] - a["elapsedMs"])
                 for a, b in zip(active, active[1:]) if b["wallMs"] - a["wallMs"] >= 1000]
    lag = [row["wallMs"] - row["elapsedMs"] for row in active]
    pss = nonempty(device, "appPssKiB")
    frequencies = [row["estimatedHz"] for row in events if row.get("stage") == "tone"]
    checks = final.get("signalChecks")
    input_ms = (round(signal["inputSamples"] * 1000 / signal["sampleRate"], 3)
                if signal.get("sampleRate") and signal.get("inputSamples") else None)
    overview = {
        "passed": final.get("stage") == "passed",
        "observerEvents": len(events),
        "lastStage": events[-1].get("stage") if events else None,
        "recordingWallMs": final.get("recordingWallMs"),
        "mediaMs": final.get("durationMs"),
        "inputMs": input_ms,
        "mediaMinusInputMs": (round(final["durationMs"] - input_ms, 3)
                              if input_ms is not None and final.get("durationMs") else None),
        "inputMinusWallMs": (round(input_ms - final["recordingWallMs"], 3)
                             if input_ms is not None and final.get("recordingWallMs") else None),
        "sourceRatesHz": signal.get("sourceRatesHz"),
        "inputRuns": signal.get("runs"),
        "mediaMinusWallMs": final.get("driftMs"),
        "lockedMs": final.get("lockedMs"),
        "lockedMediaMs": final.get("lockedMediaMs"),
        "activityRecreations": final.get("recreated"),
        "frameGaps": final.get("frameGaps"),
        "segments": final.get("segments"),
        "audioBytes": final.get("bytes"),
        "maxObservedSyncLagMs": final.get("maxSyncLagMs"),
        "activeWallMinusMediaMs": span(lag),
        "intervalWallMinusMediaMs": span([wall - media for wall, media in intervals]),
        "maxObservedIntervalMs": max((wall for wall, _ in intervals), default=None),
        "decodedHz": span(frequencies),
        "signalWarnings": final.get("signalWarnings"),
        "observedMuteWarning": {key: final.get(key) for key in (
            "mutedEntries", "mutedClears", "mutedChecks", "longestObservedMuteMs", "mutedInLastPoll")},
        "signalChecks": checks,
        "signalDetectedFraction": ratio(final.get("signalDetected"), checks),
        "zeroPacketFraction": ratio(signal.get("zeroPacketSamples"), signal.get("inputSamples")),
        "longestZeroPacketSeconds": ratio(signal.get("longestZeroSamples"), signal.get("sampleRate")),
        "policyCoverageFraction": ratio(signal.get("policyObservedSamples"), signal.get("inputSamples")),
        "silencedAmongObservedFraction": ratio(signal.get("policySilencedSamples"),
                                                signal.get("policyObservedSamples")),
        "activeProcessCpuFraction": None,
        "appPssKiB": span(pss),
        "acousticProcessPssKiB": span(nonempty(device, "acousticPssKiB")),
        "captionProcessPssKiB": span(nonempty(device, "captionProcessPssKiB")),
        "appPssMedianByQuarterKiB": quarters(pss),
        "javaHeapBytes": span(nonempty(active, "heapBytes")),
        "nativeHeapBytes": span(nonempty(active, "nativeHeapBytes")),
        "guestFreeBytes": span(nonempty(active, "freeBytes")),
        "hostAvailableKiB": span(nonempty(device, "hostAvailableKiB")),
        "guestAvailableKiB": span(nonempty(device, "guestAvailableKiB")),
        "guestDataFreeKiB": span(nonempty(device, "guestDataFreeKiB")),
        "disconnectedPolls": sum(row.get("adbOnline") is False for row in device),
    }
    if "pressureTrial" in final:
        overview["storagePressure"] = {key: final.get(key) for key in (
            "pressureTrial", "sourceHz", "bufferFrames", "acceptedMs", "bufferMs", "timestamps",
            "expectedMarkers", "matchedMarkers", "rejectedMarkers", "outOfOrderMarkers",
            "strictDecodedMarkers", "badMarkerHeaders", "badMarkerTimes", "ambiguousOrDamagedMarkers",
            "steadyReadSamples", "steadyReadP50Ms", "steadyReadP95Ms", "openNativeDeltaBytes",
            "peakNativeBytes", "clockExcessMs", "mediaOverAcceptedMs",
            "firstOffsetMs", "lastOffsetMs", "sourceTimeLostMs", "maximumMarkerGap", "stalls")}
    if "windowSeconds" in final:
        overview["lockedSpeech"] = {key: final.get(key) for key in (
            "reviewRequested", "reviewFallback", "windowSeconds", "completedLive", "completedSegments", "doneThroughMs",
            "quietCuts", "earlySeals", "minimumFullFrames", "maximumFullFrames",
            "backlogHoldMs", "backlogSegments", "backlogMediaMs", "backlogProcessedMs", "backlogProcessedLocked",
            "backlogCaughtUpMs", "backlogCaughtUpLocked", "replayRows", "replayTimedWords", "replayQueueRows",
            "replayMs", "replayExact",
            "captionRequested", "captionClosed", "captionVisibleMs", "captionPssKiB", "captionCompletedAtMs",
            "lockedCompletions", "lockedEvidenceRows", "maxPending", "maxPendingMediaMs",
            "completionP50Ms", "completionP95Ms", "observedPollGapMaxMs", "drainMs",
            "peakNativeHeapBytes", "signalPairs", "signalPairsMatched", "firstPairStartMs",
            "envelopeMinPermille", "envelopeMedianPermille", "lastPairDriftMs",
            "maxPairDriftMs", "scores", "postAnalysisMs")}
        # Sparse observations can miss a complete drain between polls. A decrease in the
        # media offset lag during pending work shows that analysis gained on capture.
        recovery = [(a["wallMs"], b["wallMs"],
                     b["doneThroughMs"]-a["doneThroughMs"]-(b["elapsedMs"]-a["elapsedMs"]))
                    for a,b in zip(active,active[1:]) if a.get("pending",0) > 0 and
                    "doneThroughMs" in a and "doneThroughMs" in b and b["wallMs"]>a["wallMs"]]
        gains = [entry for entry in recovery if entry[2] > 0]
        overview["lockedSpeech"].update(
            observedGainIntervals=len(gains),
            largestObservedGainMs=max((entry[2] for entry in gains), default=0),
            observedEmptyAfterPending=any(a.get("pending",0)>0 and b.get("pending")==0
                                          for a,b in zip(active,active[1:])))
    if len(active) >= 2:
        first, last = active[0], active[-1]
        overview["activeProcessCpuFraction"] = ratio(last["cpuMs"] - first["cpuMs"],
                                                      last["wallMs"] - first["wallMs"])
    return overview


def rows(filename):
    path = Path(filename)
    if not path.is_file():
        return []
    with path.open(encoding="utf-8") as stream:
        return [json.loads(line) for line in stream if line.strip()]


if __name__ == "__main__":
    summary = reduce_rows(rows("microphone.jsonl"), rows("device-metrics.jsonl"))
    print("### Synthetic virtual microphone")
    print()
    print("All fractions are between zero and one except process CPU, which counts multiple cores.")
    print("The Android app and instrumentation share a process. PSS includes shared memory proportionally.")
    if "storagePressure" in summary:
        print("The generated source carries one numbered marker every 500 ms, with an 8-bit FSK ID and parity.")
        print("Control samples timing only. Blocked injects five delays after real fd.sync calls.")
        print("Buffered uses the same delays and requests a five-second AudioRecord buffer.")
        print("The blocked trial can pass with measured input loss. Check matchedMarkers and sourceTimeLostMs.")
        print("A positive markerStepMs means later pulses advanced relative to earlier pulses in the saved audio.")
        print("Each FrameLagMs compares the reported Android frame position with accepted frames. It can include")
        print("buffered input, timestamp age, pipeline differences and unavailable data during a stall.")
        print("Clock excess measures the nonnegative excess of timestamp duration over frame advance.")
        print("Steady ages of newly read PCM omit the first second and six seconds of input after each probe.")
        print("The strict count uses fixed bit timing. A second pass tests one local timing slip or linear stretch,")
        print("still requiring parity and one unambiguous ID. Missing IDs are never filled from the schedule.")
    elif "lockedSpeech" in summary:
        print("Each pair repeats the same synthetic English speech every 30 seconds through the emulator.")
        print("Process CPU covers the main app. The acoustic and caption processes have separate sampled PSS.")
        if summary["lockedSpeech"]["backlogHoldMs"]:
            print("The runner held the shared pack lock while the real worker waited. Processing and catch-up")
            print("times begin on release. Catch-up requires a new segment beyond the initial backlog.")
            print("Retry compares every stored evidence payload, including all word timings, on the synthetic session.")
        if summary["lockedSpeech"]["captionRequested"]:
            print("The optional Hebrew preview checks only lifecycle on the first synthetic English pair.")
            print("The app returns to multilingual before the first seal. Preview text is never logged or scored.")
            print("The captionPssKiB field comes from one same-UID Android sample while the preview is visible.")
        print("Silence between pairs is intentional. Saved audio is compared in 20 ms RMS envelopes.")
        print("The observed queue counters and synthetic token scores do not measure real conversation accuracy.")
    else:
        print("Decoded tone checks sample the archive. The points between checks are unmeasured.")
    print()
    print("```json")
    print(json.dumps(summary, indent=2, allow_nan=False))
    print("```")
