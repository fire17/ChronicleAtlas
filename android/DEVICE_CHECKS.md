# Physical device acceptance protocol

The automated inputs are generated PCM. They never establish the quality or continuity of the handset microphone. Use a disposable synthetic reference track and volunteer participants who have agreed to the test. Keep audio, transcripts, names, routes, screenshots and device identifiers out of public CI. The table below is a test plan. No physical-device pass is implied.

## Reference setup

Install a signed preview on an otherwise idle phone. Record the app version, Android version, hardware family, audio source, charging state and battery settings. Start after confirming microphone and notification permissions. Play periodic speech phrases and a short timing marker from an independent device in a controlled room. Record the timing schedule separately in UTC. A phrase at each side of a rollover tests speech continuity. A steady reference rhythm reveals losses that a file-size check would miss.

Use the same labeled reference audio, placement and level for all candidate comparisons. Keep an additional unseen reference set separate from tuning. Retain a local session log with aggregate metrics and a private identifier. Publish only anonymized numbers if authorized.

| Scenario | Check | Failure condition |
| --- | --- | --- |
| Fresh install | Deny recording permission, then explicitly allow and start | A microphone opens without permission or confirmation |
| Five minutes | Seek through every rollover and compare exported AAC to the ZIP media member | Any missing interval, changed bytes or bad timestamp |
| Screen off | Leave the screen off for one hour with periodic timing markers | An unreported gap, stop or missing marker |
| Working day | Run ten hours with hourly markers, recording environment and battery | A gap without a visible warning, backward media cursor or loss of a synced segment |
| Pause and resume | Pause for two minutes while playing a distinct phrase | Paused phrase appears in retained audio, or wall-time jump is missing |
| Incoming call | Compare notification, level and recorded input with the reference | Silence is presented as verified speech or unsupported call capture is assumed |
| Microphone privacy switch | Disable access for 20 seconds and re-enable | Recording hangs, a stale indicator persists or muted data gets a confident transcript |
| Wired and Bluetooth changes | Connect and disconnect during capture and playback | Unexplained loss, hang or private playback continues unexpectedly on the speaker |
| Stop while input starves | Stop from the notification after input disappears | Service cannot stop or saved audio cannot be opened |
| Permission revoked | Revoke access during a disposable session, then reopen | A fresh microphone starts automatically or a completed segment disappears |
| Force-stop | Interrupt while the timer advances between seals, then reopen | Recording silently restarts, closed segments disappear or an unfinished row looks complete |
| Low storage | Use a disposable test profile near the reserve threshold | Start succeeds below the reserve or the library loses older sessions |
| Retention | Choose one day, record, change to unlimited and wait for the next maintenance after expiry | A later setting silently changes an older recording, or analysis remains queryable after deletion |
| Folder consent | Cancel the picker. Then accept a new, private, empty folder with existing recordings unchecked | A cancelled grant initiates copying, or a prior inactive recording appears |
| Folder copy and retrieval | Pause, resume and stop a synthetic recording. Copy the provider session folder to a separate device. Compare the reconstructed ZIP's audio and both clocks with the manual timeline export | Receipt and byte counts disagree, checksums fail, the pause is lost or media changes |
| Interrupted provider | Disconnect using a test volume after audio creation and interrupt the app. Restore access, reopen and retry | A partial write shows as verified or an earlier external file is removed or overwritten |
| Folder revocation | Revoke the persisted folder permission, then disable backup. Check that no further writes begin. Delete the local session | Background copying continues after disable or the app removes an existing external copy |
| Sustained load | Compare identical microphone sessions with analysis enabled and disabled | Analysis starves the writer, memory grows without bound or queue progress is misreported |

## Metrics

- Report captured independent markers divided by expected markers, largest contiguous gap in milliseconds, missing markers and timing drift per hour. The PCM input count, AAC frame count and decoded duration measure different stages.
- Report closed and recovered audio in bytes, loss relative to the last confirmed sync, time to reopen, media clock before and after pause, and metadata and model storage separately.
- Measure device battery percentage per hour over at least three matched runs with screen off and no charging. Record temperature warnings alongside charging status and signal conditions. Emulator process CPU time is a separate measure.
- Use an independent reference speaker timeline. Report diarization error with collar, overlap policy and speaker mapping stated, plus missed speech, extra speech, confusion, unknown rate and false attribution among accepted words. Keep automatic speaker labels separate from named identities.
- Compare transcript words to literal reference words, including selected disfluencies under a declared normalization policy. Report each language separately. A successful round trip through the app measures evidence fidelity. Word accuracy requires independent labels.

A public preview can be usable before all rows have been tested. Keep unchecked rows visible in release notes and protect important conversations with an independent recording until the target handset has been validated.
