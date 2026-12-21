# Chronicle Atlas · אטלס

[Try the interactive demo](https://akeyo.io/ChronicleAtlas/) · [Android previews](https://github.com/fire17/ChronicleAtlas/releases) · [Builds and independent checks](https://github.com/fire17/ChronicleAtlas/actions)

Record long conversations on Android. Browse the day by turning a time dial, follow a topic across sessions and trace an interpretation back to a speaker hypothesis, the original transcript and a point in the recording.

**גרסת ניסוי** · [פתיחת ההדגמה](https://akeyo.io/ChronicleAtlas/) · [גרסאות APK חתומות](https://github.com/fire17/ChronicleAtlas/releases)

ההדגמה משתמשת בשיחה בדויה. באפליקציה, התחילו בדקה קצרה עם הסכמת המשתתפים. בדקו הקלטה, השהיה, המשך, השמעה וייצוא. חבילת התמלול המקומית היא בחירה נפרדת. סימון של הצעה, זיהוי קול משוער ואישור תמלול הם שלושה דברים שונים. שמרו עותק עצמאי של שמע חשוב.

## Choose a starting point

| Task | Where to begin |
| --- | --- |
| Record and recover audio | [Phone guide](android/README.md) including retention, checkpoints and limitations |
| Preview live Hebrew words | Install the optional [Hebrew pack](speech/NOTICES.md#optional-hebrew-language-pack) in a preview with the review runtime. Open the live words screen and enable temporary captions. Switching language models is manual. |
| Analyze a local file or recording archive | [Desktop speech worker](speech/README.md) with model options and an offline path |
| Review a timeline without a server | [Portable viewer](portable/README.md) with local media lookup and graph replay |
| Retain corrections, browse branches and ask an agent for changes | [SQLite memory, JSON and read-only MCP](memory/README.md) |
| Assess a model choice | [Speech experiments](speech/RESEARCH.md), [model sources](speech/NOTICES.md) and [engineering record](docs/log.md) |
| Compare versions of a transcript or inspect a speaker change | [Word evidence, variants and short local clips](portable/README.md#transcript-variants-and-word-level-checks) |
| Understand the indexes and storage costs | [Conversation wiki design and one-year simulation](docs/research.md) |
| Understand the scope | [Design and acceptance cases](docs/brief.md) |

## What to expect

- A visible user-started foreground service writes continuous AAC between pauses. It syncs roughly every two seconds and seals checkpoints every 10, 15 or 30 seconds. The on-device speech queue can lag behind capture.
- The optional local model bundle downloads on request. It proposes anonymous speaker tracks and a draft transcript. The phone can suggest topics and actions in Hebrew, Arabic and English using editable rules. More expensive models and experiments run separately in the desktop worker.
- The dial changes the time window from a minute to a year. Inspect a source, replay growth and return to your selection. An exported HTML snapshot contains the actual text. Keep it private.
- The local memory service keeps original and revised text, proposed interpretations and references in separate tables. Time windows, topic paths and paged retrieval bound the amount sent to an agent. Publishing this repository never requires an actual conversation.

## Evidence and limits

[Ten hours of synthetic audio](https://github.com/fire17/ChronicleAtlas/actions/runs/50722804838) passed the accelerated Android emulator exercise. [Process death and recovery](https://github.com/fire17/ChronicleAtlas/actions/runs/50723267506), [recording profiles and ZIP verification](https://github.com/fire17/ChronicleAtlas/actions/runs/50724554562), [local speech and deletion](https://github.com/fire17/ChronicleAtlas/actions/runs/50723575161) and [50,000-row replay](https://github.com/fire17/ChronicleAtlas/actions/runs/50724700337) have separate exercises. Each run documents its own commit. Builds publish independently of tests.

A synthetic two-voice probe produced just one phone speaker label. Interleaving, calls, acoustic bleed, music and short responses remain challenging. Audio can reveal active voices. It cannot count silent people in a room. Verify consequential wording and identities by listening.

This is a preview. Test the microphone and power behavior on your own device. Checkpoints on a phone do not protect against losing the phone itself. Keep recordings, speaker data, model files, databases, transcripts and exports outside public repositories. Use the recorder with the knowledge and agreement of everyone involved.
