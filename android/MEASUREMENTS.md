# Android capture measurements

Each link names the tested revision and runner output. These are synthetic tests on disposable Android emulators. The bench uses generated PCM or a private virtual audio source and never accepts a personal recording. Timing, memory and speech results vary with the host. A green run verifies only the assertions on that revision.

## AudioRecord and lifecycle

The [virtual microphone workflow](../.github/workflows/virtual-microphone.yml) drives the app's consent screen and Android permission dialogs. A 997 Hz tone reaches the production AudioRecord path through an isolated PulseAudio sink. The test checks foreground controls, activity recreation, lock intervals, saved file digests and a sample of decoded audio.

| Run | AudioRecord output | Wall time | Encoded time | Media minus wall | Frame gaps | Decoded probes, Hz |
|---|---|---:|---:|---:|---:|---|
| [One hour](https://github.com/fire17/ChronicleAtlas/actions/runs/50732009981) | Automatic | 3,600,064 ms | 3,599,829 ms | −235 ms | 0 | 1015, 997, 996 |
| [44.1 kHz](https://github.com/fire17/ChronicleAtlas/actions/runs/50740719366) | Forced 44,100 Hz | 120,160 ms | 120,234 ms | +74 ms | 0 | 1005, 997, 997 |
| [48 kHz](https://github.com/fire17/ChronicleAtlas/actions/runs/50740715330) | Forced 48,000 Hz | 120,046 ms | 120,021 ms | −25 ms | 0 | 1005, 973, 997 |

The hour produced 120 segments totaling 22,189,688 bytes. Media advanced 3,370,283 ms during 3,370,337 ms of observed lock time across four activity recreations. The largest sampled difference between encoded and durable positions was 2,005 ms. The app recorded one input run and zero policy-silenced samples. Of 86,394,958 input samples, 4,096 were in entirely zero packets. Sampled process CPU during capture was about 1.78% of one core and the highest sampled proportional memory use was 98,592 KiB.

The two forced-rate tests used the normal AudioRecord reader and converted every accepted sample to the 24 kHz stream. The selected rate describes AudioRecord output. The emulator cannot establish a physical microphone's sampling rate, battery life, thermal behavior, call routing or room acoustics.

A [four-hour attempt](https://github.com/fire17/ChronicleAtlas/actions/runs/50740159148) was cancelled during Gradle dependency resolution after HTTP 429 responses. It produced no recording measurements.

## Interrupted recordings

The [ten-hour combined checkpoint run](https://github.com/fire17/ChronicleAtlas/actions/runs/50736023742) accelerated synthetic input, fragmented reads, revoked the test folder grant, force-stopped the app with a partial segment, appended four torn bytes on the runner, revoked the microphone permission and relaunched. The recovered media position was 36,004,394 ms. The archive contained 3,606 verified segments and one recovered tail, totaling 149,924,550 bytes. All six seeks passed and no encoded frame gaps were observed. The standard inference worker ran only during the initial paced section. This accelerated experiment measures media capacity and recovery. The filesystem cache survives process death, so a sudden power loss still needs device testing.

The [folder copy and restore test](https://github.com/fire17/ChronicleAtlas/actions/runs/50736702157) exercises the Android system picker, a real local DocumentsProvider, a persisted grant and removal of local audio before restoration. Remote providers require independent testing.

## Session catalog

[Baseline](https://github.com/fire17/ChronicleAtlas/actions/runs/50741763123) and [bounded cursor](https://github.com/fire17/ChronicleAtlas/actions/runs/50742712810) measured 1,000 generated session cards on separate emulator hosts. Each series ran 20 WebView bridge calls during synthetic recording. Latency includes callback scheduling, response transfer, JSON parsing and updating a JavaScript map. The edits series modifies one saved card before each call.

| Series | Median | p95 | Total ASCII response bytes | Full responses |
|---|---:|---:|---:|---:|
| Stable baseline | 245.229 ms | 539.921 ms | 11,085,640 | 20 |
| Stable cursor | 2.761 ms | 12.821 ms | 1,620 | 0 |
| Single-edit baseline | 305.190 ms | 547.502 ms | 11,089,033 | 20 |
| Single-edit cursor | 2.758 ms | 8.939 ms | 12,874 | 0 |

The observed median ratios were 88.8× for repeated unchanged reads and 110.7× for single-row updates. This benefit applies to repeated bridge calls. Explicit full refresh still took 1,599 ms on the cursor run. Initial app startup took 4,428 ms there, versus 3,577 ms in the baseline. Both runs checked pause, stop, expiry, deletion, forced disk refresh after metadata corruption, reconstruction and a fresh Android boot. The cursor stores at most 128 change events in memory and falls back to a full read when a client is too far behind.

## Synthetic transcription and speaker labels

The [paced inference test](../.github/workflows/paced-inference.yml) sends a generated English phrase pair into the recorder. The voice pack remains enabled until the queue drains. In the following runs the same two phrases repeat every 720,000 PCM samples, with 250 ms initial silence. Each 900-second run has 480 reference tokens. The 10-second profile rolls at 9.984 seconds and the 30-second profile rolls at approximately 30.037 seconds.

| Profile | Split pairs | Token edits | Exact matches | Assigned labels | Consistent / inconsistent / unknown among matches | Pair end to completion, median / p95 |
|---|---:|---:|---:|---:|---:|---:|
| [10 s](https://github.com/fire17/ChronicleAtlas/actions/runs/50740361185) | 0 / 30 | 8 | 473 | 1 | 270 / 182 / 21 | 5.265 / 9.652 s |
| [30 s](https://github.com/fire17/ChronicleAtlas/actions/runs/50740366196) | 23 / 30 | 72 | 413 | 1 | 224 / 182 / 7 | 29.236 / 35.270 s |

Both generated 900,010 ms of media and 5,547,723 encoded bytes with zero frame gaps. The 10-second run completed 89 of 91 segments before stop and drained in 1.003 seconds. The 30-second run completed 29 of 30 and drained in 4.769 seconds. Polling can miss short queue times. The phase difference means this comparison cannot by itself establish the effect of window length.

A second set of [paced tests](app/src/androidTest/java/org/chronicleatlas/app/PacedInferenceTest.kt) varied initial silence while keeping the 30-second period and 480 reference tokens constant. The counts in the activity column require a 20 ms block at or above 184 PCM16 RMS units on **both** sides of a media cut within the stated margin. These are measurements on submitted synthetic PCM. Encoder delay can shift audible cuts.

| Lead | Profile | Split pairs | Active across cuts at 20 / 100 ms | Whole / split token edits | Insertions / omissions / substitutions | Pair end to completion, median / p95 |
|---|---:|---:|---:|---:|---:|---:|
| 1.50 s | [10 s](https://github.com/fire17/ChronicleAtlas/actions/runs/50743825963) | 0 / 30 | 0 / 0 | 0 / 0 | 0 / 0 / 0 | 3.062 / 8.725 s |
| 1.50 s | [30 s](https://github.com/fire17/ChronicleAtlas/actions/runs/50743835248) | 0 / 30 | 0 / 0 | 8 / 0 | 1 / 0 / 7 | 28.122 / 33.805 s |
| 8.00 s | [10 s](https://github.com/fire17/ChronicleAtlas/actions/runs/50743830487) | 30 / 30 | 26 / 30 | 0 / 62 | 3 / 14 / 45 | 6.383 / 10.338 s |
| 8.00 s | [30 s](https://github.com/fire17/ChronicleAtlas/actions/runs/50743839845) | 0 / 30 | 0 / 0 | 8 / 0 | 1 / 0 / 7 | 23.110 / 23.774 s |

In the 8-second lead, short-window test, every cut crossed the first clip between 592 and 1,984 ms from its start. All 62 edits were inside the split pairs, spread across 26 of 30 repeats. The 10-second tests recorded zero words in the 61 and 31 silent windows respectively. All four runs used a single assigned label, left 14 to 37 matched tokens unattributed, had zero encoded frame gaps and reached zero pending segments. A separate comparison on diverse speech is required before changing the default or attributing this difference entirely to boundary handling.

The [locked speech test](../.github/workflows/locked-inference.yml) instead routes the generated phrase pair through the emulator microphone. After recording it locates each pair by comparing the saved audio's 20 ms RMS envelope with that of the synthetic source. The short runs below each have six pairs and 96 reference tokens.

| Run | Window | Token edits | Matched clip openings | Absolute opening error, median / p95 | Consistent / inconsistent / unknown |
|---|---:|---:|---:|---:|---:|
| [Initial 30 s](https://github.com/fire17/ChronicleAtlas/actions/runs/50741187071) | 30 s | 15 | 10 / 12 | 321 / 1,183 ms | 54 / 27 / 1 |
| [Initial 10 s](https://github.com/fire17/ChronicleAtlas/actions/runs/50742321649) | 10 s | 11 | 10 / 12 | 334 / 1,149 ms | 52 / 32 / 3 |
| [10 s control](https://github.com/fire17/ChronicleAtlas/actions/runs/50743133785) | 10 s | 0 | 12 / 12 | 314 / 1,149 ms | 54 / 38 / 4 |
| [10 s acoustic review](https://github.com/fire17/ChronicleAtlas/actions/runs/50743124208) | 10 s | 0 | 12 / 12 | 558 / 1,166 ms | 46 / 36 / 14 |

The paired 10-second control and review runs saw zero words in 13 entirely inactive windows each. The quiet-input warning entered six times, cleared five times and remained active in the final deliberate silence. In the review run all 20 evidence rows used the acoustic pass. The global fallback flag was also set. At that revision, an empty result on a silent segment could set that flag even when no evidence row used fallback. The [first 30-second review attempt](https://github.com/fire17/ChronicleAtlas/actions/runs/50743128786/attempts/1) timed out at Android permission dialogs before recording began. [Attempt two](https://github.com/fire17/ChronicleAtlas/actions/runs/50743128786/attempts/2) passed with 22 reviewed rows, no fallback rows, 0 edits and 15 unknown tokens. Of 81 assigned tokens, 46 were consistent and 35 inconsistent. Eleven of twelve clip openings were over 200 ms early.

A [new 10-second review run](https://github.com/fire17/ChronicleAtlas/actions/runs/50747258620) used the corrected empty-review rule. All 22 evidence rows used review, no row used fallback and the global fallback flag remained clear. No words appeared in 13 silent windows. The recognizer made eight substitutions across 96 reference tokens. Matched opening error was 462 ms at the median and 1,209 ms at p95. Sixteen of 19 segments completed under the screen lock and 17 during live capture. The largest pending backlog was five segments. Observed completion latency was 31.898 s at the median and 48.002 s at p95 versus 4.509 and 15.149 s in the earlier 10-second review run. These separate emulator instances cannot isolate a scheduler effect from host load.

**Speaker merging is unresolved.** The recognizer used one anonymous label across both synthetic voices. Consistency is the maximum number of exactly matched tokens explained by one fixed one-to-one assignment of anonymous labels to the two source voices. It is a diagnostic for this source. It cannot establish identity, diarization error on human speech or accuracy across languages. Exact text also coexisted with large onset errors. Evidence should remain unverified until a person checks the source.


## Inference queue

The [initial WorkManager handoff test](https://github.com/fire17/ChronicleAtlas/actions/runs/50745607520) delivered 20,000 wake requests from eight threads in 54 ms while the first worker was held. The largest sampled number of unfinished workers and the largest observed history length for the unique job were both one. A single insert after a worker released the app queue, while WorkManager still reported the worker as running, drained without another input event. A committed row without a wake drained after a force-stop and relaunch. A fourth pending row stayed unprocessed after disabling the engine. This revision covered rows already committed to the ledger. Subsequent tests also hold the SQLite writer during recording and interrupt before that step.

The [pre-commit test](https://github.com/fire17/ChronicleAtlas/actions/runs/50747253624) held the real SQLite writer until the test process was force-stopped. A completed journal and an interrupted partial journal were both written in 25 ms on this host. On relaunch those two sessions and an earlier committed row drained successfully. Three sessions without matching permission remained untouched. After removal and reinstallation the prior pending row was absent, the saved correction and earlier excerpts matched exactly, and the imported session processed only after an explicit request. The 20,000 concurrent signals took 175 ms here. Peak sampled unfinished jobs and history remained at one.
