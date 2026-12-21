PRAGMA foreign_keys=ON;
PRAGMA secure_delete=ON;
PRAGMA journal_mode=WAL;
PRAGMA busy_timeout=5000;
CREATE TABLE IF NOT EXISTS changes(
    seq INTEGER PRIMARY KEY AUTOINCREMENT, observed INTEGER NOT NULL,
    op TEXT NOT NULL, entity TEXT, session TEXT
);
CREATE INDEX IF NOT EXISTS observation_time ON changes(observed,seq);
CREATE TABLE IF NOT EXISTS sources(
    uid TEXT PRIMARY KEY, session TEXT NOT NULL, external_id TEXT NOT NULL,
    start_ms INTEGER NOT NULL, end_ms INTEGER NOT NULL,
    wall INTEGER NOT NULL, speaker TEXT NOT NULL,
    original TEXT NOT NULL, payload TEXT NOT NULL,
    created INTEGER NOT NULL REFERENCES changes(seq),
    UNIQUE(session,external_id)
);
CREATE INDEX IF NOT EXISTS event_clock ON sources(wall,uid);
CREATE INDEX IF NOT EXISTS speaker_clock ON sources(session,speaker,wall);
CREATE TABLE IF NOT EXISTS revisions(
    seq INTEGER PRIMARY KEY REFERENCES changes(seq),
    source TEXT NOT NULL REFERENCES sources(uid) ON DELETE CASCADE,
    original_review TEXT NOT NULL, actor TEXT NOT NULL, verified INTEGER NOT NULL,
    speaker TEXT NOT NULL, replaced INTEGER REFERENCES revisions(seq) ON DELETE CASCADE
);
CREATE INDEX IF NOT EXISTS reviews ON revisions(source,seq DESC);
CREATE TABLE IF NOT EXISTS turn_labels(
    revision INTEGER NOT NULL REFERENCES revisions(seq) ON DELETE CASCADE,
    start_utf16 INTEGER NOT NULL, speaker TEXT NOT NULL,
    PRIMARY KEY(revision,start_utf16)
) WITHOUT ROWID;
CREATE VIRTUAL TABLE IF NOT EXISTS search USING fts5(content,uid UNINDEXED,prefix='2 3',tokenize='unicode61 remove_diacritics 2');
CREATE TABLE IF NOT EXISTS paths(
    id TEXT PRIMARY KEY, label TEXT NOT NULL, parent TEXT REFERENCES paths(id), lineage TEXT NOT NULL UNIQUE
);
CREATE TABLE IF NOT EXISTS entries(
    id TEXT PRIMARY KEY, seq INTEGER UNIQUE NOT NULL REFERENCES changes(seq),
    kind TEXT NOT NULL, summary TEXT NOT NULL, producer TEXT NOT NULL,
    perspective TEXT NOT NULL, project TEXT, relevance REAL NOT NULL,
    valid_from INTEGER NOT NULL, valid_to INTEGER, status TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS state_time ON entries(valid_from,seq);
CREATE INDEX IF NOT EXISTS projects ON entries(project,valid_from,seq);
CREATE INDEX IF NOT EXISTS project_seq ON entries(project,seq);
CREATE TABLE IF NOT EXISTS citations(
    entry TEXT REFERENCES entries(id) ON DELETE CASCADE,
    source TEXT REFERENCES sources(uid) ON DELETE CASCADE,
    revision INTEGER NOT NULL REFERENCES revisions(seq) ON DELETE CASCADE,
    PRIMARY KEY(entry,source)
);
CREATE INDEX IF NOT EXISTS supports ON citations(source,entry);
CREATE TABLE IF NOT EXISTS topics(
    entry TEXT REFERENCES entries(id) ON DELETE CASCADE,
    path TEXT REFERENCES paths(id), leaf INTEGER NOT NULL, PRIMARY KEY(path,entry)
);
CREATE INDEX IF NOT EXISTS memberships ON topics(entry,path);
CREATE TABLE IF NOT EXISTS links(
    src TEXT NOT NULL REFERENCES entries(id) ON DELETE CASCADE,
    rel TEXT NOT NULL, dst TEXT NOT NULL REFERENCES entries(id) ON DELETE CASCADE,
    since INTEGER NOT NULL REFERENCES changes(seq), PRIMARY KEY(src,rel,dst)
);
CREATE INDEX IF NOT EXISTS related ON links(dst,rel,src);
CREATE TABLE IF NOT EXISTS tombstones(
    session TEXT PRIMARY KEY, erased INTEGER NOT NULL REFERENCES changes(seq)
);
CREATE TABLE IF NOT EXISTS dirty(
    path TEXT PRIMARY KEY REFERENCES paths(id) ON DELETE CASCADE, touched INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS device_heads(
    source TEXT PRIMARY KEY REFERENCES sources(uid) ON DELETE CASCADE,
    device INTEGER NOT NULL, revision INTEGER NOT NULL REFERENCES revisions(seq) ON DELETE CASCADE,
    digest TEXT NOT NULL
);

-- The latest topic index is a projection of unchanged citations. Store pointers only.
CREATE INDEX IF NOT EXISTS next_topic ON paths(parent,id);
CREATE TABLE IF NOT EXISTS wiki_cards(
    path TEXT NOT NULL REFERENCES paths(id) ON DELETE CASCADE,
    entry TEXT NOT NULL REFERENCES entries(id) ON DELETE CASCADE,
    first_wall INTEGER NOT NULL, last_wall INTEGER NOT NULL,
    seq INTEGER NOT NULL, relevance REAL NOT NULL, kind TEXT NOT NULL, status TEXT NOT NULL,
    PRIMARY KEY(path,entry)
) WITHOUT ROWID;
CREATE INDEX IF NOT EXISTS wiki_references ON wiki_cards(entry);
CREATE INDEX IF NOT EXISTS wiki_latest ON wiki_cards(path,last_wall DESC,seq DESC);
CREATE INDEX IF NOT EXISTS wiki_rank ON wiki_cards(path,relevance DESC,last_wall DESC,seq DESC);
CREATE INDEX IF NOT EXISTS wiki_kind ON wiki_cards(path,kind,last_wall DESC,seq DESC);
CREATE TABLE IF NOT EXISTS wiki_totals(
    path TEXT NOT NULL REFERENCES paths(id) ON DELETE CASCADE,
    kind TEXT NOT NULL,status TEXT NOT NULL,n INTEGER NOT NULL,
    PRIMARY KEY(path,kind,status)
) WITHOUT ROWID;
CREATE TRIGGER IF NOT EXISTS wiki_add AFTER INSERT ON wiki_cards BEGIN
    INSERT INTO wiki_totals VALUES(new.path,new.kind,new.status,1)
    ON CONFLICT(path,kind,status) DO UPDATE SET n=n+1;
END;
CREATE TRIGGER IF NOT EXISTS wiki_drop AFTER DELETE ON wiki_cards BEGIN
    UPDATE wiki_totals SET n=n-1 WHERE path=old.path AND kind=old.kind AND status=old.status;
    DELETE FROM wiki_totals WHERE path=old.path AND kind=old.kind AND status=old.status AND n<=0;
END;
CREATE TRIGGER IF NOT EXISTS wiki_attach AFTER INSERT ON topics BEGIN
    INSERT INTO wiki_cards(path,entry,first_wall,last_wall,seq,relevance,kind,status)
    SELECT new.path,e.id,min(s.wall),max(s.wall),e.seq,e.relevance,e.kind,e.status
    FROM entries e JOIN citations c ON c.entry=e.id JOIN sources s ON c.source=s.uid
    WHERE e.id=new.entry GROUP BY e.id;
END;
CREATE TRIGGER IF NOT EXISTS wiki_invalidate AFTER INSERT ON revisions WHEN new.replaced IS NOT NULL BEGIN
    DELETE FROM wiki_cards WHERE entry IN (SELECT entry FROM citations WHERE source=new.source AND revision<new.seq);
END;
