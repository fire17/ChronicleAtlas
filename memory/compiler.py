"""Incremental local proposal compiler. No model, shell, network or tool execution."""
from contextlib import nullcontext
import re
from .core import MAX, KINDS, canonical, key, ms, string
from .word_evidence import has_table, read_frame

ROWS = 12
CHARACTERS = 2400


def _need(condition):
    if not condition:
        raise ValueError("Invalid, stale or incomplete compilation")


def _cursor(g, run):
    if has_table(g.db, "compile_progress"):
        previous=g.db.execute("SELECT revision,chars FROM compile_progress WHERE run=?", (run,)).fetchone()
        if previous:
            return tuple(previous)
    return (0,0)


def request(g, producer, *, through=MAX-1):
    """Get bounded input, sorted by observation. Read-only, even on a pre-compiler database."""
    _need(re.fullmatch(r"[A-Za-z0-9._-]{1,52}",string(producer,52)))
    run=key("r_",producer)
    with nullcontext() if g.db.in_transaction else read_frame(g.db):
        seq,used=_cursor(g,run)
        rows=g.db.execute("""
            SELECT r.seq, r.source, r.original_review, r.speaker, r.verified,
                   s.session,s.start_ms,s.end_ms,s.wall
            FROM revisions r JOIN sources s ON s.uid=r.source
            WHERE r.seq>=? AND r.seq<=?
              AND NOT EXISTS (SELECT 1 FROM revisions x WHERE x.source=r.source AND x.seq>r.seq)
            ORDER BY r.seq LIMIT ?""", (seq if used else seq+1,ms(through),ROWS))
        group=[]
        room=CHARACTERS
        counted=0
        for r in rows:
            if group and (group[0]["session"]!=r["session"] or
                          r["start_ms"]<group[-1]["start_ms"] or
                          abs(r["wall"]-group[-1]["wall"])>120000):
                break
            body=r["original_review"]
            start=used if r["seq"]==seq else 0
            _need(0<=start<=len(body))
            if group and len(body)-start>room:
                break
            text=body[start:start+room]
            room-=len(text)
            group.append(dict(row=len(group)+1,uid=r["source"],revision=r["seq"],
                session=r["session"],start_ms=r["start_ms"],end_ms=r["end_ms"],wall=r["wall"],
                speaker=r["speaker"],verified=bool(r["verified"]),text=text,offset=start))
            counted=start+len(text) if start+len(text)<len(body) else 0
            if room<=0:
                break
        if not group:
            return dict(items=[],ticket=None)
        cutoff=group[-1]["revision"]
        fingerprint=key("p_",[run,seq,used,group,counted])
        return dict(items=group,ticket=dict(producer=producer,through=cutoff,binding=fingerprint,partial=counted))


def _proposal(card,rows):
    _need(type(card) is dict and set(card)=={"kind","summary","topics","relevance","proof"})
    _need(card["kind"] in KINDS and type(card["relevance"]) in (float,int) and 0<=card["relevance"]<=1)
    string(card["summary"],600)
    topics=card["topics"]
    _need(type(topics) is list and 1<=len(topics)<=3)
    for path in topics:
        _need(type(path) is list and 1<=len(path)<=6)
        for part in path:
            string(part,64)
    proof=card["proof"]
    _need(type(proof) is list and 1<=len(proof)<=6)
    spans=[]
    for p in proof:
        _need(type(p) is dict and set(p) in ({"row","quote"},{"row","quote","at"}))
        number=p["row"]
        _need(type(number) is int and 1<=number<=len(rows))
        r=rows[number-1]
        text=r["text"]
        quote=string(p["quote"],400)
        offset=p.get("at")
        if "at" not in p:
            offset=text.find(quote)
            _need(offset>=0 and text.find(quote,offset+1)<0)
        _need(type(offset) is int and 0<=offset<len(text) and text.startswith(quote,offset))
        spans.append((r["uid"],r["revision"],r["offset"]+offset,len(quote)))
    _need(len(set(spans))==len(spans))
    return sorted(spans)


def submit(g, ticket, cards, *, empty=False):
    """Re-read every revision under the writer lock. Never insert verified or accepted content."""
    _need(type(ticket) is dict and set(ticket)=={"producer","through","binding","partial"})
    _need(type(cards) is list and len(cards)<=5 and type(empty) is bool and empty==(not cards))
    ms(ticket["partial"])
    producer=ticket["producer"]
    with g.atomic():
        page=request(g,producer,through=ticket["through"])
        _need(page["ticket"]==ticket)
        prepared=[_proposal(c,page["items"]) for c in cards]
        g.db.execute("""CREATE TABLE IF NOT EXISTS compile_progress (
            run TEXT PRIMARY KEY, revision INTEGER NOT NULL, chars INTEGER NOT NULL) WITHOUT ROWID""")
        g.db.execute("""CREATE TABLE IF NOT EXISTS proof_spans (
            entry TEXT NOT NULL, source TEXT NOT NULL, revision INTEGER NOT NULL,
            offset INTEGER NOT NULL, size INTEGER NOT NULL,
            FOREIGN KEY(entry,source) REFERENCES citations(entry,source) ON DELETE CASCADE,
            FOREIGN KEY(revision) REFERENCES revisions(seq) ON DELETE CASCADE,
            PRIMARY KEY(entry,source,revision,offset,size)) WITHOUT ROWID""")
        entries=[]
        for card,spans in zip(cards,prepared):
            # Bind the entry ID to exact excerpt coordinates as well as revision IDs.
            tag="compiler/"+producer+"/"+key("v_",spans)
            uid=g.propose(sorted({s[0] for s in spans}),kind=card["kind"],summary=card["summary"],
                          topics=card["topics"],producer=tag,relevance=card["relevance"])
            g.db.executemany("INSERT OR IGNORE INTO proof_spans VALUES(?,?,?,?,?)",[(uid,*r) for r in spans])
            entries.append(uid)
        _need(len(entries)==len(set(entries)))
        g.db.execute("INSERT OR REPLACE INTO compile_progress VALUES(?,?,?)",
                     (key("r_",producer),ticket["through"],ticket["partial"]))
        return dict(consumed=len(page["items"]),proposals=entries)


def proofs(g,uid):
    """Reconstruct immutable excerpts. Never quote a new revision in support of an old card."""
    with nullcontext() if g.db.in_transaction else read_frame(g.db):
        entry=g.entry(string(uid,128))
        answer=dict(uid=uid,stale=entry["stale"],type="evidence_spans",items=[])
        if not has_table(g.db,"proof_spans"):
            return answer
        spans=g.db.execute("""
            SELECT p.source,p.revision,p.offset,p.size FROM proof_spans p
            JOIN citations c ON c.entry=p.entry AND c.source=p.source AND c.revision=p.revision
            JOIN sources s ON s.uid=p.source WHERE p.entry=? ORDER BY s.wall,p.offset LIMIT 7""",(uid,))
        for source,revision,offset,size in spans:
            row=g.source(source,known=revision)
            _need(row["revision"]==revision and 1<=size<=400 and 0<=offset<=len(row["text"])-size)
            answer["items"].append(dict(source=source,revision=revision,offset=offset,
                quote=row["text"][offset:offset+size],speaker=row["speaker"],type=row["type"],
                start_ms=row["start_ms"],end_ms=row["end_ms"],time_scope="source",
                verified=row["verified"]))
        _need(len(answer["items"])<=6)
        return answer
