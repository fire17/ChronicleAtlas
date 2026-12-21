"""Current-state ranked retrieval with explicit source and interpretation lanes."""
from contextlib import nullcontext
import re
import unicodedata

from .core import MAX,canonical,ms,string
from .word_evidence import read_frame,has_table

# Matching is only a navigation aid. Never apply these transformations to returned evidence.
def terms(text):
    tokens=re.findall(r"[^\W_]+",unicodedata.normalize("NFKC",string(text,512)).casefold())
    tokens=list(dict.fromkeys(t[:48] for t in tokens if t))[:16]
    if not tokens:
        raise ValueError("Use letters or digits")
    fields=[]
    for term in tokens:
        field='"'+term+'"'
        if len(term)>3 and not term.isnumeric():
            field+="*"
        fields.append(field)
        # A narrowly bounded list of additional forms for attached conjunctions and articles.
        if len(term)>=3 and re.fullmatch(r"[א-ת]+",term):
            fields.extend('"'+p+term+'"*' for p in "הבלמוש")
            if term[0] in "הבלמוש" and len(term)>=5:
                fields.append('"'+term[1:]+'"*')
        if len(term)>=3 and re.fullmatch(r"[ء-ي]+",term):
            if term.startswith("ال") and len(term)>=5:
                fields.append('"'+term[2:]+'"*')
            else:
                fields.append('"ال'+term+'"*')
    return " OR ".join(dict.fromkeys(fields))


def install(g):
    """Build the small interpretation index once, including older graphs. No raw text copy."""
    if has_table(g.db,"recall_ready"):
        return
    with g.atomic():
        if has_table(g.db,"recall_ready"):
            return
        g.db.execute("""CREATE VIRTUAL TABLE recall_entries USING fts5(summary,project,topics,
                       prefix='2 3',tokenize='unicode61 remove_diacritics 2')""")
        g.db.execute("""INSERT INTO recall_entries(rowid,summary,project,topics)
            SELECT e.seq,e.summary,e.project,coalesce((SELECT group_concat(p.label,' ')
                FROM topics t JOIN paths p ON p.id=t.path WHERE t.entry=e.id),'')
            FROM entries e""")
        g.db.execute("""CREATE TRIGGER recall_erased AFTER DELETE ON entries BEGIN
            DELETE FROM recall_entries WHERE rowid=old.seq;
        END""")
        g.db.execute("CREATE TABLE recall_ready(version INTEGER PRIMARY KEY)")
        g.db.execute("INSERT INTO recall_ready VALUES(1)")


def index(g,seq,uid):
    g.db.execute("""INSERT INTO recall_entries(rowid,summary,project,topics)
        SELECT e.seq,e.summary,e.project,coalesce((SELECT group_concat(p.label,' ')
          FROM topics t JOIN paths p ON p.id=t.path WHERE t.entry=e.id),'')
        FROM entries e WHERE e.seq=? AND e.id=?""",(seq,uid))


def shrink(item):
    # Text that is too large is reached through an explicit pointer, never silently excerpted.
    if item["type"]=="interpretation":
        item.pop("summary")
        item["expand_entry"]=True
    else:
        item.pop("text")
        item["expand_source"]=True
    return item


def current(g,*,query,scope="evidence",start=0,end=MAX,session="",limit=10,budget=12000,known=None):
    """Top windows or current matching cards, ordered by lexical relevance within the requested scope."""
    if scope not in ("evidence","cards") or not 0<=ms(start)<end<=MAX:
        raise ValueError("Invalid scope or clock interval")
    limit=max(1,min(32,limit))
    budget=max(2048,min(48000,budget))
    with nullcontext() if g.db.in_transaction else read_frame(g.db):
        seq=g.position()
        if known is not None and ms(known)!=seq:
            raise ValueError("Index has advanced")
        args=dict(match=terms(query),start=start,end=end,cap=limit+1)
        filters=["s.wall>=:start","s.wall<:end"]
        if session:
            filters.append("s.session=:session")
            args["session"]=string(session,128)
        clock=" AND ".join(filters)
        if scope=="cards":
            if not has_table(g.db,"recall_ready"):
                raise ValueError("Open this graph with the writer first")
            sql="""SELECT e.id,e.kind,e.status,e.summary,e.project,e.perspective,e.producer,
                   EXISTS(SELECT 1 FROM links l WHERE l.dst=e.id AND l.rel='supersedes') AS has_successor,
                   (SELECT count(*) FROM citations c WHERE c.entry=e.id) AS citations
                   FROM recall_entries JOIN entries e ON e.seq=recall_entries.rowid
                   WHERE recall_entries MATCH :match
                   AND NOT EXISTS(SELECT 1 FROM citations c JOIN revisions r ON r.source=c.source
                                  WHERE c.entry=e.id AND r.seq>c.revision)
                   AND EXISTS(SELECT 1 FROM citations c JOIN sources s ON s.uid=c.source
                              WHERE c.entry=e.id AND """+clock+""")
                   ORDER BY rank LIMIT :cap"""
            rows=g.db.execute(sql,args)
        else:
            args["cap"]=min(640,max(128,limit*24))
            sql="""SELECT s.uid,s.session,s.wall,s.start_ms,s.end_ms,r.seq AS revision,r.speaker,
                     r.verified,r.actor,r.original_review AS text,rank AS relevance
                   FROM search JOIN revisions r ON r.seq=search.rowid JOIN sources s ON s.uid=r.source
                   WHERE search MATCH :match AND """+clock+"""
                   AND NOT EXISTS(SELECT 1 FROM revisions z WHERE z.source=s.uid AND z.seq>r.seq)
                   ORDER BY rank LIMIT :cap"""
            rows=distinct(g.db.execute(sql,args))
        result=dict(scope=scope,known=seq,matching="lexical",items=[],limited=False)
        left=budget-len(canonical(result).encode())-12
        for row in rows:
            if len(result["items"])>=limit:
                result["limited"]=True
                break
            item=dict(row)
            if scope=="cards":
                item["type"]="interpretation"
                item["has_successor"]=bool(item["has_successor"])
            else:
                item["verified"]=bool(item["verified"])
                item["type"]="verified_transcript" if item["verified"] else (
                    "machine_transcript" if item["actor"]=="capture" else "unverified_edit")
                item.pop("relevance")
            size=len(canonical(item).encode())+2
            if size>left:
                shrink(item)
                size=len(canonical(item).encode())+2
            if size>left:
                result["limited"]=True
                break
            result["items"].append(item)
            left-=size
        return result


def distinct(rows):
    """Suppress repeated hits from the same moment. Representative text is always one actual source."""
    selected=[]
    for row in rows:
        if any(previous["session"]==row["session"] and abs(previous["wall"]-row["wall"])<12000
               for previous in selected):
            continue
        selected.append(row)
        yield row
