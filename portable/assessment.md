# Blind speaker assessment

Measure how often the speaker attached to a timed word agrees with private listening notes. Scores compare anonymous labels within one session. They say nothing about a person's identity, the wording of the transcript or the number of silent people present. These are conditional assignment metrics. They are unsuitable for reporting a full-recording diarization error rate or word error rate.

## Prepare a local evaluation

1. Create an Atlas snapshot with the media manifest and `--include-words`. Choose sample anchors using a procedure specified before looking at the results. Include ordinary moments as well as a separate challenge sample.
2. Write a [blind listening plan](annotate.md) and the split file below. Reserve one set of ordinary samples for matching anonymous IDs. Keep another set for evaluation. Fix the split and confidence threshold before annotating. Keep predictions and grouping information out of the annotator's workbook.
3. Label the original audio with the same anonymous roster across the recording, then export the JSON. Keep uncertain, skipped, unfinished and non-speech intervals distinct. Use an explicitly marked span for genuine silence.
4. Run the assessment locally. Keep all input files and the report private. Publish only deliberately selected aggregates with the sampling procedure, threshold and denominator.

The split uses one-based Atlas anchor numbers. They are independent of presentation order in the listening plan.

```json
{
  "schema": "atlas.annotation_split.v1",
  "reference": [2, 8],
  "heldOut": [15, 22],
  "challenge": [29]
}
```

Each plan anchor must occur exactly once. The reference and held-out arrays need at least one anchor each. The challenge array can be empty. Across and within groups, the complete source windows must be disjoint in both session time and file time for each original SHA-256. End-to-start adjacency is allowed. This protects against leakage and double counting. Nearby non-overlapping excerpts can still be statistically dependent.

```sh
python3 portable/assessment.py Atlas.html samples.json labels.json split.json report.json \
  --voice-map checks.jsonl.gz --min-confidence 0.8
```

Omit `--voice-map` to score only the initial per-word assignments. The optional voice map is the source-aligned `atlas-voice-map/1` JSONL or JSONL.gz used by the portable voice map viewer. It must match the entire snapshot's session, rows and word timings. `--min-confidence` applies to human ratings and defaults to 0.8. A span rated exactly at the threshold is eligible. Output replacement requires `--force`. The library entry point is `assess(snapshot, plan, labels, split, voice_map=None, min_confidence=0.8)` with the final two arguments passed by keyword.

The command reads inert data from the snapshot, verifies the annotation export against the plan and checks the optional voice map signatures. It does not open audio, execute the input HTML, call a network service or print report data. The report contains aggregate counts and durations. It omits the roster, mapping, model labels, anchor numbers, source timestamps, file hashes, paths, text and audio. Signatures detect mismatches. They cannot establish who created a file or whether a judgement is correct.

## How the label mapping is frozen

Only confidently annotated, single known, non-remote speech in `reference` can vote. Every interval is split at word and annotation boundaries. On each interval, a single distinct positive model label among all available predictions earns its duration in integer milliseconds for the corresponding anonymous human voice. Duplicate assignments do not add extra votes. Multiple distinct model labels on the same interval earn no vote. The two model outputs share the vocabulary defined by the voice map. Using their union for this calibration lets an additional checked assignment contribute if the initial system abstained.

One maximum-weight, one-to-one assignment matches model labels with human labels. Dummy matches carry zero weight. Each selected positive match is tested by excluding it and solving again. A match is fixed only when exclusion lowers the optimum. This avoids arbitrary decisions on symmetric references. The same fixed mapping is applied to every group and both systems. Human labels in `heldOut` and `challenge` cannot modify it.

Read `alignment.fixedPairs` and `fixedMs` alongside `ambiguousPairs` and `conflictingMs`. The ambiguity counter covers selected positive pairs withheld because of ties. `fixedMs` is support for retained pairs, while `votedMs` covers all unambiguous votes, including disagreement with the final mapping. Zero fixed pairs means the reference set does not support a resolved score. At most 16 human labels and 512 model labels with reference support are accepted. This assessment does not tune thresholds, require names or enroll speakers for future sessions.

## Reading the report

`atlas.assessment.v1` has separate `groups.reference`, `groups.heldOut` and `groups.challenge` objects. The first is a calibration diagnostic. Report the other two separately. If challenge clips were chosen for disagreement, their error rates cannot estimate prevalence in ordinary conversation.

- `samples` counts saved, partial, pending and skipped clips. `withoutTimedWords` overlaps those statuses.
- `referenceTimeMs` partitions the full source duration. Uncovered time is `unreviewed`, including any tail beyond the 22-second listening cap. `beyondClip` is a subset of unreviewed time. Labelled spans are classified in order of precedence as uncertain, low confidence, unknown, explicit non-speech, or known speech. A span with both known and unknown speakers goes to unknown. Known speech has four separate categories, single, overlap, remote single and remote overlap.
- `wordCounts` partitions all word records. Missing or invalid times, text reconstruction mismatches, outside words, clipped words and words crossing a reference boundary stay explicit. Timings use absolute session milliseconds. Eligible intersections still contribute to duration scores when a word crosses a boundary, with no interpolation. Adjacent spans with the same eligibility and label set are merged.
- `systems.initial` uses the word's own speaker. `systems.checked` uses the checked assignment. Blank or unknown initial labels and negative checked codes abstain. Negative code −2 also flags possible overlap. No candidate or row-level fallback becomes a word assignment.
- `singleWords` scores only complete words inside one eligible, local single-speaker region. The duration sections use elapsed milliseconds with half-open intervals. Overlapping words are evaluated together as a set. One millisecond counts once. Multiple assignments or explicit overlap flags are additional diagnostic counts. `overlapFlagMs` measures intervals covered by flagged words and is not a measurement of the acoustic overlap duration.
- Within each speech section, eligible time equals assigned plus abstained plus time without a timed word. A timed word carrying no speaker assignment is an abstention. A gap without timed words is counted separately. `correct` requires an exact set match. `partialSet` is a proper nonempty subset of the human speakers. A resolved incompatible set is `wrong`. Any unknown model-to-human mapping gives `unmapped`.
- `assignmentRate`, `abstentionRate`, `noTimedWordRate` and `correctShare` use the full eligible denominator. `errorAmongResolved` counts wrong and partial sets over resolved assignments. `errorAmongAssignedLower` and `errorAmongAssignedUpper` divide by all assignments and respectively count unresolved model IDs as correct or incorrect. These sensitivity bounds describe uncertainty in ID mapping. They do not estimate statistical confidence. Empty denominators produce JSON null.
- `nonSpeech.falseAssignmentRate` is the proportion of explicitly annotated non-speech time carrying any speaker assignment. A word without a label can still appear on non-speech. Its duration remains visible as abstained time.

Compare the denominators, coverage, errors and unmapped time together. A system can lower its conditional error rate simply by withholding more assignments. Neither sampled duration nor individual word counts establish statistical independence or performance across languages, rooms and microphones.

The synthetic suite runs under `python3 -B -m unittest ci.ui.test_assessment`. It includes an exhaustive small-matrix cross-check, source mismatch and contamination failures, an ambiguous optimum and a test that edits evaluation labels while keeping the fitted mapping diagnostics fixed.
