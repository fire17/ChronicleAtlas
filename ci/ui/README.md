# Interface checks

The GitHub Actions workflow `ui.yml` exercises the checked-in assets directly with Chromium. Packaging the Android APK and publishing the fictional demo run independently.

## What the suite verifies

| Surface | Tested behavior | Verification boundary |
| --- | --- | --- |
| Hebrew and English | Widths 320, 390, 760, 768, 1051, 1440, header collisions, horizontal overflow, visible controls | CSS geometry and desktop Chromium screenshots |
| Time dial | Pointer drag, keyboard arrows, date selection, six scales including ISO weeks and cumulative counts | Synthetic calendar events |
| Timeline | Drag to scrub, keyboard navigation, direct zoom, ordering and citation playback | Timestamps and simulated bridge offsets |
| Replay | Timestamp groups, interval boundaries, pause and resume, source jump and return, explicit overview pacing, reduced motion | Synthetic events and simulated indexed seeks |
| Day review | Editable topic paths, projects, relevance, stale classifications and pending vs accepted counts | Simulated proposals, no external task dispatch |
| Integrity display | Show checks on interrupted recordings, partial vs structure-only results, zero-packet rate and Android silencing with incomplete observations | Synthetic native audit events |
| Topic map | Parent and child navigation, counts of shared sources, hierarchy pagination | Supplied topic paths |
| Topic growth | Reversible per-topic seeks, fixed positions, deduplicated edges, historical counts and independent summary review | Fictional conversation, synthetic crossing-year ISO week, and a 50k-row local seek exercise |
| Transcript | Exact text, HTML escaping, unverified labels, edited revision and initial source retained, proposal controls | Source presentation and bridge request shape |
| Android controls | Simulated consent, pause/resume, silent input, live mode, retention, optional capture settings, model installation and export requests | In-memory bridge substitute |
| Portable export | 50,000 rows, script terminators and CRLF, navigation by day, project, action and fragment, invalid replacements, file permissions | Disposable synthetic data on the CI runner |
| Optional media | Reject a same-name, same-size file with a different digest, then open a generated WAV at a part-relative timestamp | In-memory browser audio objects |

The Android device workflow owns microphone-service and lifecycle checks. Acoustic accuracy and diarization error require a separate benchmark with reference speech. These browser tests provide no accuracy or battery-life estimates. The performance line records wall-clock intervals on a shared runner. Use repeated runs and identical fixtures before drawing comparisons.

## Artifacts and privacy

The screenshots in `web-previews/` contain only generated examples, including a fake recorder timer and synthetic correction history. The large snapshot tests use a separate disposable temp folder and produce no screenshots. These checks do not need access to private recordings, connected accounts, API keys or external model services.

To reproduce inside an isolated test checkout using the hosted Ubuntu image, run the exact commands pinned in [the interface workflow](../../.github/workflows/ui.yml). Do not put personal audio or exports in the checkout.

The same workflow exercises a loopback-only viewer on disposable files. Browser and HTTP tests verify rejection of a wrong host, origin, path, symlink, altered source, unapproved media selection or excessive body. They check clip bounds, precise source offsets, no-store headers, and isolation from supplied executable HTML. A separate test synthesizes AAC-LC ADTS with four sample rates to check late-word seeking, and simulates both browser launch outcomes. Android folder-backup coverage in this suite uses a simulated permission flow and checks consent, earlier-recording scope, retry and disable. Real storage providers require a device test.

The portable voice test uses 50,000 rows in one synthetic recording plus a second recording reusing a label. It checks the separation of label scopes, possible labels, repeated runs, overlap and model disagreement, keyboard navigation and a user-triggered JSON download with the exact allowed schema. It also checks that duplicate source identifiers cannot be patched.

The separate `node ci/ui/brief.cjs` command tests a Hebrew-first daily briefing with 10,000 generated rows and 84 proposed notes. It validates missing, duplicate and ambiguous links, preservation of source text including line endings, a real local anchor jump, prior and dependent notes, search in Arabic, mobile geometry and zone handling with the browser set to a different zone.

Android session naming checks use a synthetic 57-row speaker list in the simulated bridge. The tests cover keyboard selection, disabled overlapping, ambiguous or reviewed entries, names reserved by the device, cross-page subsets, the 50-row limit, preview-only calls, stale revisions, interrupted reviews and a rejected apply. They verify that the final explicit Apply uses exactly the previewed payload. Actual database transactions and device-level speech accuracy are outside this browser suite.
