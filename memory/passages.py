"""Private text embeddings tied to the exact source revisions used by a local encoder."""
import heapq
import math
import operator
from array import array
from contextlib import nullcontext
from .core import MAX, ms, string
from .word_evidence import read_frame, has_table

PAGE=4096


def install(db):
    if has_table(db,"passages"):
        return
    db.execute("""CREATE TABLE passages(
        pid INTEGER PRIMARY KEY AUTOINCREMENT, model TEXT NOT NULL, session TEXT NOT NULL,
        wall INTEGER NOT NULL, until INTEGER NOT NULL, start_ms INTEGER NOT NULL, end_ms INTEGER NOT NULL,
        vector BLOB NOT NULL, norm REAL NOT NULL)""")
    db.execute("CREATE INDEX passage_time ON passages(model,wall,pid)")
    db.execute("CREATE INDEX passage_session ON passages(model,session,wall,pid)")
    db.execute("""CREATE TABLE passage_sources(
        model TEXT NOT NULL, source TEXT REFERENCES sources(uid) ON DELETE CASCADE,
        revision INTEGER NOT NULL REFERENCES revisions(seq) ON DELETE CASCADE,
        pid INTEGER NOT NULL REFERENCES passages(pid) ON DELETE CASCADE,
        ordinal INTEGER NOT NULL, PRIMARY KEY(source,model), UNIQUE(pid,ordinal)) WITHOUT ROWID""")
    db.execute("""CREATE TRIGGER passage_revised AFTER INSERT ON revisions WHEN new.replaced IS NOT NULL BEGIN
        DELETE FROM passages WHERE pid IN (SELECT pid FROM passage_sources WHERE source=new.source);
    END""")
    db.execute("""CREATE TRIGGER passage_erased BEFORE DELETE ON sources BEGIN
        DELETE FROM passages WHERE pid IN (SELECT pid FROM passage_sources WHERE source=old.uid);
    END""")


def quantize(vector):
    if not isinstance(vector,(list,tuple)) or not 32<=len(vector)<=2048:
        raise ValueError("Expected a dense text embedding of 32 to 2048 numbers")
    if any(type(x) not in (int,float) or not math.isfinite(x) for x in vector):
        raise ValueError("Invalid component")
    span=max(map(abs,vector))
    if not span:
        raise ValueError("Zero vector")
    data=array("b",(round((x/span)*127) for x in vector))
    return data.tobytes(), math.sqrt(sum(x*x for x in data))


def references(db,pid):
    return [dict(r) for r in db.execute("""SELECT source AS uid,revision FROM passage_sources
                                         WHERE pid=? ORDER BY ordinal""",(pid,))]


def put(g,*,model,sources,vector):
    """Index up to twelve current excerpts, in one session. Repeating the exact input is safe."""
    model=string(model,128)
    data,norm=quantize(vector)
    if not isinstance(sources,list) or not 1<=len(sources)<=12:
        raise ValueError("Use 1..12 sources")
    with g.atomic():
        db=g.db
        install(db)
        dims=db.execute("SELECT length(vector) FROM passages WHERE model=? LIMIT 1",(model,)).fetchone()
        if dims and dims[0]!=len(data):
            raise ValueError("Encoder dimensions changed")
        rows=[]
        seen=set()
        for ref in sources:
            if not isinstance(ref,dict) or ref.keys()!={"uid","revision"}:
                raise ValueError("Expected source and revision")
            uid=string(ref["uid"],128)
            row=db.execute("""SELECT session,wall,start_ms,end_ms,created,
                         (SELECT max(seq) FROM revisions WHERE source=uid) AS revision
                         FROM sources WHERE uid=?""",(uid,)).fetchone()
            if not row or uid in seen or row["revision"]!=ms(ref["revision"]):
                raise ValueError("Missing, repeated or outdated source")
            if rows:
                prior=rows[-1]
                if (row["session"]!=prior["session"] or
                    (row["start_ms"],row["created"])<=(prior["start_ms"],prior["created"]) or
                    not prior["wall"]<=row["wall"]<=prior["wall"]+prior["end_ms"]-prior["start_ms"]+120000):
                    raise ValueError("Use a chronological group with no large clock gaps")
            rows.append(row)
            seen.add(uid)
        existing=db.execute("SELECT pid FROM passage_sources WHERE model=? AND source IN ("+
                            ",".join("?" for _ in seen)+") LIMIT 1",(model,*seen)).fetchone()
        if existing:
            pid=existing[0]
            if references(db,pid)!=sources or db.execute(
                    "SELECT vector FROM passages WHERE pid=?",(pid,)).fetchone()[0]!=data:
                raise ValueError("An excerpt is already indexed under this policy")
            return {"id":pid,"created":False}
        first=rows[0]
        until=ms(max(r["wall"]+r["end_ms"]-r["start_ms"] for r in rows))
        pid=db.execute("""INSERT INTO passages(model,session,wall,until,start_ms,end_ms,vector,norm)
                   VALUES(?,?,?,?,?,?,?,?)""",(model,first["session"],first["wall"],until,
                   first["start_ms"],max(r["end_ms"] for r in rows),data,norm)).lastrowid
        db.executemany("INSERT INTO passage_sources VALUES(?,?,?,?,?)",
                       ((model,r["uid"],r["revision"],pid,i) for i,r in enumerate(sources)))
        return {"id":pid,"created":True}



def related(g,*,uid,model="",session="",start=0,end=MAX,limit=6,gap_ms=30000,after=None):
    """Exact, bounded cosine search. Each page ranks at most PAGE entries in event order."""
    uid=string(uid,128)
    model=string(model,128,blank=True)
    session=string(session,128,blank=True)
    if type(end) is not int or not ms(start)<end<=MAX or ms(gap_ms)>86_400_000:
        raise ValueError("Invalid time window")
    limit=min(12,max(ms(limit),1))
    db=g.db
    with nullcontext() if db.in_transaction else read_frame(db):
        g.source(uid)
        empty=dict(indexed=False,items=[],cursor=None)
        if not has_table(db,"passages"):
            return empty
        candidates=db.execute("""SELECT p.* FROM passage_sources r JOIN passages p USING(pid)
               WHERE r.source=? AND (?='' OR r.model=?) LIMIT 2""",(uid,model,model)).fetchall()
        if not candidates:
            return empty
        if len(candidates)>1:
            raise ValueError("Select one encoder policy")
        seed=candidates[0]
        model=seed["model"]
        mark=db.execute("SELECT MAX(pid) FROM passages").fetchone()[0]
        known=g.position()
        last_wall,last_id=start,0
        if after is not None:
            if not isinstance(after,list) or len(after)!=4 or list(map(ms,after[2:]))!=[known,mark]:
                raise ValueError("Restart search after an index change")
            last_wall,last_id=map(ms,after[:2])
            if not start<=last_wall<end:
                raise ValueError("Keep the original interval")
        sql="""SELECT * FROM passages WHERE model=? AND (wall,pid)>(?,?) AND wall<?"""
        args=[model,last_wall,last_id,end]
        if session:
            sql+=" AND session=?"
            args.append(session)
        sql+=" ORDER BY wall,pid LIMIT ?"
        args.append(PAGE+1)
        signal=memoryview(seed["vector"]).cast("b")
        winners=[]
        cursor=None
        scanned=scored=0
        for row in db.execute(sql,args):
            if scanned==PAGE:
                cursor=[last_wall,last_id,known,mark]
                break
            scanned+=1
            last_wall,last_id=row["wall"],row["pid"]
            if row["until"]>end or row["pid"]==seed["pid"]:
                continue
            if row["session"]==seed["session"] and not (
                row["start_ms"]>=seed["end_ms"]+gap_ms or row["end_ms"]+gap_ms<=seed["start_ms"]):
                continue
            other=memoryview(row["vector"]).cast("b")
            if len(signal)!=len(other):
                raise ValueError("Invalid index dimensions")
            score=sum(map(operator.mul,signal,other))/(seed["norm"]*row["norm"])
            scored+=1
            item=(score,-row["pid"],row)
            if len(winners)<limit:
                heapq.heappush(winners,item)
            else:
                heapq.heappushpop(winners,item)
        def pointer(r):
            return dict(id=r["pid"],session=r["session"],wall=r["wall"],start_ms=r["start_ms"],
                        end_ms=r["end_ms"],sources=references(db,r["pid"]))
        return dict(indexed=True,model=model,seed=pointer(seed),known=known,scanned=scanned,scored=scored,
                    cursor=cursor,items=[dict(pointer(r),cosine=round(score,7))
                                          for score,_,r in sorted(winners,reverse=True)])
