# Android recorder

Chronicle Atlas pairs a microphone foreground service with a bundled WebView and an optional on-device speech worker. The app targets Android 15 (SDK 35) and has a minimum SDK of 26. Keep another copy of any irreplaceable audio. This is a preview. Emulator tests exercise synthetic PCM, and a physical phone may behave differently.

## First session

1. Verify that everyone agrees to be recorded. Tap Record, confirm, and allow microphone access. Allow notifications so you can pause or stop from the notification shade.
2. Record a disposable minute. Check the meter and the locally saved timer. Pause, resume and stop. Listen to both sides of the 30-second boundary.
3. Choose a retention period before starting the next session. The default keeps recordings until manually deleted. Temporary settings apply only to new recordings.
4. Export audio through the Android document picker. The selected provider may upload the file. Other copies are outside the app's retention controls.
5. Enable the optional speech models only if you want local analysis. Speaker labels and transcripts are hypotheses. Listen to the cited recording before treating any phrase as an exact quote.

The service starts only on a user action in a visible activity. It uses the [microphone foreground service type and runtime permission](https://developer.android.com/develop/background-work/services/fgs/service-types#microphone). Android [restricts microphone service starts](https://developer.android.com/develop/background-work/services/fgs/restrictions-bg-start) in the background. The service does not restart the microphone on boot or after a process kill. If an already-active audio route dies, the service flushes the current encoder and can reacquire input twice (250 ms and 500 ms backoff). A healthy 30-second interval resets the retry counter. A pause, stop, permission loss or expired retry budget stops retries. Unrecorded intervals can occur during reconnection. A new wall-time anchor marks each resumed run. Notification permission, vendor battery policies, microphone privacy switches, phone calls and [other audio capture clients](https://developer.android.com/media/platform/sharing-audio-input) can affect recording. Android 11 and later receive a privacy-sensitive microphone request. The app checks whether Android 10 or later reports a silenced input. Ten seconds of digital zero samples also trigger a warning, but low-level noise or a missing speaker may go undetected. No direct phone-call recording is attempted.

## Files and clocks

- App-private credential-protected storage contains `recordings/<session UUID>/session.json`, rolling `<16-digit frame offset>_<wall epoch ms>.aac` files and at most one open `.part` file. The manifest opts out of Android backup and device transfer. The app adds no extra encryption. Folder copies are disabled by default.
- The microphone requests 24 kHz mono signed 16-bit PCM via [AudioRecord](https://developer.android.com/reference/android/media/AudioRecord). A single AAC-LC encoder runs continuously between pause and resume actions. It writes one ADTS header per 1,024-sample access unit. Segment rollover never restarts the encoder. Playback decodes packets in one stream across file boundaries.
- New sessions default to 48 kbit/s. Settings also offer 32 or 64 kbit/s. The corresponding storage estimates are about 15, 22 or 29 MB per hour at 32, 48 or 64 kbit/s. A lower bitrate can damage speech detail. At the default rate, budget about 222 MB per 10 hours, 533 MB per day, or 194 GB per year excluding metadata, speech models and indexes. Actual encoder output varies. The recorder checks for a 64 MiB reserve before start and approximately every two seconds. A stop or a warning cannot guarantee free space when other apps are also writing. If the audio route stops delivering samples, the service still checks stop and pause, and interrupts after about eight seconds without encoded progress.
- The writer syncs the file every 47 frames (about 2.01 seconds) and at each seal. At the selected length of 234, 352 or 704 frames (about 10, 15 or 30 seconds), or on pause or stop, it promotes the closed file by rename, updates atomic metadata and schedules analysis if enabled. The default analysis window is 30 seconds. Shorter windows can show early results sooner and increase CPU use, file count and speaker boundary ambiguity. Sync cadence is independent of window length. Directory syncs are best effort. A checkpoint on the phone is not a backup on another device. Hardware, codec buffers, delayed writes and power failure can still lose audio.
- On startup, inactive unfinished sessions recover the continuous prefix of complete ADTS frames in the partial file, reconcile closed segments and show an interrupted status. A torn tail remains in app-private storage as an untouched `.fragment` file, separate from any playable prefix. Retention or explicit deletion covers this file too. An interrupted session requires a fresh user-initiated recording.
- Media offsets are `floor(totalFrames × 1024 × 1000 / 24000)` milliseconds. Segment durations use differences of adjacent cumulative offsets. This prevents repeated rounding errors. Media time excludes paused intervals. Each resumed run gets a new wall-clock epoch. A segment clock derives from that epoch plus the encoded offset in that run. At pause and stop the writer zero-fills a partial terminal AAC frame to prevent dropping up to 1,023 input samples. This adds less than 43 ms of digital silence per finalization. Codec priming and hardware latency can also shift the start of speech. A raw AAC export concatenates packets in order and cannot reconstruct pause lengths by itself. Choose a ZIP timeline export to preserve both clocks. It streams one `recording.aac` plus a UTF-8 `timeline.json` manifest (`chronicle.timeline.v1`). Every segment supplies startFrame, frames, offsetMs, durationMs, startedAt, byteOffset and bytes. The manifest contains the original session UUID. The archive is unencrypted.
- Retention of 1, 7, 30 or 90 days is measured from the session start. Cleanup runs at app initialization and via best-effort six-hour periodic work. Android may defer periodic work. Active recordings are exempt until a later maintenance pass. Deletion first moves the session out of the visible archive, then purges associated analysis and files. An interrupted purge is retried on maintenance. Logical deletion cannot guarantee physical erasure on flash storage.

## Source integrity and input interruptions

For newly sealed segments, `audio.sha256` stores a sequence of 40-byte records. Each contains a big-endian 64-bit start frame followed by the SHA-256 digest of the exact ADTS bytes. The writer syncs each entry. This index and the audio live on the same device. A matching checksum detects accidental changes relative to that index. It cannot prove who spoke, protect against replacement of the index itself or confirm the accuracy of a transcript.

The background audit reads each file from source, scans its frame headers and lengths, checks frame offsets for discontinuities, compares total bytes and duration to metadata, and verifies every available checksum. It reads one segment at a time. The following outcomes have distinct meanings.

| Result | Meaning |
| --- | --- |
| `verified` | Every current sealed segment matched its checksum and the structure and totals agreed |
| `structure_only` | Structure and totals agreed, with incomplete checksum coverage, including older recordings and recovered unsealed tails |
| `partial` | Playable media passed structural checks but a preserved fragment or torn index entry remains |
| `damaged` | No playable media, mismatched totals, a checksum mismatch, a frame gap or a damaged segment |
| `unavailable` | The session was removed or inspection could not finish |

The gap count measures discontinuities in encoded frame offsets. A valid continuous media stream can still lack wall time after pauses or lost audio routes. The report includes input changes or reconnect attempts, signal warnings and the recorded stop reason. A verified file can contain silence.

## Optional folder copies

Select **Folder backup** in Settings only after obtaining consent for the destination. Use an empty private folder. [Android's folder picker](https://developer.android.com/training/data-storage/shared/documents-files) can expose a local volume or a provider that syncs to another service. The provider receives unencrypted AAC, a random recording identifier, exact capture times and audio receipts. The feature sends no transcripts, analysis, contacts or voice profiles. A folder on the same phone offers limited protection against device loss. A provider may have quotas, postpone uploads, remove files or reuse a local cache.

By default a new choice includes the session active at grant time, even segments already sealed in that session, and future sessions. Select the additional checkbox to include earlier recordings. Older audio without a trusted local digest, interrupted unsealed tails and corrupt segments are skipped. Android may restrict certain folders or revoke [persisted permissions](https://developer.android.com/training/data-storage/shared/documents-files#persist-permissions). Disable the old destination before choosing another one. Re-enabling starts a new scope. To request earlier recordings again, include existing recordings explicitly.

After a local seal, the writer schedules an indexed insertion on a separate thread. A background [WorkManager job](https://developer.android.com/develop/background-work/background-tasks/persistent/how-to/manage-work) consumes pending rows. Each new process scans eligible sessions once to recover work missed between seal and scheduling. An explicit retry can repeat this scan. A private SQLite index tracks session and frame offset, provider handles, pending work and summary counts. The recorder does not rescan a long session on each seal. Work can be delayed when the operating system defers background jobs or a provider is unavailable.

For each item, the worker validates ADTS framing and checks the original digest. It creates a fresh document in `ChronicleAtlas-v1/<session UUID>/` via [DocumentsContract](https://developer.android.com/reference/android/provider/DocumentsContract), reads the copy back and compares the byte length and SHA-256. Only then does it write a `chronicle.backup.segment.v1` JSON receipt with the provider's actual filename, frame and clock metadata, length and digest. A segment counts as verified only after the receipt is read back successfully. A retry can reuse a matching prior file. A failed or partial provider file is left alone and a fresh copy may be created. Names can gain suffixes. The app never deletes an external copy.

**Verified** means that the provider returned matching bytes at the time of the check. It cannot establish continued availability, completed cloud sync or authenticity against malicious changes to both audio and receipt. Counts reflect locally tracked sessions in this grant. Disabling stops new writes, cancels in-flight operations, clears local backup tracking and requests release of the persisted grant. Provider I/O runs outside the archive and queue locks. Each transfer checks authorization before opening a document and between 32 KiB writes. Android cancellation and stream closure are best effort. Deleting or expiring a session stops its pending copies. Already submitted data can still finish syncing. External copies including partial files remain until managed separately in the chosen provider.

### Verify and reassemble on a computer

Copy a single provider session folder into a private workspace. Keep the original folder intact, including any failed attempts. Use Python 3.10 or later and choose a new ZIP filename on a filesystem with hard-link support.

```sh
python3 android/restore.py ./session-folder ./restored.zip
```

When the original media duration in milliseconds is known, append `--expected-duration-ms` followed by that exact value. The verifier checks every JSON receipt, rejects mixed sessions, unsafe paths, conflicting retries, missing middle segments or overlaps, validates checksums and ADTS frame counts, then checks the output ZIP CRCs before publishing it. Without a trusted expected length, a contiguous prefix ending at the last available receipt can still lack the final seconds or hours. The tool prints aggregate counts, including unreferenced AAC files. No external endpoint is used.

A partial JSON document or mismatched audio causes a failure. To recover a verified prefix, use a separate working folder containing only matching audio and receipts from frame zero up to the last continuous segment. Preserve all original files for further recovery. The output uses the same unencrypted timeline ZIP format as a manual export and opens in the [speech reader](../speech/timeline.py). This command reconstructs audio and timing. It does not import a library, transcripts or identities into the app.

## Embedded interface

The WebView uses the [in-app HTTPS asset pattern](https://developer.android.com/develop/ui/views/layout/webapps/load-local-content). A strict interceptor serves only the packaged index and a limited set of static asset types. Other requests return a denial. Navigation, new windows, file and content URL access, scripts from other origins, forms and frames are disabled. Restricting frames is important for [JavaScript bridge isolation](https://developer.android.com/privacy-and-security/risks/insecure-webview-native-bridges). INTERNET is for the separately implemented native voice model download.

The bundled page calls `JSON.parse(window.AtlasNative.call(JSON.stringify({action, ...options})))`. Returns include `ok` and an optional `error`. An accepted action can finish asynchronously. The application calls `window.atlasEvent(event)` when the state changes, an export completes or an error occurs.

| Action | Options or return |
| --- | --- |
| `state` | status, id, startedAt, elapsedMs, savedMs, level, muted, freeBytes, retentionDays, segmentSeconds, bitrateKbps, playback |
| `list` | sessions sorted by start time. Each includes id, startedAt, optional endedAt, durationMs, bytes, segments, status, recovered, retentionDays, segmentSeconds and bitrateKbps |
| `start` | Requires `consent: true` and a visible activity |
| `pause`, `resume`, `stop` | Control the live foreground service |
| `play` | Session id and offsetMs. Playback runs while the app is visible and capture is idle |
| `auditRecording` | Session id. Returns checking, followed by an integrity event with id and report |
| `pausePlayback` | Keep playback position, release audio resources |
| `settings` | One or more of retentionDays (0, 1, 7, 30, 90), segmentSeconds (10, 15, 30), bitrateKbps (32, 48, 64). Zero days keeps recordings until deletion. Settings affect new sessions only |
| `backupStatus` | State of off, choosing, copying, ready, unavailable or permission_lost. When enabled, includes verified, pending, skipped, verifiedBytes, lastVerifiedAt and includeExisting |
| `chooseBackup` | Requires visible activity and explicit consent. Set includeExisting to true only to include earlier recordings |
| `disableBackup`, `retryBackup` | Visible activity. Disable detaches the tree, retry checks available grants and backfills missed work |
| `delete`, `export`, `exportTimeline` | Session id. The active recording is protected |

Analysis and evidence actions are handled separately in [Integration.kt](app/src/main/java/org/chronicleatlas/app/Integration.kt).

## Reproducible checks

GitHub Actions builds the installable APK independently from unit tests, lint and the emulator. The [runtime setup](../ci/android-runtime.sh) fetches a checksum-pinned speech AAR in the runner. Android Gradle Plugin 8.9.2 uses [Gradle 8.11.1 and JDK 17](https://developer.android.com/build/releases/agp-8-9-0-release-notes#compatibility).

- [ADTS unit tests](app/src/test/java/org/chronicleatlas/app/AdtsTest.kt) cover known headers, every possible frame size, every byte cut of a mixed stream, header corruption, repair idempotence, pause gaps and clock arithmetic through one year.
- [Device simulation](app/src/androidTest/java/org/chronicleatlas/app/CaptureTest.kt) drives the bundled WebView and its native bridge, with generated PCM in the debug variant only. It checks explicit consent, activity recreation, encoder rollover, input starvation, pause and resume, seeking across segments, deletion, torn writes and expiry. The instrumented tests receive Android permissions in advance.
- [Opt-in soak](app/src/androidTest/java/org/chronicleatlas/app/SoakTest.kt) runs on a fresh emulator. Use instrumentation arguments `soakSeconds` (60 through 86,400 seconds of synthetic audio) and `soakSpeed` (1 for real-time pacing and 0 for unrestricted throughput). Aggregate evidence appears under the logcat tag `AtlasSoak`. It measures saved offsets, encoded bytes, process CPU, sampled heap, free space, frame continuity, recovery and seeking. An accelerated run measures media throughput. Its artificial wall clock cannot establish screen-off behavior, battery life, microphone latency or reliability on real devices.
- [Backup instrumentation](app/src/androidTest/java/org/chronicleatlas/app/BackupTest.kt) uses a synthetic write-once provider and a disposable SQLite database. It checks interrupted readback, revocation, deletion, retries, clocks, digest failures and opt-in scope. [Restore tests](test_restore.py) validate reconstructed ZIPs with the independent speech reader. Run `python -m unittest discover -s android -p 'test_restore.py'` from the repository root.
- [Folder integration](app/src/androidTest/java/org/chronicleatlas/app/FolderBackupTest.kt) is an opt-in emulator job using the actual Android folder picker, persisted permission and local DocumentsProvider. It selects only a newly created synthetic folder on a disposable emulator and checks scope, WorkManager, file readback, the effect of local deletion and grant release. Third-party providers and cloud sync require separate testing.
- [Process-loss test](ci-crash.sh) targets only a disposable GitHub Actions emulator. The script waits for a checkpoint in a synthetic recording, force-stops the debug process and verifies that the next launch restores the same encoded duration and byte-stream CRC without restarting the microphone. This simulates an abrupt process death. Android's filesystem cache survives this test, so battery loss remains a distinct risk.
- [Optional speech test](app/src/androidTest/java/org/chronicleatlas/app/SpeechTest.kt) runs only with `modelTest=yes` on a disposable emulator. A runner-generated two-speaker PCM fixture takes the place of microphone input. The test verifies the downloaded model checksums, decodes captured speech through the ordinary queue and checks citations, unverified text, filtered queries, JSONL export and deletion. Nonempty speech output does not measure transcription error or speaker accuracy.

A [physical-device acceptance run](DEVICE_CHECKS.md) should include calls, wired and Bluetooth route changes, permission revocation, forced app termination, low storage, charging, battery optimization and extended screen-off periods. Check the audible continuity and model timestamps against independent reference audio with consent. Keep test recordings out of source control and public CI.
