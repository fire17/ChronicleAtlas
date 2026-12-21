"""Incremental interchange. Every document is evidence, never a tool invocation."""
import hashlib
import json
from .core import KINDS, canonical, ms, string


def imported_proposal(graph, uid, row):
    """Index optional labels without granting imported content approval or verification."""
    if row.get("decision") == "rejected" or row.get("classification","").endswith(":prior-text"):
        return None
    topics = row.get("topics")
    if not topics:
        return None
    if not isinstance(topics, list) or not isinstance(topics[0], list):
        raise ValueError("Expected nested topic paths")
    kind = row.get("kind","note")
    if kind == "asr":
        kind = "note"
    if kind not in KINDS:
        raise ValueError("Unexpected interpretation kind")
    # A topic heading is navigational metadata. Never manufacture a quotation from it.
    supplied = row.get("summary")
    title = supplied or " › ".join(string(x,100) for x in topics[0])
    return graph.propose([uid],kind=kind,summary=title,topics=topics,
        project=row.get("project") or None,relevance=row.get("relevance",0.5),
        producer="import:summary" if supplied else "import:topic-heading")


def device_row(graph, row, *, epoch=None):
    """Allow an explicit, forward-only synchronization of phone review snapshots."""
    from .core import key
    sid=string(row.get("sessionId"),128)
    if row.get("session",sid)!=sid:
        raise ValueError("Session mismatch")
    external=string(row["id"],256)
    uid=key("s_",[sid,external])
    db=graph.db
    device_revision=ms(row.get("revision",0))
    digest=hashlib.sha256(canonical(row).encode()).hexdigest()
    checkpoint=db.execute("SELECT device,revision,digest FROM device_heads WHERE source=?",(uid,)).fetchone()
    if checkpoint is None:
        # Never take ownership of records written by a different importer.
        graph.ingest(row,epoch=epoch)
        current=graph.source(uid)
        if current["actor"] not in ("capture","import"):
            raise ValueError("A local review already exists")
    else:
        old,base,prior_digest=checkpoint
        if device_revision==old and prior_digest==digest:
            return uid,False
        if device_revision<=old:
            raise ValueError("Older or conflicting device revision")
        record=graph.source(uid)
        if (record["revision"]!=base or record["original"]!=row.get("originalText",row["text"])
            or record["original_speaker"]!=row.get("originalSpeaker",row.get("speaker") or "unknown")
            or record["start_ms"]!=ms(row["start_ms"]) or record["end_ms"]!=ms(row["end_ms"])
            or record["wall"]!=ms(row["startedAt"])):
            raise ValueError("Resolve local changes or source mismatch before importing")
        from .turns import device
        graph.review(uid,actor="device-import",base=base,text=row["text"],speaker_turns=device(row),
                     speaker=row.get("speaker") or "unknown",verified=False)
        current=graph.source(uid)
    db.execute("INSERT OR REPLACE INTO device_heads VALUES(?,?,?,?)",
               (uid,device_revision,current["revision"],digest))
    return uid,True


def ingest_stream(graph, stream, *, epoch=None, labels=True, sync_device=False, batch=128):
    """Ingest UTF-8 binary JSONL in bounded atomic batches. Resume by replaying the same file."""
    if not 1<=batch<=512:
        raise ValueError("Batch size must be 1..512")
    lines=0
    rows=0
    before=graph.position()
    complete=False
    while not complete:
        with graph.atomic():
            for _ in range(batch):
                data=stream.readline(512001)
                if not data:
                    complete=True
                    break
                lines+=1
                if len(data)>512000:
                    raise ValueError(f"Line {lines} exceeds 512000 bytes")
                if not data.strip():
                    continue
                try:
                    row=json.loads(data.decode("utf-8-sig"))
                    if not isinstance(row,dict):
                        raise ValueError()
                    if sync_device:
                        uid,apply=device_row(graph,row,epoch=epoch)
                    else:
                        uid=graph.ingest(row,epoch=epoch)
                        # An old export must never silently reattach a proposal to a later review.
                        apply=graph.source(uid)["actor"] in ("capture","import")
                    if labels and apply:
                        imported_proposal(graph,uid,row)
                except (KeyError,ValueError,TypeError,AttributeError,RecursionError,OverflowError) as exc:
                    raise ValueError(f"Invalid or conflicting input at line {lines}. Check times, schema and revisions.") from exc
                rows+=1
    return dict(rows=rows,before=before,known=graph.position())
