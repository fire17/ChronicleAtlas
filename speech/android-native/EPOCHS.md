# Internal Android note on session continuity

## Decision

Keep the single-file path available. The [paired Linux study](https://github.com/fire17/ChronicleAtlas/actions/runs/50737125324) supports a further opt-in backlog experiment. The [Kotlin prototype](research/EpochReviewer.kt) is confined to the standalone probe. Do not promote session linking or persistent slot bindings from these data alone.

At 234 AAC frames per file the proportion of solo speech correctly assigned rose from 72.57% to 83.72% when a native slot kept its first eligible session identity within a bounded epoch. The same policy exposed a single profile during 19.87% of annotated concurrent speech, up from 11.23%. At 704 frames the wrong fraction among assigned solo speech rose from 0.62% to 0.81%. Pooling clean regions across complete 704-frame epochs reduced that error to 0.19% but left 7 anonymous profiles for 11 reference speakers. A future evaluator needs both per-recording and aggregate guards. Counts alone do not show whose voice was omitted.

## Service contract under consideration

Only the local worker receives model paths and opens audio. Each request carries an authenticated private-app sender, opaque recording token, analysis generation and monotonic request sequence. An input also identifies a sealed source by its recording-local file reference and revision. The service checks that the resolved file belongs to that recording. The client checks source revision, user permission and retention state again before committing. Neither side should log tokens, voice vectors, PCM, paths or transcript text.

| Operation | Return | Caller obligation |
|---|---|---|
| `SUBMIT` | Zero to two completed file results and at most one pending source | Keep the pending file eligible for replay and submit the next sealed file without blocking on the first result |
| `FLUSH` | The final pending result, if any | Use on pause, route discontinuity, end of backlog, or stop |
| `CANCEL` | No additional hypotheses | Invalidate the generation before closing, then discard pending data |
| Rejection, death or timeout | No new durable result | Invalidate the generation, dispose of the worker and replay from the last durable source via fallback |

A completed item carries its own source revision, epoch ID and ordered file-local spans. Each span has half-open millisecond endpoints, an eight-bit activity mask and a risk flag. Do not infer the target file from the request that received the reply. Bind each reply to the request sequence and generation, then accept only expected unresolved sources in order. Reject malformed, overlapping or out-of-range spans. Count an empty activity list as a successful silence result. The service must bound the total reply length and check it against the private IPC format.

The existing client asks synchronously for exactly one result. Waiting for a later submission inside that call would deadlock. A compatible migration can queue the next sealed source as soon as the prior submission is acknowledged. Keep primary transcript progress independent. For an already sealed backlog, the caller may hold preliminary results until the entire capped epoch is ready. If the next live chunk is unavailable, return the immediate baseline and record the later acoustic result as a separate revision.

## Clock and identity invariants

- Compute cuts from integer 16 kHz sample counts. Preserve the original media and wall offsets separately. A gapless media clock can still conceal a wall-clock pause.
- Start a new anonymous epoch on a gap, route change or before exceeding 95 s of audio. An epoch can end early if there is insufficient context to resolve a pending file. Keep the same model handle only within one authorized session.
- Treat the mapping key as the recording token, generation, epoch ID and local slot together. A slot is an acoustic channel in that epoch. The app's candidate ID is a session-local anonymous profile. Neither is a person's name.
- Estimate a new profile only from adequate clean solo material. Earlier slot assignments and profile IDs remain reserved even while silent. Conflicting proposals must not silently reassign either side. Leave the disputed item unresolved, retain source spans for review and skip centroid updates. Never fill an unknown from a slot number alone.
- Stage changes to the session index and candidate rows together. Rejected or duplicate results must not create a profile, change an existing centroid or advance the checkpoint. Commit source-keyed evidence and the recoverable index atomically. Restart at the most recent fully committed source after interruption, with a fresh native epoch.
- The [audit probe](research/EpochProbe.kt) injects contradictory mappings, identity reuse, risk-only evidence, epoch changes and duplicate replies. The [API 33 regression](https://github.com/fire17/ChronicleAtlas/actions/runs/50738908831) rejected each invalid proposal, accepted a subsequent coherent retry and matched final replay on the complete generated signal. Its checks establish logical consistency of proposed bindings. A plausible but incorrect first association can still pass every check.

## Latency and memory

[API 33 x86-64](https://github.com/fire17/ChronicleAtlas/actions/runs/50737814296) accepted three synthetic files with 880,639 total samples. Processing took 24.836 s for 55.04 s of audio, excluding microphone capture, AAC and ASR. One file remained pending at most, 176,128 bytes of score payload were retained at peak and every emitted span matched a separate final replay. A wall gap started a new epoch and a token mismatch invalidated the worker. This is an emulator check. ARM64 was cross-compiled only.

The 95 s cap bounds the Kotlin score payload at 304,320 bytes, including 100 ms of final frame tolerance. The model, runtime state, temporary arrays, native copies, JVM objects and source decoding are separate costs. At 234, 352 and 704 frames the matched Linux trial needed at most 9.984, 15.019 and 30.037 s of additional sealed media. These delays precede service, model and queue time. With one-second packets the maxima were 9, 10 and 5 s. All 111 file timelines agreed with their full-epoch finalization, with at most one unresolved file. The backlog identity policy still waits for the entire epoch.
