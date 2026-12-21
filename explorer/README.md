# Atlas conversation explorer

The map, journal, voice clock and source reader share one time cursor. Drag the brass dial or play a recording at high speed to see which branches have evidence by that time. Change the time window to inspect a particular minute, hour or day.

## Run locally

From the repository root, with Python 3.11+ and a local time zone database, try the fictional river survey in a new directory outside the repository.

```sh
python3 -B -m explorer.fixture /path/to/new/survey.sqlite
python3 -B -m explorer /path/to/new/survey.sqlite --zone UTC --open
```

The fixture contains synthetic data including deliberately unsafe markup to exercise escaping. Only use the fixture tools on a disposable example database. For a live-update demonstration run `python3 -B -m explorer.fixture /path/to/new/survey.sqlite --append` once on that example while the map is visible.

Use a real graph with the zone of the recording. Optional clip playback requires FFmpeg on PATH, a validated parts manifest and its local media directory.

```sh
python3 -B -m explorer /private/Graph.sqlite --zone Asia/Jerusalem --open \
    --parts /private/parts.json --folder /private/recordings
python3 -B -m explorer /private/Graph.sqlite --zone Asia/Jerusalem \
    --export /private/Map.html
```

The live server listens on the loopback interface with a fresh random URL. Keep that URL private. Control-C stops the server. After two hours with no requests it stops automatically. The HTML export is a frozen copy with transcript text, links, optional text embeddings and voice estimates. Keep the export private too. Audio is available only on the live server. If present, an adjacent Atlas.html provides optional links to the older reader.

## What to try

1. In **Map**, click a topic to reveal its children and see when it was discussed. Drag the background to pan, scroll to zoom or drag a topic to reposition it. The fit control restores the original layout.
2. Open **Wiki**. Switch between the timeline and topics. A journal entry leads to an evidence view with its direct neighbors. The side reader lists the sources even when the diagram can only fit a few. Use Back to resume reading.
3. Choose **Trace a connection** and pick two nodes using the canvas or search. The search buttons also work with Command-K, Control-K or slash. Paths use stored links in either direction. A path can include a shared topic. It does not establish agreement.
4. Select **Similar** on an excerpt to compare indexed passages. Dashed connections are local text-similarity suggestions. A similarity score is not a confidence estimate or an assertion that someone agrees.
5. Turn on **CC** to see a currently active transcript line. Select its time to inspect nearby wording. The displayed text preserves the selected revision. A machine draft may still differ from the audio.
6. **Voices** plots transcript units in clockwise order. Rings follow the legend from outside inward. Red marks possible overlap, grey marks other withheld units. A ring segment opens one source from the interval. Counts describe model assignments. Listening and human labels are still needed to measure accuracy.
7. Switch between English and Hebrew with the language control. Source text stays in its original language. Space starts or pauses time replay. Escape steps back. Press 0 to fit the map.

## Boundaries and checks

- The live tab checks SQLite for changes every three seconds while visible. Only a changed payload replaces the graph. The reader uses a read-only transaction and rejects stale clip requests. This process does not start recording, run transcription or produce new entries.
- The time filter uses recorded speech time and the latest available graph. A summary may use evidence later than the cursor. The reader flags partial evidence and preserves earlier wording when a citation points to an older revision. A transcript phrase can belong to several topics.
- Local playback verifies the part hash before decoding up to 22 seconds. The viewer includes no external scripts, analytics or fonts. The map is bounded to 60,000 sources. A larger archive needs paging and a retained index.
- The separate development replay template expects a local dataset in the JSON script element. It counts delivery activity by commit time and separates workflow outcomes from milestones. Times for coincident commits can be inspected with the previous and next buttons.
- [GitHub Actions](https://github.com/fire17/ChronicleAtlas/actions/workflows/explorer.yml) checks read consistency and runs independent browser suites on synthetic examples. Its screenshots contain fictional data.

## 2026 video references

This shortlist uses public descriptions and indexed chapters. The notes explain what to look for and how to try the corresponding interaction in Atlas.

| Demo | Design question | In Atlas |
| --- | --- | --- |
| [Recall Graph View 2.0 · focus at 17:38](https://www.youtube.com/watch?v=EyC1P3hyMgI&t=1058s) and [pathfinding at 19:25](https://www.youtube.com/watch?v=EyC1P3hyMgI&t=1165s) | How can someone get from a crowded map to an explanation of one connection? | Select a branch, then trace a path and read each step. |
| [NEXUS · graph at 0:10](https://www.youtube.com/watch?v=j0HmTydQIbU&t=10s) and [backlinks at 0:51](https://www.youtube.com/watch?v=j0HmTydQIbU&t=51s) | How can readers leave the canvas without losing evidence? | Follow a journal entry to the transcript and then return to the same entry. |
| [K-Plex · Obsidian graph navigation](https://www.youtube.com/watch?v=pQbv5jSaW9Q) | Can hierarchy and associative links coexist? | Select a nested topic, then inspect the other topics that cite the same source. |
| [Claudeopedia · interactive wiki](https://www.youtube.com/watch?v=v1suC9lWJ2I) | How can a large collection keep a recognizable shape? | Topic positions stay stable while the time cursor moves. |
| [InfraNodus · LLM wiki demonstration at 8:57](https://www.youtube.com/watch?v=yYSTsKo8moU&t=537s) | How can an idea lead to another without making an unsupported claim? | Similar passages have dashed links, separate from stored relationships. |
| [Graph and timeline investigations](https://www.youtube.com/watch?v=F3FF7Ta38t0) | Can a time selection and an evidence selection illuminate one another? | The timeline highlights the selected topic and filters the graph in return. |
| [Thu Vu · GraphRAG visualization at 30:24](https://www.youtube.com/watch?v=JTVx6i6MzVw&t=1824s) | Which details become legible at the next level of zoom? | Zoom from topics into index headings and individual source points. |
| [Temporal RAG with Graphiti](https://www.youtube.com/watch?v=nIM_NimxxRc) | What should change when new evidence arrives? | The feed replaces its view from a consistent revision and keeps the selected node where possible. |
| [AI START · persistent LLM wiki](https://www.youtube.com/watch?v=S1cS-qI-RUw) | How do we reuse compiled knowledge while keeping the underlying material available? | The journal and source reader use the same local archive. |

For additional detail on linked time filtering, see the [Cosmograph timeline controls](https://next.cosmograph.app/docs/app/how-to-use/). The [InfraNodus wiki guide](https://support.noduslabs.com/hc/en-us/articles/26724863249180-Supercharging-LLM-Wiki-with-Knowledge-Graphs-Build-a-Self-Evolving-Research-System) discusses how graph analysis fits into wiki maintenance.
