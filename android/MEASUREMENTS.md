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

### Locked speech with quiet boundaries and an optional preview

The [locked workflow](../.github/workflows/locked-inference.yml) accepts `180`, `900`, `3600` or `10800` wall-clock seconds. The longest profile schedules six lock intervals, seven activity recreations and 360 repetitions. The `quiet` input turns on the production boundary preference. The check reads it back from the saved archive, verifies the recorded limits and requires at least one actual early seal in quiet mode. With `review` plus either `quiet` or `captions`, the test requires review on every evidence row with no fallback.

The optional `captions` check enables the Hebrew preview while the first generated English pair plays. This checks lifecycle only. The WebView must show the same active preview through a renewal of its three-second lease. A [same-UID diagnostic sample](https://developer.android.com/reference/android/app/ActivityManager#getProcessMemoryInfo(int%5B%5D)) records caption-process proportional memory while visible. The view closes and returns to multilingual analysis before the first file seals. Every stored row must then come from the multilingual model. The preview must remain closed while locked. The ordinary 20-second memory samples can miss brief processes. The artifacts contain aggregate counters and resource readings, with no audio or recognized text.

A [three-minute smoke run](https://github.com/fire17/ChronicleAtlas/actions/runs/50756300865) recorded for 180,114 ms and stored 180,224 ms of AAC, with zero packet gaps. The preview stayed visible for 3,728 ms and its process had a sampled PSS of 133,687 KiB. All six full segments closed early under the 30-second quiet policy. All six generated pairs were present and 20 evidence rows received acoustic review. There were 11 edits in 96 reference tokens and a single assigned speaker label. Four of seven completions occurred while locked. The queue reached 82,688 ms of pending media, p95 completion was 65,304 ms and the final drain took 15,471 ms.

With `backlog=true`, the instrumentation holds the production model directory lock for 48 s on a 10-second profile or 93 s on a 30-second profile, then releases it while locked. This simulates exclusive model maintenance without simulating network transfer, CPU demand or disk traffic. The real worker must be running, every pending segment must remain committed, and at least two must be waiting. Time to drain the initial backlog is measured separately from time to reach a new live seal with no pending work. Before finishing, the test marks one synthetic speech segment for retry, calls the ordinary Process action and checks the complete ordered evidence payloads including word timestamps against the original results in memory. It compares every queue row with its saved file. No operator or existing media is involved.

## Long synthetic input through the encoder

The [four-hour paced run](https://github.com/fire17/ChronicleAtlas/actions/runs/50723795121) replaced microphone reads with generated PCM, leaving the foreground service and AAC encoder in place. It included a pause and resume, activity recreation, seeking, playback and torn-tail recovery. At revision `831b9be`, all 337,500 expected packets were present across 480 segments and 88,762,502 bytes. The largest sampled gap between encoded and synced positions was 1,792 ms. Maximum input read interval was 61 ms. Active process CPU averaged 3.15% of one core. The 717 sampled app PSS measurements had a median of 101,077 KiB and a peak of 107,074 KiB. The final quarter median was 16,507 KiB above the first quarter median.

The [accelerated 24-hour baseline](https://github.com/fire17/ChronicleAtlas/actions/runs/50724343781) verified 2,025,000 AAC frames, 2,878 segments, 532,575,002 bytes, playback and recovery in 1,044 s on the test clock. Both runs preceded the encoder endpoint correction. Packet continuity measures the saved media timeline. Endpoint marker tests below check whether the final signal was fully represented. Both tests bypass AudioRecord, speaker analysis and speech recognition.

The [24-hour rerun after endpoint correction](https://github.com/fire17/ChronicleAtlas/actions/runs/50754050400) accepted 86,400,000 ms of synthetic input. Its 86,400,170 ms of playable AAC includes four extra packets across the two encoder starts. It verified 2,025,004 frames, 2,878 segments and 532,576,108 bytes, with zero encoded gaps, successful playback and successful recovery. The largest sampled difference between encoded and synced positions was 2,006 ms. Sampled PSS peaked at 146,857 KiB. The host finished in 1,130 s. Neither this result nor the previous accelerated run measures 24 hours of battery or microphone uptime.

## Virtual input during checkpoint stalls

[Android AudioRecord](https://developer.android.com/reference/android/media/AudioRecord) buffers samples until the app reads them. When writes take too long, new microphone data can overrun unread input. Continuous AAC frame numbers cannot by themselves rule out this failure. The [virtual microphone workflow](../.github/workflows/virtual-microphone.yml) offers three 120 s trials. They use the same isolated PulseAudio source, consent workflow and recorder. Only the debug and instrumentation source sets contain stall controls and the pressure observer.

The generated stream has 232 numbered markers spaced 500 ms apart. Each carries a rising chirp, eight frequency-coded ID bits, one parity bit and an 80 ms quiet tail. The app decodes the saved AAC in order, verifies IDs and compares median source offsets before and after each delay. Positive `markerStepMs` means the later markers appeared earlier in the archive relative to the generated schedule. Android [frame positions](https://developer.android.com/reference/android/media/AudioTimestamp#framePosition) and timestamp ages are supplementary diagnostics, since the capture clock and unread queue can differ.

| Trial | Checkpoint delay after sync | Requested input buffer |
|---|---|---|
| `control` | None | Default |
| `blocked` | 300, 800, 1,300, 2,300 and 3,500 ms | Default |
| `buffered` | Same delays | Five seconds |

The blocked trial allows measured loss to characterize the short-buffer response. Control and buffered trials require at least 95% marker recovery, absolute first-to-last offset change below 500 ms and absolute media drift below 1,500 ms. All require five observed checkpoints and zero encoded gaps. A missed marker alone can result from signal distortion. Agreement with a position step is stronger evidence of lost source time.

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


## Fixed and quiet-boundary experiments

The [eight-cell phase study](https://github.com/fire17/ChronicleAtlas/actions/runs/50748270905) encoded one 344.064-second synthetic stream, split it into equal cells of 1,008 packets, then re-used identical AAC bytes for each policy. Each cell contained the same two English phrases at a different position. Forced resets in silence kept the phase comparisons separate. Each condition had 128 reference tokens. The early policy searched for a quiet boundary in the final part of the window. Activity counts use the continuous AAC decode and require activity on both flanks. Each flank must have at least one 20 ms block at or above 184 PCM16 RMS units within the stated margin.

| Policy | Segments | Cuts inside pair | Active within 20 / 100 ms | Insert / omit / substitute | Edits | Elapsed / process CPU |
|---|---:|---:|---:|---:|---:|---:|
| Fixed 10 s | 40 | 4 | 2 / 3 | 2 / 5 / 5 | 12 | 84.70 / 56.18 s |
| Early 10 s | 48 | 4 | 0 / 0 | 0 / 0 / 0 | 0 | 46.41 / 42.49 s |
| Fixed 30 s | 16 | 3 | 2 / 2 | 1 / 5 / 4 | 10 | 46.49 / 56.63 s |
| Early 30 s | 16 | 3 | 0 / 0 | 0 / 0 / 0 | 0 | 45.57 / 55.37 s |

All 22 token edits occurred in the five cells with a cut crossing decoded activity within 100 ms. No condition produced words in fully silent windows or matching word sequences repeated across a cut. Some clip opening errors still exceeded 1.1 seconds. Each policy ran once in the listed order on one host. The first test can include cold-start overhead. This single repeated pair cannot establish a general speed or quality gain.

The [decoder-only study](https://github.com/fire17/ChronicleAtlas/actions/runs/50748874008) compared independent AAC decoder starts to continuous decoding at the same media positions. It discarded exactly 1,024 decoded 24 kHz samples per prior packet. Relative RMS error below covers the first 100 ms on the right of cuts with decoded energy in that interval. These waveform values measure startup mismatch before resampling or inference.

| Profile | Right-active / measured | Zero prior packets | One prior packet | Two prior packets |
|---|---:|---:|---:|---:|
| Fixed 10 s | 3 / 32 | 19.974% | 1.646% | 1.725% |
| Fixed 30 s | 2 / 8 | 69.138% | 0.385% | 0.372% |

All 48 early-policy cuts in this study were inactive on the right. Each matched the continuous reference exactly in the first 100 ms. The two independent experiments both observed a 2,048-sample delay (85.33 ms) between submitted PCM and continuous AAC decode, with normalized correlation of 0.997 or higher in all eight copies. Each produced 8,064 output packets from 8,064 submitted PCM frames. The fixture ends in deliberate silence, so separate non-silent end markers are needed to determine whether speech can be lost at stop.

### Fifteen minutes through the production quiet setting

Two 900 s recordings used the same synthetic English pair every 30 s with an 8 s lead. Only the boundary preference changed. Both had 5,548,249 audio bytes, 900,096 ms of media, 2,048 samples of measured AAC lag and zero encoded gaps. This placement stresses the fixed ten-second boundary.

| Result | [Fixed](https://github.com/fire17/ChronicleAtlas/actions/runs/50753820572) | [Quiet](https://github.com/fire17/ChronicleAtlas/actions/runs/50753815833) |
|---|---:|---:|
| Files, including partial tail | 91 | 120 |
| Early seals | 0 | 118 |
| Completed live | 90 | 119 |
| Pair cuts with both 100 ms flanks active after alignment | 30 | 1 |
| Token edits out of 480 | 62 | 2 |
| Pairs with errors out of 30 | 26 | 1 |
| End of pair to completion p95 | 11.92 s | 9.08 s |
| App process CPU, percent of one core | 30.8 | 33.1 |

All token edits occurred on pairs with activity on both sides of a cut. No silent window produced words in either run. Both produced only one assigned label for two voices. The policy changed segment alignment, file count and workload. A repeated synthetic phrase in this position cannot establish an improvement for ordinary conversation or speaker identity.

## Ending a run with sound still present

The [endpoint marker run](https://github.com/fire17/ChronicleAtlas/actions/runs/50750318106) exercised the foreground recorder before the encoder drain fix. Its input ended in two simultaneous synthetic frequency sweeps. Each session paused with 1,023, 1 and 511 samples in the final partial frame, then stopped at an exact packet boundary. A standalone probe of the platform AAC encoder sent EOS with the last data or as an empty packet. Both modes returned 48 packets for 48 submitted and left 2,048 signal samples (85.33 ms) past the decoded end after alignment. No encoder delay or padding key was reported.

| Extra zero frames supplied by the fixture | Missing samples across the four endings | Lowest correlation in final 20 ms |
|---|---|---:|
| 0 | 2,047 / 1,025 / 1,535 / 2,048 | 0 |
| 1 | 1,023 / 1 / 511 / 1,024 | 0 |
| 2 | 0 / 0 / 0 / 0 | 0.9973 |
| 3 | 0 / 0 / 0 / 0 | 0.9973 |

Removing the first two packets of a padded copy aligned the marker in time but reduced first-20-ms correlation from 0.9985 to −0.0063. Keeping both opening packets and submitting two final zero packets preserved both ends on this encoder. New marker tests require at least 0.95 correlation at the first and last 20 and 100 ms and no unrepresented samples in every case, including the case where the fixture adds no zeros. The current implementation also handles larger reported delay hints up to eight packets. Physical device validation remains necessary.

The updated foreground recorder passed 16 endpoints per emulator on four Android versions. All 64 represented the complete marker after alignment. Every measured delay was 2,048 samples and the lowest last-20-ms correlation was 0.9973. Each of 16 exported timelines restored identical AAC bytes, wall anchors, frame ranges and durations. The four runs in the first session on each emulator accepted 8,255 ms of input, plus 1,537 partial-frame and 8,192 explicit flush samples. Differences in encoder drain behavior make the playable duration platform-dependent.

| Android API | First session playable duration | Standalone output packets from 48 frames, EOS empty / EOS with data |
|---|---:|---:|
| [29](https://github.com/fire17/ChronicleAtlas/actions/runs/50752206871) | 8,832 ms | 49 / 48 |
| [33](https://github.com/fire17/ChronicleAtlas/actions/runs/50752206855) | 8,661 ms | 48 / 48 |
| [35](https://github.com/fire17/ChronicleAtlas/actions/runs/50752207031) | 8,661 ms | 48 / 48 |
| [36](https://github.com/fire17/ChronicleAtlas/actions/runs/50752206954) | 9,002 ms | 50 / 50 |

## Review service precheck

A [paired service benchmark](https://github.com/fire17/ChronicleAtlas/actions/runs/50749711453) used 40 synthetic windows from the fixed 10-second profile. The same warmed service received the original and prechecked requests in A/B/B/A order. Both paths decoded every file in the main process. The candidate skipped requesting review only when the primary engine's existing threshold excluded the input. Here all 28 excluded windows contained only decoded zero samples. The original service produced no spans in them. On the 12 eligible windows, the first pass generated 19 spans. All 36 comparisons with subsequent passes agreed exactly in time, masks and overlap flags.

| Pass | Service calls | Main decode and gate | Eligible review | Excluded review | Total |
|---|---:|---:|---:|---:|---:|
| Original | 40 | 3.47 s | 18.45 s | 43.86 s | 65.78 s |
| Precheck | 12 | 3.41 s | 13.73 s | 0 | 17.13 s |
| Precheck | 12 | 2.75 s | 11.58 s | 0 | 14.33 s |
| Original | 40 | 2.51 s | 10.69 s | 18.65 s | 31.85 s |

The mean elapsed ratio was 3.10× (48.82 versus 15.73 s). A 12.06 s warmup preceded the measurement. Both original passes took longer than either prechecked pass. The large difference between original passes shows that host speed varied considerably. This benchmark excludes speech recognition, app queueing and capture, and the high proportion of digital silence limits how far this result can generalize.

An [end-to-end three-minute check](https://github.com/fire17/ChronicleAtlas/actions/runs/50751784706) used the precheck with a virtual microphone, real worker, screen locks, acoustic review and six pairs of generated clips. Of 19 segments, 17 completed while locked. Median observed completion latency was 3.01 s and p95 was 20.28 s. The six repeated pairs had no token edits or fallback rows, with 15 of 96 tokens unassigned and 37 assigned inconsistently. The final quiet warning occurred during intentional silence. This test confirms the integration and still shows unreliable speaker distinctions.

## Starting the primary model only when needed

The [baseline](https://github.com/fire17/ChronicleAtlas/actions/runs/50753303669) and [deferred model](https://github.com/fire17/ChronicleAtlas/actions/runs/50754317982) used ten independent synthetic sessions on separate emulator hosts. Each job waited for the preceding WorkManager task to finish. The measurement included the journal, scheduling, AAC decode, any model work and the ledger commit. The optional review service was off.

| Five 9.984 s all-zero inputs, median | Original worker | Deferred model |
|---|---:|---:|
| Wall time | 3,012 ms | 625 ms |
| Process CPU | 1,716 ms | 359 ms |
| Sampled native heap increase | 420.22 MiB | 6.15 MiB |

The wall-time ratio was 4.82× and the sampled increase in native heap fell by 98.5% for these isolated zero windows. Earlier models loaded in a mixed worker stay in memory until that worker exits. Speech still needs a model. For ordinary speech the two hosts took 10,205 and 9,744 ms. For the eligible low-level clip they took 5,959 and 11,143 ms. Host variation, sampling gaps and the absence of a randomized trial limit comparisons. This result does not establish an improvement for active speech, whole recordings or peak app memory.

Each run compared all ten results to a direct invocation using the original cutoff. The five zero inputs, 2,730-sample clip and 0.000953 peak clip had empty results. The 3,413-sample clip had one row. A clip with peak 0.001048 and an ordinary clip had three rows each. All comparisons matched across text, speaker, attribution, overlap, timestamps and word payloads. Agreement verifies that this small sample retained model output. It cannot determine whether the original cutoff misses quiet voices in general.

## Inference queue

The [initial WorkManager handoff test](https://github.com/fire17/ChronicleAtlas/actions/runs/50745607520) delivered 20,000 wake requests from eight threads in 54 ms while the first worker was held. The largest sampled number of unfinished workers and the largest observed history length for the unique job were both one. A single insert after a worker released the app queue, while WorkManager still reported the worker as running, drained without another input event. A committed row without a wake drained after a force-stop and relaunch. A fourth pending row stayed unprocessed after disabling the engine. This revision covered rows already committed to the ledger. Subsequent tests also hold the SQLite writer during recording and interrupt before that step.

The [pre-commit test](https://github.com/fire17/ChronicleAtlas/actions/runs/50747253624) held the real SQLite writer until the test process was force-stopped. A completed journal and an interrupted partial journal were both written in 25 ms on this host. On relaunch those two sessions and an earlier committed row drained successfully. Three sessions without matching permission remained untouched. After removal and reinstallation the prior pending row was absent, the saved correction and earlier excerpts matched exactly, and the imported session processed only after an explicit request. The 20,000 concurrent signals took 175 ms here. Peak sampled unfinished jobs and history remained at one.
