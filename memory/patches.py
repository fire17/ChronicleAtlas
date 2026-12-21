"""Guarded one-way import of a portable reader's human speaker decisions."""
from .core import key, ms, string

FIELDS = {"sessionId", "id", "baseRevision", "startedAt", "expectedSpeaker", "speaker", "decision"}


def checked_change(graph, change):
    if not isinstance(change, dict) or set(change) != FIELDS:
        raise ValueError("Unexpected speaker fields")
    sid = string(change["sessionId"], 128)
    external = string(change["id"], 256)
    uid = key("s_", [sid, external])
    row = graph.source(uid, full=True)
    speaker = string(change["speaker"], 128)
    if any(ord(c) < 32 or c in "\u202a\u202b\u202c\u202d\u202e" for c in speaker):
        raise ValueError("Invalid speaker")
    old = change["expectedSpeaker"]
    if old is not None:
        string(old, 128)
    if change["decision"] != ("correct" if speaker != old else "confirm"):
        raise ValueError("Decision does not match the change")
    head = graph.db.execute("""
        SELECT s.created,d.device,d.revision FROM sources s
        LEFT JOIN device_heads d ON d.source=s.uid WHERE s.uid=?""", (uid,)).fetchone()
    if head["device"] is not None:
        version, base = head["device"], head["revision"]
    else:
        version, base = ms(row["raw"].get("revision", 0)), head["created"]
        if row["actor"] == "import" and row["revision"] == base+1:
            base += 1
    if (ms(change["baseRevision"]) != version or ms(change["startedAt"]) != row["wall"] or
            row["revision"] != base or row["speaker"] != (old or "unknown") or
            row["external_id"] != external or row["session"] != sid):
        raise ValueError("Base snapshot no longer matches")
    return uid, base, speaker, change["decision"]


def apply_speakers(graph, document, *, apply=False):
    """Preflight the entire patch at one snapshot. One conflict rejects the batch."""
    if (not isinstance(document, dict) or set(document) != {"schema", "changes"} or
            document["schema"] != "atlas.speaker_patch.v1" or type(apply) is not bool):
        raise ValueError("Invalid speaker patch")
    changes = document["changes"]
    if not isinstance(changes, list) or not 1 <= len(changes) <= 4096:
        raise ValueError("Invalid patch size")
    # Preview is supported on an existing read-only graph.
    graph.db.execute("BEGIN IMMEDIATE" if apply else "BEGIN")
    try:
        prepared = [checked_change(graph, change) for change in changes]
        if len({row[0] for row in prepared}) != len(prepared):
            raise ValueError("Multiple changes to one source")
        corrected = sum(op == "correct" for _, _, _, op in prepared)
        if apply:
            for uid, base, speaker, op in prepared:
                graph.review(uid, actor="portable-speaker:"+op, base=base, speaker=speaker)
        result = dict(applied=apply, corrected=corrected, confirmed=len(prepared)-corrected,
                      known=graph.position())
        graph.db.execute("COMMIT")
        return result
    except BaseException:
        graph.db.rollback()
        raise
