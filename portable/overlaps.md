# Overlapping voice drafts

Use the optional reviewer to compare two machine channels for one interval. The labels, words and timing are hypotheses. Only the original recording can be played. This page has no export, promotion to transcript, speaker correction or identity enrollment.

## Make a private page

Start with a portable Atlas snapshot built with `--media-manifest`. Keep the report and exported HTML private.

```sh
python3 portable/overlaps.py Atlas.html overlaps.json Overlaps.html
```

Write the page beside the snapshot so links to `Atlas.html#e-N` resolve. Replacement requires `--force`. Opening the file needs no network or audio file. The page contains draft words, anonymous voice candidates and location references. It omits original transcript text, session IDs, file names for audio, part digests and derived audio.

## Listen on the same computer

To enable original playback, install ffmpeg and start the local viewer with the matching manifest and the folder containing the original parts.

```sh
python3 portable/review_server.py Atlas.html parts.json ./audio \
  --overlap-checks overlaps.json --start-overlaps --open-browser
```

Verify permission in the page, then choose a source. The original window button plays the mixture used for the separation test, even if the transcription skipped that interval. The excerpt buttons follow the Atlas transcript. Playback starts up to 150 ms before the estimated overlap. Use the controls to hear the preceding context.

The host binds a numbered window to the supplied report, session, part digest and fixed interval at startup. Each request selects only that number or an Atlas anchor. The host checks the digest on original audio before decoding. Review only trusted reports since they determine which original audio windows become available. No window longer than 22 seconds can be selected and each excerpt preview ends at 22 seconds. Revoking consent, changing interval or leaving the page clears the player. Stop the local viewer with Ctrl+C.

## Report format

This intentionally fictional shape uses a placeholder digest. Replace it with the SHA-256 of the exact original part in the snapshot manifest.

```json
{
  "schema": "atlas.overlaps.v1",
  "sessionId": "synthetic-session",
  "voices": ["V01", "V02"],
  "items": [
    {
      "part": 1,
      "sha256": "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa",
      "windowStartMs": 500, "windowEndMs": 3000,
      "startMs": 1200, "endMs": 2350,
      "status": "draft",
      "flags": ["model_disagreement"],
      "channels": [
        {
          "voice": 0, "candidates": [1], "confidence": 0.56,
          "text": "solar orbit",
          "words": [
            {"text": "solar", "startMs": 1020, "endMs": 1600, "confidence": 0.71},
            {"text": " orbit", "startMs": 1650, "endMs": 2490}
          ],
          "flags": ["ambiguous"]
        },
        {
          "voice": -1, "candidates": [], "confidence": null,
          "text": "ירח",
          "words": [{"text": "ירח", "startMs": 1370, "endMs": 1820}],
          "flags": ["low_confidence"]
        }
      ]
    }
  ]
}
```

- All times are integer milliseconds from the beginning of the same original part. Ranges include their start and exclude their end. The analysis window encloses the target. Every word lies within the window and intersects the target for positive duration. Include whole words with their original whitespace, sorted by start. Joining them without separators must exactly reproduce the channel text.
- A `draft` has exactly two estimated channels. An `abstain` has either no channels or two discarded channels. The latter keeps only item-level reasons and references. A gap in Atlas source rows remains an explicit gap. No anchor or speech is invented.
- Voice references are zero-based indexes into `voices`. Use `-1` for unknown. Optional confidence values range from 0 to 1 or are null. They express model scores only.
- Supported flags are `low_confidence`, `ambiguous`, `insufficient_audio`, `bleed`, `duplicate`, `timing`, `model_disagreement`, `missing_speech`, `unsupported` and `other`. Unrecognized codes become `other`.
- The renderer derives source links by matching session, part and positive overlap with the source interval. If `anchors` is provided it must contain exactly those one-based Atlas ordinals. Changing any part digest blocks rendering.
- A report covers one session, up to 5,000 intervals, 200,000 draft words, 1,024 words per channel for one interval and 100,000 source links. Input and embedded JSON each have a 48 MB cap.

Use Page Up and Page Down for intervals, Tab to reach each channel and the arrow keys or Home and End to inspect words. The selected word is highlighted in the timing diagram. All navigation state stays in memory.
