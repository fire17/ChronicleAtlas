# Blind speaker annotation

Create a small local reference set by listening to original audio. Each workbook covers one recording. The page starts with no speaker roster. It never includes a transcript, a model prediction, a person's name, a file name, or audio bytes.

## Make the workbook

Start from an Atlas HTML snapshot with its original media manifest embedded. Choose 1 to 200 distinct excerpt numbers from the same recording. Numbers start at 1 and match the ordinal in each Atlas link, such as `#e-2`. The order you supply is the presentation order. Avoid selecting only excerpts with predicted disagreement when estimating overall quality.

```json
{"schema":"atlas.annotation_plan.v1","anchors":[2,8,15]}
```

```sh
python3 portable/annotate.py Atlas.html samples.json Annotate.html
```

Existing files are protected unless you pass `--force`. Open the generated HTML directly in a modern browser. It accepts the original mono or stereo PCM16 WAV, up to 128 MiB per file, at 8 to 96 kHz. Select the audio explicitly. The browser compares its size and SHA-256 against the manifest before decoding the chosen span. The page holds the selected file handle temporarily and repeats verification when loading another clip.

For compressed audio or larger original files a local host can import `portable.annotate.listening_page(snapshot, plan, eligible)`. The arguments are the snapshot path, plan path or decoded plan, and the trusted clip map from the review host. The function returns UTF-8 byte chunks and a Content Security Policy. Serve those chunks from a sibling of the host's protected `clip` endpoint. The included adapter asks for one existing anchor. The host verifies the original media digest and controls the seek bounds. No client-chosen path, start time, or duration is sent to the host.

Use the workbook and recordings only with permission. The file-opened workbook blocks network connections. The optional hosted version permits the same origin for playback. No microphone, cloud service or browser storage is needed. The workbook contains source fingerprints and timings. Keep both the workbook and the exported annotations private.

## Label a sample

1. Confirm permission. Load the source, play the selection, or replay the entire sample.
2. Set the playhead and choose **Here** beside a boundary. You can also type whole milliseconds from the beginning of this clip.
3. Add an anonymous label for each voice you hear. Reuse it for the same voice in this recording. Select multiple labels in one span for overlap. Keep the labels separate from any model-generated identifiers.
4. Mark unknown speech, uncertainty, remote audio or no speech where appropriate. Choose your confidence and save the span. The next uncovered interval becomes available for editing.
5. Select a saved span to change its boundaries or assignments. Manage the roster to retire unused labels. Skip a sample you cannot judge or continue to the next one to leave a partial annotation.

When focus is outside text and select fields, **P** controls playback. **[** and **]** set the start and end. **1–9** toggle V01 through V09. Use **Ctrl+Enter** or **Command+Enter** to save the current span. The playhead and numeric fields respond to arrow keys.

Saving a span edits only the open tab. Before closing, choose **Export**, inspect the counts and explicitly download the JSON. To continue later, open the same workbook, choose **Resume**, select the JSON and confirm the replacement after validation. Closing or clearing the tab loses unexported work. Audio is never part of the export.

## Data contract

Use `assemble(snapshot, plan)` to obtain the sanitized sample set. Use `validate_export(payload, draft)` before scoring. It accepts the resulting payload and an export path or decoded dictionary. It returns the checked draft, raising an error on a mismatch. The format is `atlas.annotation.v1`.

- `setSignature` binds the ordered samples. The individual `signature` covers the anchor, recording and row IDs, revision, wall and media offsets, part, clip length and the source file's size and SHA-256. These are alignment checks. They cannot prove the authenticity of the recorder or annotator.
- `roster` contains zero to sixteen different anonymous identifiers from `V01` through `V16`. Each item in `samples` contains `anchor`, `signature`, `durationMs`, `sourceDurationMs`, `status`, `spans` and `uncovered`.
- Each of up to 64 spans per sample represents the half-open interval `[startMs,endMs)` in integer milliseconds relative to the selected excerpt. Add the Atlas row's `offsetMs` for recording time or `partOffsetMs` for the original file. Spans must be sorted and disjoint. If only some of an interval contains simultaneous voices, split it at each change.
- `voices` lists the active anonymous labels. `unknown` means at least one unassigned audible voice. It can coexist with known voices. `uncertain` records doubt about the annotation. `remote` marks speech heard through another device. `nonSpeech` is an explicit judgement and excludes all voices, unknown speech and remote speech. `confidence` is the annotator's own rating from 0 to 1.
- `durationMs` is the available clip duration, capped at 22 seconds. `sourceDurationMs` is the entire Atlas excerpt duration. `uncovered` is the exact list of gaps across that entire excerpt, including a tail beyond the clip cap. Each gap contains only `startMs` and `endMs`.
- Status is `pending` or `skipped` for a sample with no spans, `partial` for labelled samples with any uncovered interval, and `saved` for full coverage. Exclude uncovered time from accuracy calculations. Only explicit `nonSpeech` can serve as a negative reference. Declare how you score uncertain, unknown and remote speech and how overlapping windows are handled.

The synthetic Playwright check is `node ci/ui/annotate.cjs`. It uses generated tones, disposable files and an in-memory loopback mock.
