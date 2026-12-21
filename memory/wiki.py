"""Incremental, citation-bound topic pages. Never promote a proposal implicitly."""
from .core import MAX, KINDS, canonical, key, ms, normalized


def initialize(graph):
    """Populate existing databases once. New evidence updates pointers in the same write."""
    with graph.atomic():
        if graph.db.execute("PRAGMA user_version").fetchone()[0] == 2:
            return
        graph.db.execute("""
          INSERT OR IGNORE INTO wiki_cards(path,entry,first_wall,last_wall,seq,relevance,kind,status)
          SELECT t.path,e.id,min(s.wall),max(s.wall),e.seq,e.relevance,e.kind,e.status
          FROM entries e JOIN topics t ON t.entry=e.id JOIN citations c ON c.entry=e.id
            JOIN sources s ON c.source=s.uid
          WHERE NOT EXISTS (
            SELECT 1 FROM citations k JOIN revisions r ON r.source=k.source
            WHERE k.entry=e.id AND r.seq>k.revision
          ) GROUP BY e.id,t.path""")
        graph.db.execute("PRAGMA user_version=2")


def page(graph, *, topic, order="latest", kind="", start=0, end=MAX,
         limit=12, after=None, known=None, budget=18000):
    """One topic and descendants. A cursor is valid until the next graph write."""
    if order not in {"latest","priority"} or (kind and kind not in KINDS):
        raise ValueError("Unsupported wiki filter")
    if not 0 <= start < end <= MAX:
        raise ValueError("Invalid time window")
    limit = max(1,min(50,limit))
    path = key("t_",normalized(topic))
    db = graph.db
    if db.execute("PRAGMA user_version").fetchone()[0] != 2:
        raise ValueError("Open the database with the writer once to update topic pages")
    nested = db.in_transaction
    if not nested:
        db.execute("BEGIN")
    try:
        position = graph.position()
        if (known is not None and known != position) or (after is not None and known is None):
            raise ValueError("Topic index changed. Restart paging or use browse for historical snapshots")
        if db.execute("SELECT 1 FROM paths WHERE id=?", (path,)).fetchone() is None:
            raise KeyError("No such page")
        counts = {}
        for tag,status,n in db.execute("SELECT kind,status,n FROM wiki_totals WHERE path=?", (path,)):
            counts.setdefault(tag,{})[status]=n
        query = ["w.path=:path","w.last_wall>=:start","w.last_wall<:end"]
        args = dict(path=path,start=start,end=end,limit=limit+1)
        sort = "w.last_wall DESC,w.seq DESC"
        if kind:
            args["kind"] = kind
            query.append("w.kind=:kind")
        # With a full clock range SQLite otherwise prefers the date index and
        # sorts the entire topic to answer a small top-k request.
        access = ""
        if order == "priority":
            if start==0 and end==MAX:
                access = " INDEXED BY wiki_rank"
            sort="w.relevance DESC,"+sort
        if after is not None:
            score,wall,seq=after
            if type(score) not in (int,float) or not 0<=score<=1:
                raise ValueError("Invalid cursor")
            args.update(score=score,wall=ms(wall),seq=ms(seq))
            query.append("(w.relevance,w.last_wall,w.seq)<(:score,:wall,:seq)" if order=="priority"
                         else "(w.last_wall,w.seq)<(:wall,:seq)")
        sql = f"""SELECT w.entry AS id,w.first_wall,w.last_wall,w.seq,w.relevance,w.kind,w.status,
                     e.project,e.summary,e.producer,e.perspective,
                     (SELECT count(*) FROM citations c WHERE c.entry=e.id) AS sources,
                     EXISTS(SELECT 1 FROM links l WHERE l.dst=e.id AND l.rel='supersedes') AS has_successor
                 FROM wiki_cards w{access} JOIN entries e ON e.id=w.entry WHERE """
        rows = db.execute(sql+" AND ".join(query)+" ORDER BY "+sort+" LIMIT :limit",args)
        result = dict(type="topic_page",path=path,known=position,order=order,
                      counts_all_dates=counts,items=[],cursor=None)
        left = min(48000,max(2048,budget))-len(canonical(result).encode())-100
        for record in rows:
            item = dict(record)
            item["has_successor"] = bool(item["has_successor"])
            item["summary_truncated"] = len(item["summary"])>450
            item["summary"] = item["summary"][:450]
            size = len(canonical(item).encode())+2
            if len(result["items"])>=limit or (result["items"] and size>left):
                last=result["items"][-1]
                result["cursor"]=[last[k] for k in ("relevance","last_wall","seq")]
                break
            if size>left:
                item={k:item[k] for k in ("id","seq","kind","status","last_wall","relevance")}
                item["expand_entry"]=True
                size=len(canonical(item).encode())+2
            result["items"].append(item)
            left-=size
        return result
    finally:
        if not nested:
            db.rollback()
