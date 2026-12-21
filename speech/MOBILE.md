# On-device speaker tracking notes

## Current Android path

The [primary engine](../android/app/src/main/java/org/chronicleatlas/app/Inference.kt) works on sealed audio files. It decodes 24 kHz mono AAC, low-pass filters to 16 kHz and runs the local diarizer. The optional [native review](android-native/README.md) supplies an additional anonymous activity estimate. Review and transcription have separate failure paths.

For each local label the app groups its unambiguous solo intervals and takes up to eight seconds, longest first. The [shared signal check](signal-guard/src/VoiceSupport.kt) can exclude these samples from profile assignment. It does not suppress transcript text. In a [public room trial](https://github.com/fire17/ChronicleAtlas/actions/runs/50745677028) every low-volume solo window passed, as did all quiet and overlapping windows. Keep segmentation and overlap handling in the loop.

The [anonymous index](../android/app/src/main/java/org/chronicleatlas/app/Hypothesis.kt) tracks up to 32 session-local centroids. At best cosine below 0.32 a sample can create a profile. A match needs 0.55 and a 0.08 margin over any runner-up, with no reuse of the selected profile by another group in the same file. Updating the centroid takes a score above 0.67. These scores are similarity thresholds. They do not provide probabilities or verified identities. The [registration experiment](https://github.com/fire17/ChronicleAtlas/actions/runs/50750645603) documents duplicate profiles, missed speakers and time to first ID.

The [two-second reference implementation](live.py), [three-reference experiment](anchor_cache.py) and [alias review study](alias_review.py) are separate research paths. The phone's primary index does not silently merge assignments based on these studies. See [the research log](RESEARCH.md) for frozen inputs and the test groups where each assumption failed.

## Experimental two-second cadence

1. Keep recording and periodically closing audio files independently of inference. Use a single owner for each session's speaker tracker. A delayed analysis job should be able to seek its next unprocessed frame in durable audio.
2. Resample mono audio to 16 kHz floats once. Feed exact 32,000-sample blocks while carrying any remaining samples across AAC rollover boundaries. Mark pause and clock discontinuities explicitly. Drop acoustic history at a gap so voices cannot carry over by timing alone.
3. For each 2 s block evaluate [the seven-class segmenter](pulse.py) once on the previous 2 s plus current 2 s. The initial block has no preceding context. One 2 s float32 history is 128,000 bytes per session. The input array, model tensors, runtime arenas and model weights require additional memory.
4. Interpolate by frame centers. Compute the active probability of each of the three anonymous local slots by summing the solo and two pair probabilities containing that slot. A local slot index has no meaning across model calls. Preserve simultaneous slots, including two unresolved voices. Do not convert an active voice count into an estimate of people physically present.
5. Exclude overlap and a margin of 80 ms on each end of a solo interval. Require at least 650 ms total clean speech. Keep up to the latest 2.4 s and run the speaker encoder only for a slot active in the new block. The [registry](core.py) compares unit vectors with bounded session-local profiles, prevents same-block reuse and rejects ambiguous matches. A profile is an acoustic hypothesis. It cannot establish a person's name.
6. Append the current 2 s provisional activity event. On the next block [review](revisit.py) only the preceding block using uninterrupted evidence across the join. A known speaker may become unknown. A direct change from one known ID to another needs separate review. Preserve both revisions with their source clock and model hashes. Finalize the pending block at end of stream.
7. For lower compute overhead, [the alternative 4 s policy](live_slots.py) takes the same 2 s history and emits once per 4 s with no revision. The calibrated CAM++ thresholds only apply to this policy. The [AAC trial](https://github.com/fire17/ChronicleAtlas/actions/runs/50729715126) compares these direct paths with a Linux approximation of Android.

## Verification before promotion

- Match input waveforms and times across implementations before comparing outputs. The AAC trial accounts for FFmpeg encoder priming. An Android encoder may have different delay. Check the actual decoder delay, padding, duration, gain and channel count on the target device. Use one cumulative media sample clock, including across non-integral resampling lengths.
- Check powerset layout, time alignment, per-slot posterior sums, active spans, selected solo ranges, unit vectors, anonymous linking and revision order against the same short public fixture. Keep the segmentation and speaker models pinned and distinct. Compare anonymous labels after optimal session-level permutation.
- Test overlap exposed as a false solo claim, incorrect assignments among known solo speech, fraction of solo speech assigned and DER together. A low error rate with mostly unknown assignments is insufficient. Enforce source-level uncertainty even where a transcript looks plausible.
- Measure p50 and p95 processing time, queue depth, dropped audio, process memory, CPU temperature and battery consumption during a long simultaneous capture. Check foreground, screen-off, route changes, phone interruptions, low storage, process restart and final partial chunks. A hosted Linux benchmark cannot establish these properties.
- Keep inference artifacts private. Store no raw speaker vectors in public logs, crash reports or exports intended for sharing. Erase derived profiles when the user discards session evidence. Use a new session-local identity namespace on restart unless private checkpoint restoration is verified.

## Limits

The raw segmenter has only three local slots and no three-speaker overlap class. A recording can contain more distinct voices than any one window can represent. Different devices, shared microphones, quiet interruptions, background playback and genuine acoustic similarity all threaten identity precision. In the [first room test](https://github.com/fire17/ChronicleAtlas/actions/runs/50729006142), even the relatively strong 2 s policy mislabeled a majority of assigned solo speech in one excerpt. Keep explicit review and never promote a machine label into a verified quotation automatically.

## Native larger-buffer review pass

The optional [NVIDIA C interface](https://github.com/NVIDIA/NeMo-Speech.cpp/blob/v0.3.1/include/nemo_speech/diar.h) provides frame probabilities and segments without ASR. Its eight output channels and 10 ms model cadence need 3,200 bytes per second at four bytes per probability. [The v0.3.1 implementation](https://github.com/NVIDIA/NeMo-Speech.cpp/blob/v0.3.1/src/asr/diar/diar_pipeline.cpp) attempts compaction after 20 minutes. It keeps at least ten minutes for ongoing processing and only cuts where all speaker scores are low for roughly 1.1 seconds. Earlier segments remain available. With no eligible gap, probabilities alone could grow by 11.52 MB per hour.

Treat the native state as one bounded recording epoch. Repeatedly requesting every interval since session start would grow more expensive with time. The [95-second prototype and handoff note](android-native/EPOCHS.md) describe memory limits, API 33 replay and how to detect inconsistent identity bindings. The [returning-speaker experiment](https://github.com/fire17/ChronicleAtlas/actions/runs/50739564893) found false attributions of newcomers to earlier speakers across files. Keep any transfer of source identity subject to separate validation.
