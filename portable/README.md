# Standalone Atlas reader

Build one private, read-only HTML file from an evidence export using Python 3.10 or newer and the source checkout. All paths in this example are fictitious.

```sh
python3 portable/atlas_html.py /private/evidence.jsonl /private/atlas.html \
  --pivot 2026-06-18T09:00:00Z
```

Open the resulting file directly in a modern browser. The source transcript is **plaintext inside the file**. Store it with the same care as the recording. Avoid public folders, repositories and shared logs. Exporting another version or deleting entries in the recorder leaves old snapshots in place.

## Reading

- Hebrew and English controls are available. A language change leaves transcript text untouched.
- Rotate the dial, use arrow keys or choose a date and scale. The display uses the browser's local time zone. The optional pivot accepts epoch milliseconds or ISO 8601. Missing zones mean UTC. The default is the latest excerpt.
- Choose the excerpt counter for all dates, the day counter for the calendar index, the project counter for project groups or the action counter for action proposals. A proposed action has no side effect. Search can scan all dates.
- Topic circles count distinct matching excerpts. A dashed link counts evidence shared by its two topics. Select it to see that intersection. The map highlights six topics and up to three co-occurrences. The list view exposes the remaining topics and supports further drill-down.
- The snapshot computes topic counts and filters across the entire active selection. It displays the latest page of up to 100 excerpts, with six previews and a full-page control. Use Older and Newer to move through pages.
- The fragment `#e-42` opens the minute containing the 42nd nonblank input record and highlights its source. These anchors apply to this snapshot only. Stable evidence and session IDs remain visible in source details.

## Replaying the timeline

Select Replay beneath the topic map. The cursor opens paused at the first matching speech timestamp. Each step includes every excerpt beginning at the same timestamp. The map accumulates sources in the selected interval. Enabling Include earlier periods retains earlier sources too. Replay displays the current revisions of these excerpts. It does not reconstruct what a transcript looked like before a later correction.

In replay, Topics over time replaces the dial. A topic keeps the same color and position while you scrub in either direction. The six visible topics favor frequent labels and include the opening topic. Names appear at the first relevant excerpt. Each strip spans the same first and last speech timestamps as the slider. Faint bars show later activity. With earlier periods included, each count breaks down into earlier excerpts plus excerpts from the current window. A shared excerpt contributes once to each of its topics. The hierarchy button exposes the remaining topics.

Choose a topic name for its subtopics. Select a bar to seek a nearby mention. With the strip focused, Left and Right cycle through the topic's mentions, while Home and End reach its first and last mention in the selected window. The source preview and the derived interpretation stay in separate controls. A topic label appears if the excerpt has no summary.

Time scales cover a minute, hour, day, ISO week, month or year. ISO weeks run from Monday through Sunday using local calendar days. A week crossing New Year can belong to the preceding ISO year. Full window returns to the rotary dial.

Choose By excerpt for exact timestamp steps. Overview skips silence and condenses long recordings into at most 90 forward steps. The previous and next controls always move by a single distinct speech timestamp. Select the quoted preview for source details. Go to minute shows the surrounding transcript. Back to replay restores the prior cursor and filters.

With the playback slider focused, Space starts or pauses, the arrows step, Home and End go to the first and last excerpt, plus and minus zoom, and Escape returns to the full window. Playback pauses when the tab is hidden. No audio starts when graph playback begins. Local clip previews use the supplied part offset and stop approximately at the excerpt end or 20 seconds, whichever comes first, subject to browser playback timing.

## Input

The exporter accepts UTF-8 JSONL up to 45 MiB and 100,000 records. Each nonblank line is one object. This example is synthetic.

```json
{"id":"line-01","sessionId":"sample","startedAt":1781773200000,"endAt":1781773201500,"text":"Maybe we should sketch the trail.","topics":[["Field","Trail"],["Design"]],"kind":"idea","verified":false,"speaker":"S001","part":1,"partOffsetMs":3500,"offsetMs":3500}
```

- Required keys are string `id`, string `sessionId`, integer `startedAt` in epoch milliseconds, string `text` and `topics`, an array of up to 64 nested paths. Each path contains up to 24 labels of at most 512 characters each.
- Optional fields include `endAt`, `language`, `speaker`, `verified`, `overlap`, `confidence`, `attribution`, `kind`, `summary`, `project`, `relevance`, `decision`, `model`, `classification`, `revision`, `reviewedAt`, `originalText`, `originalSpeaker`, `part`, `partOffsetMs` and `offsetMs`. Other fields are dropped. Keep the full agent-readable dataset separately.
- `offsetMs` is relative to the session. `partOffsetMs` is relative to a particular media file. Both are integer milliseconds. `startedAt` and `endAt` are wall-clock times. Preserve pauses in wall-clock times.
- A voice number is scoped to a session. Transcript verification conveys no verification of a person's identity. Summary and source text have separate labels. A snapshot carries the latest supplied row and optional original text. Full revision history stays in the primary store.
- [Speaker turns](../android/README.md#correct-two-voices-in-one-excerpt) are retained even without `--include-words`. These annotations contain plaintext aliases. Mixed rows use `speaker: "unknown"`, `attribution: "user_turns"` or `"imported_turns"`, and a `speakerTurns` array. The exporter checks UTF-16 offsets in the supplied wording. The reader displays each exact text slice and keeps machine assignments separate. Whole-excerpt speaker drafts are unavailable for mixed rows.

The exporter uses a private temporary file and publishes a complete result. Existing HTML outputs are protected unless `--force` is passed explicitly. The reader has no telemetry, external scripts, model downloads or persistent settings. It uses a content security policy with pinned script and stylesheet hashes, and embeds JSON in escaped inert chunks.

## Optional local playback

Pass `--media-manifest /private/parts.json` when exporting to include file metadata. The exporter never opens audio files. Without a manifest the viewer provides no audio picker.

```json
[{"sessionId":"sample","part":1,"basename":"example.wav","bytes":32044,"sha256":"0000000000000000000000000000000000000000000000000000000000000000"}]
```

Replace the placeholder digest with the SHA-256 hex digest of the original file. Include the basename only. Each session and part pair must be unique. The manifest itself is limited to 4 MiB.

Select Local audio on an excerpt, then explicitly pick the original file. The browser checks the basename, byte count and SHA-256 digest before creating a temporary playback URL. The digest checks consistency with the supplied manifest. Use a trusted manifest and HTML export. Playback closes with the dialog. Verification loads a selected part into memory, so files larger than 256 MiB and browsers without Web Crypto show the part offset for an external player. Browser support for ADTS AAC and exact seeking varies.

## Validation

The Interface checks workflow runs `node ci/ui/test.cjs`, including `ci/ui/portable.cjs`. It uses a disposable synthetic 50,000-row fixture, malicious markup, project and time filters, deep links, a mismatched media file and a short generated WAV. It verifies private output permissions, no-clobber behavior and a failed replacement. No personal data is used in CI.

## Optional word inspection

Use `--include-words` only when the recipient needs the original word-level hypotheses. By default the exporter omits word arrays and the excerpt's candidate list. The option retains at most 1,024 words per excerpt and up to 128 candidate labels per list, within the same total input size limit.

Open Source details, then Word timing and attribution. The excerpt stays separate from the model's token sequence. A warning appears when joining the tokens would change the original text. Each token can carry `text`, session-relative `start_ms` and `end_ms`, `speaker`, `attribution`, `candidates`, `overlap_ms`, `probability`, `review`, `cross_check`, `primary_speaker`, `secondary_speaker`, `primary_attribution` and `secondary_attribution`. Only allowlisted fields survive export.

ASR probability describes word recognition. Speaker assignments, uncertain boundaries and model disagreements have separate labels. Missing timing stays missing. Candidate voices are never promoted to an identity. When verified media is available, a word can open an audio preview with up to 200 ms of neighboring context on each side, limited to its excerpt. No word timing is regenerated after a transcript edit.

The optional `timing` field accepts `window`, `whisper-dtw-base-v1` and `zipformer-emission-estimate-v1`. Older rows without a timing tag remain readable. The reader marks word times as estimates, identifies Hebrew times derived from token emissions, and disables word previews for excerpt-only windows. Keep using `--include-words` to embed individual words.

Use Back to word or Escape while listening to return to the exact word, even on a later page. Closing the dialog entirely releases the audio preview.

## Desktop review with short source clips

An optional foreground process serves one read-only snapshot on this computer. Use a trusted Python 3.10 or newer, ffmpeg on PATH and a private browser window. This mode is for macOS or Linux. The existing HTML remains usable on its own.

```sh
python3 -B portable/review_server.py /private/atlas.html /private/parts.json /private/audio --open-browser
```

Leave the terminal open. Press Control-C to stop the service, then close the browser tab. Starting the service again creates a new random address. Without `--open-browser`, or when the browser cannot launch, the command prints the private URL once. Keep it out of screenshots, shared logs and chat. Anyone on the same machine who has the address can view the snapshot while the service is running. A browser may keep browsing history, and closing the server does not clear data already loaded by an open tab.

The supplied HTML must be a direct Atlas export. The server reads and validates the embedded JSON lines, rebuilding the viewer in memory using code from this checkout. It ignores executable content in the supplied file. If the HTML includes media metadata it must match the supplied parts manifest. A snapshot without embedded media metadata can use the supplied manifest directly. Each playable excerpt needs a matching session and part, a part-relative offset and a positive start-to-end interval.

Choose Local audio on an excerpt, or an individual word in Source details. The process binds to `127.0.0.1` on an ephemeral port. It accepts only the private page and same-origin clip requests for existing excerpt anchors and word indices. Requests cannot specify a path or custom time interval. There is no directory listing, microphone permission, telemetry, request log, media export or on-disk conversion cache. The browser receives a mono 16 kHz WAV preview of up to 22 seconds, derived from the selected source. Word previews are limited to 20 seconds including at most 200 ms of adjacent context on each side, within the excerpt.

The server opens a manifest basename directly inside the selected directory and rejects symlinks, non-regular files, size mismatches and digest mismatches. On first use it scans the whole part for SHA-256 verification. An in-memory digest result is reusable while the device, inode, length, modification and change times are unchanged. A later change requires verification again. Keep original files and trusted metadata private and stable while using this viewer.

For ordinary single-unit AAC-LC ADTS streams the hash scan also records sparse byte positions every 128 frames, enabling late clips with a short decoder warm-up. AAC, WAV, MP3, FLAC, Ogg and MOV-family input are allowed through a restricted pipe. Some containers need seekable input, and other formats can require decoding from the beginning. A decode taking more than 60 seconds fails. Use the file-based reader or the displayed timestamp in an external player if the clip cannot be prepared.

## Voice review

Choose **Voices** in the portable reader. This view indexes a recording when you first open it. The same label in another recording belongs to a separate index. Nothing in this view identifies everyone in a room or verifies a person's identity.

- Select a recording and optionally one or two labels. The comparison counts assigned labels separately from other candidates, including alternatives suggested for individual words. The queue includes excerpts mentioning either selection. Co-occurrence in an excerpt does not establish simultaneous speech.
- Select a chart interval to narrow the queue by excerpt start. The upper bars show the selected label or all excerpts. Lower bars show flagged overlap or the comparison label. A coral mark shows overlap. The chart counts excerpts by start time. Speaker duration remains unknown.
- Repeated labels are runs of at least two adjacent timed excerpts carrying the same assigned label, without a flagged overlap, with gaps between zero and two seconds. An unassigned excerpt starts no run. A run is a navigation aid only.
- Use the queue filters for missing labels, other candidates, flagged overlap, disagreements and words with ASR probability below 65%. A score measures word recognition only. Counts refer to supplied data. Without `--include-words` word-level diagnostics and candidates are absent.
- Focus the queue and use Up, Down, Home or End. Open Source details for the exact transcript and word diagnostics. If media is available, Play clip checks the selected original. Returning to Voices restores the queue position within the tab.

To confirm or correct a single excerpt, choose its current label, another candidate, Unassigned or a manual label. Select Draft confirmation or Draft correction. This leaves all original rows and transcript verification unchanged. Drafts disappear on reload or tab close. They are never written automatically.

Choose Draft to review individual changes. Download JSON creates a private plaintext `atlas.speaker_patch.v1` file with up to 4,096 changes. Each change includes the recording ID, excerpt ID, base revision (zero if absent), excerpt start, expected speaker, selected speaker and a confirm or correct decision. It contains no transcript, audio or voice vectors. The memory importer verifies the guards before applying changes. Rebuild the snapshot after an accepted import to see updated labels. A downloaded patch remains separate even after the in-tab draft is discarded.

## Optional daily brief

Generate an editorial reader from a trusted list of proposed notes. Place the output beside its original snapshot to keep its source links local.

```sh
python3 -B portable/brief.py /private/Atlas.html /private/cards.json /private/Brief.html --zone Asia/Jerusalem
```

Each JSON array item has a unique integer `number`, hierarchical `topics`, `kind`, `title`, `body`, source `cites`, optional `project`, optional `prior` and a proposed `priority` from 0 to 1. Supported kinds are action, decision, vision, question, idea, observation, note and belief. The example below refers to the synthetic excerpt above.

```json
[{"number":1,"topics":[["Field","Trail"]],"kind":"idea","title":"Sketch a route","body":"A drawing could clarify the trail options.","cites":["line-01"],"project":null,"prior":[],"priority":0.4}]
```

Citations use unique source row IDs. Prior references use existing lower card numbers. Explicit references and links based solely on a shared topic are labeled separately. The initial date has the most cited notes, using the latest date for ties. One note can appear on more than one day or hour according to its source starts. The selected zone governs this view. The linked Atlas reader uses the browser's zone.

Only cited excerpts, proposed notes and aggregate coverage are embedded. Coverage counts non-overlapping excerpt time per recording. Missing end times contribute no duration. The briefing preserves raw source wording and labels interpretations independently. It does not verify, execute or schedule a proposal.

## Transcript variants and word-level checks

Open these private files beside a single-session Atlas export. They never modify its transcript.

```sh
python3 -m portable.variants /private/Atlas.html /private/passes.jsonl /private/Compare.html
python3 -m portable.voice_map /private/Atlas.html /private/checks.jsonl.gz /private/VoiceMap.html
python3 -m portable.review_server /private/Atlas.html /private/parts.json /private/originals \
  --voice-checks /private/checks.jsonl.gz --start-voices --open-browser
```

- Alternative transcripts use one JSON object per segment, with `sessionId`, a descriptive `model` string, `start_ms`, `end_ms` in cumulative recording time and exact `text`. Midpoint grouping can shift words across windows. Number and negation differences flag places to listen.
- The voice map needs a snapshot exported with `--include-words`. It checks a separate UTF-8 JSONL stream, optionally gzip-compressed. The first record is `{"schema":"atlas-voice-map/1","sessionId":"example","voices":["A","B"]}`. Supply one record per excerpt in snapshot order, with `signature` from [voice_map.signature](voice_map.py) and a `checks` list in word order. This is an alignment check. It gives a caller with both inputs no proof of who generated them.
- Each check is `[proposed, reason, shared, risk, bins, candidates]`. Indices are zero-based into the session voices. Use -1 for unavailable and -2 for potential overlap. Counts use ten-millisecond bins. The [comparison module](../acoustics/corroborate.py) returns one possible set of fields. A hypothesis does not certify identity. Prepare both inputs on a trusted host. The [synthetic browser fixture](../ci/ui/voice-map.cjs) includes a small writer example.
- The ordinary offline page displays text only. Starting the loopback reader with matching checks also enables word playback with short context, plus excerpt playback. Switching selection stops playback. End the server to close the temporary local capability.

In the comparison views, J and K move forward and back. Canvas width represents media time. A voice lane scales its own token counts for visibility. The height of a mark cannot be compared across different voices.
