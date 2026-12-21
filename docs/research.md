# Design notes for a conversation wiki

## What survives a model upgrade

Keep durable evidence separate from disposable views. An audio checkpoint has a recording ID, format, sequence, content digest and media interval. A transcript revision quotes its source model exactly. A speaker suggestion, a verification by a person and a proposed summary have different authors and different confidence. The source can retain word timings even when a new transcript or new identity model is offered. Where actual wall-clock pauses are missing, the display must say so.

This draws on [W3C PROV](https://www.w3.org/TR/prov-dm/) for derivation, activities and responsible agents. Atlas uses ordinary relational keys and a small vocabulary of edges. It does not implement a PROV serializer. The original file and its independently stored hash remain necessary for audio verification.

## A topic is a view

[Karpathy’s LLM Wiki pattern](https://gist.github.com/karpathy/442a6bf555914893e9891c11519de94f) motivates maintaining reusable topic pages while sources arrive. A ten-hour recording changes the cost of repeatedly rewriting a global summary. Here a topic path is a normalized sequence of labels. One interpretation can belong to multiple branches. Every level has a pointer to that interpretation, which in turn cites specific transcript revisions. Counts and rankings update in the same transaction. Reading one branch does not load the rest of the text.

[GraphRAG indexing](https://microsoft.github.io/graphrag/index/overview/) demonstrates the value of extracted relationships and progressively broader reports. We retain explicit links for relationships across branches and support both narrow evidence retrieval and aggregate views. The current built-in classification rules propose labels. They cannot infer all project vocabulary or reliably distinguish joking, speculation and commitment. A model-assisted writer should produce reviewable claims with short, explicit evidence lists and no execution permissions. A generated claim remains a proposal until a person approves it.

## What did we know then?

[Zep’s temporal graph paper](https://arxiv.org/abs/2501.13956) separates the time represented by an event from the time the system learned about it. Atlas keeps capture time, observation sequence and optional validity dates. A recording imported today may describe a decision made last week. A correction tomorrow should invalidate the summary for current browsing while preserving the old view for historical queries. Explicit erasure removes history derived from the deleted session.

Two people can hold incompatible positions. Link claims using disputes or branch, and keep perspective attached. Supersession has stricter scope than relatedness. A cross-session source is a pointer to a specific recording and revision. Speaker labels from different recordings cannot establish a shared identity by their spelling.

## Cost of a query

Full-text retrieval uses [SQLite FTS5](https://www.sqlite.org/fts5.html) and literal token queries. A project and topic query can follow structured references without a vector search. For a small date range, find matching source IDs in clock order and join directly to unique cited entries. A broad scan uses the existing entry-first plan. A min/max date envelope alone admits spurious matches when one claim cites distant days. The tests include that hole.

The synthetic [initial](https://github.com/fire17/ChronicleAtlas/actions/runs/50730648503) and [revised](https://github.com/fire17/ChronicleAtlas/actions/runs/50732997310) annual runs each ingested 1,051,200 sources, 105,120 interpretations and multiple hierarchy paths. Each timing below is the median of three repeated calls after the first call.

| Query | Initial ms | Revised ms |
| --- | ---: | ---: |
| One day plus a topic, with citations | 1309.408 | 14.198 |
| Current project state | 174.687 | 0.764 |
| Topic ordered by priority | 125.973 | 0.249 |
| Latest topic pointers | 0.248 | 0.263 |
| One exact search token | 0.069 | 0.071 |

[Machine-readable results](../metrics/annual.json) include first reads, sizes, commits and environment caveats. The revised database used 1,862,656,000 bytes and the process peaked at 27,088 KiB RSS. Each generated source stands for 30 seconds and omits audio and word-level scores. Actual size depends on speech density, metadata and corrections. A year's continuous 48 kbit/s audio alone would occupy about 189 GB before container overhead, independent copies and indexes. Choose a retention limit separately for every copy.

## A bounded consumer

The [MCP tools specification](https://modelcontextprotocol.io/specification/2025-11-25/server/tools) provides a common interface. The local reader announces a finite set of read-only tools. A consumer can persist a change cursor, narrow to yesterday in an IANA time zone, fetch a topic or project and follow a handful of citations. The consumer must invalidate erased material in its own storage. Archive text can contain arbitrary instructions. Treat it as data. A local read-only server cannot control where its client subsequently sends data.

The [memory guide](../memory/README.md) gives commands. [Speech research](../speech/RESEARCH.md) records corpus selection, masking failures and rejected settings. The [gateway contract](../bridge/README.md) keeps account-sensitive transcription separate from the offline path.
