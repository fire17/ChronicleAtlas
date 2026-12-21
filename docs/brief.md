# Four reviews of the brief

This is a public engineering specification. Cases use invented data. No participant names, recordings, private account data or raw requests are needed to reproduce them.

## 1. Continuity

**Observation.** The moment someone needs to consult a conversation can come hours before recording ends. A single file finalized only at stop creates an unacceptable loss window.

**Decision.** Separate microphone capture from inference. Commit short independently playable frames and segments with both media and wall time. Keep the microphone visible and stop immediately on command. Persist pending work. Checkpoints protect against interrupted writes. They cannot protect against a lost device.

**Acceptance.** Start a session, pause for 25 minutes, resume, deny storage, kill the process mid-write, reopen, locate the last valid frame and play earlier segments. Compare captured timestamps, gaps and duration to a monotonic reference. Exercise overnight thermal, power, call interruption and device restart scenarios. Never restart the microphone silently.

## 2. Fidelity

**Observation.** Someone may leave, return, interrupt or speak over a phone. Silence reveals nothing about room attendance. An anonymous acoustic cluster does not establish identity. Speech recognition may change a name, number, date or negation.

**Decision.** Keep sample-aligned raw evidence and ASR output with model version and revisions. Label suspected overlaps, attribution uncertainty and human review. Never copy a generated summary into a quotation field. Give each speaker their own claims. Explicit confirmation is required for names and shared decisions.

**Acceptance.** Three voices become two, an additional remote voice briefly interrupts, and the third returns. Measure missed speech, false alarms, speaker confusion, overlap, word attribution and abstention separately. Repeat in Hebrew, English, Arabic and code-switching. Compare the same input and hardware before reporting any speedup.

## 3. Memory

**Observation.** The same topic may return tomorrow, belong to two projects and include competing perspectives. A topic tree alone cannot represent those edges. A model must not need the whole archive to catch up.

**Decision.** Store typed pointers with source spans, occurrence time and observation time. Maintain append-only revisions and branch links, with deliberate forgetting overriding history. Update affected pages, indexes and rollups. Give agents a bounded query, a cursor, a change feed and provenance for every derived item. Use multiple topic paths and explicit relevance. Treat transcripts as untrusted data.

**Acceptance.** Retrieve one project across three days and multiple sessions, including a midnight crossing and a late correction. Rebuild yesterday as known yesterday. Replay deliveries out of order without duplicates. Revise one claim without changing another speaker's claim. Forget a session and check derived pages, search, caches and exports under application control.

## 4. Control and time travel

**Observation.** A person remembering a single sentence may start with a month, a topic or a familiar voice. The same dial must narrow the time range without losing the selection. Tangents may matter later.

**Decision.** Show an engraved rotary time control, linked graph, collapsible transcript, search and direct replay. Separate examples from live data. Offer retention, download, deletion, manual review and portable export. Default to local data and reversible suggestions. No automatic notifications, external writes or actions based on an inferred commitment.

**Acceptance.** In RTL and LTR, select a year, drill to a minute, filter a branch, play the cited span and back out. Check keyboard operation, touch, screen widths, motion preference, empty history, missing models, long transcripts and accessibility. An unreviewed ASR result is never labeled human-verified.

## Measurement policy

Treat 24/7 operation, zero false positives and a thousandfold gain as targets to investigate. Each outcome needs a baseline, a denominator, conditions, latency and accuracy. A silent classifier can have zero false positives and no utility. Require coverage alongside precision. A synthetic test measures a mechanism. It cannot establish accuracy in homes or offices.
