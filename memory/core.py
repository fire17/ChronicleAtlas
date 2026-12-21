"""Local evidence and time-aware claim graph. No network, external database or model required."""
from __future__ import annotations

import hashlib
import json
import os
import re
import sqlite3
import time
import unicodedata
from contextlib import contextmanager
from datetime import date, datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

MAX = (1 << 63) - 1
KINDS = ("note", "vision", "idea", "action", "question", "decision", "belief", "observation")
LINKS = ("supports", "disputes", "related", "branch", "supersedes", "implements")


def canonical(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, allow_nan=False, separators=(",", ":"))


def key(prefix, value):
    return prefix + hashlib.sha256(canonical(value).encode()).hexdigest()[:32]


def string(value, n=256, blank=False):
    if not isinstance(value, str) or len(value) > n or "\x00" in value or not (blank or value.strip()):
        raise ValueError("Invalid or oversized text field")
    return value


def ms(value):
    if type(value) is not int or not 0 <= value < MAX:
        raise ValueError("Expected non-negative integer milliseconds")
    return value


def local_day(iso_day, zone):
    d = date.fromisoformat(iso_day)
    tz = ZoneInfo(zone)
    return tuple(int(datetime.combine(day, datetime.min.time(), tz).timestamp() * 1000)
                 for day in [d, d + timedelta(days=1)])


def normalized(parts):
    if not isinstance(parts, (list, tuple)) or not 1 <= len(parts) <= 12:
        raise ValueError("Topic path requires 1..12 labels")
    return [unicodedata.normalize("NFC", string(p, 100).strip()).casefold() for p in parts]


class Atlas:
    """An append-only evidence chain until the explicit, destructive forget operation."""

    def __init__(self, path=":memory:", *, clock=None):
        if str(path) != ":memory:":
            # The DB contains private text. Leave its directory to the caller.
            fd = os.open(path, os.O_CREAT | os.O_RDWR | getattr(os, "O_NOFOLLOW", 0), 0o600)
            os.close(fd)
        self.db = sqlite3.connect(path, isolation_level=None, timeout=10)
        self.db.row_factory = sqlite3.Row
        self.clock = clock or (lambda: time.time_ns() // 1_000_000)
        version = self.db.execute("PRAGMA user_version").fetchone()[0]
        if version not in (0, 1, 2):
            raise ValueError("Unsupported database version")
        self.db.executescript(Path(__file__).with_name("schema.sql").read_text("utf8"))

        if version != 2:
            from .wiki import initialize
            initialize(self)
        from .recall import install
        install(self)

    def close(self):
        self.db.close()

    @contextmanager
    def atomic(self):
        if self.db.in_transaction:
            with self._nested():
                yield
            return
        self.db.execute("BEGIN IMMEDIATE")
        try:
            yield
            self.db.execute("COMMIT")
        except BaseException:
            self.db.rollback()
            raise

    @contextmanager
    def _nested(self):
        self.db.execute("SAVEPOINT row_write")
        try:
            yield
        except BaseException:
            self.db.execute("ROLLBACK TO row_write")
            raise
        finally:
            self.db.execute("RELEASE row_write")

    def _event(self, op, uid, session=None):
        return self.db.execute(
            "INSERT INTO changes(observed,op,entity,session) VALUES(?,?,?,?)",
            (ms(self.clock()), op, uid, session)).lastrowid

    def position(self, known_at=MAX):
        return self.db.execute("SELECT coalesce(max(seq),0) FROM changes WHERE observed<=?", (known_at,)).fetchone()[0]

    def changes(self, since=0, limit=50):
        rows = self.db.execute("SELECT * FROM changes WHERE seq>? ORDER BY seq LIMIT ?",
                               (ms(since), max(1, min(limit, 200)) + 1)).fetchall()
        more = len(rows) > max(1, min(limit, 200))
        items = [dict(r) for r in (rows[:-1] if more else rows)]
        return dict(items=items, cursor=items[-1]["seq"] if items else since, more=more)

    def ingest(self, row, *, epoch=None):
        """Idempotent by session and external ID. Never silently replace source text on re-delivery."""
        sid = string(row.get("session") or row.get("sessionId"), 128)
        if not re.fullmatch(r"[\w.-]+", sid):
            raise ValueError("Use a stable session ID")
        external = string(row["id"], 256)
        a, b = ms(row["start_ms"]), ms(row["end_ms"])
        if b <= a:
            raise ValueError("End must follow start")
        wall = row.get("wall_start_ms", row.get("startedAt"))
        if wall is None:
            if epoch is None:
                raise ValueError("No capture time. Provide session epoch explicitly.")
            wall = ms(epoch) + a
        ms(wall)
        uid = key("s_", [sid, external])
        speaker = string(row.get("originalSpeaker", row.get("speaker") or "unknown"), 128)
        body = string(row.get("originalText", row["text"]), 32768, blank=True)
        data = canonical(row)
        if len(data.encode()) > 512_000:
            raise ValueError("Split this source into smaller evidence spans")
        with self.atomic():
            if self.db.execute("SELECT 1 FROM tombstones WHERE session=?", (key("x_", sid),)).fetchone():
                raise ValueError("This session has been erased. Replay refused.")
            prior = self.db.execute("SELECT payload,wall FROM sources WHERE uid=?", (uid,)).fetchone()
            if prior:
                if prior["payload"] != data or prior["wall"] != wall:
                    raise ValueError("Source collision. Use an explicit revision or another external ID.")
                return uid
            seq = self._event("ingest", uid, sid)
            self.db.execute("INSERT INTO sources VALUES(?,?,?,?,?,?,?,?,?,?)",
                            (uid, sid, external, a, b, wall, speaker, body, data, seq))
            self.db.execute("INSERT INTO revisions VALUES(?,?,?,?,?,?,?)",
                            (seq, uid, body, "capture", 0, speaker, None))
            self.db.execute("INSERT INTO search(rowid,content,uid) VALUES(?,?,?)", (seq, body, uid))
            # Device edits are carried as attributed imports. An incoming file cannot verify itself.
            from .turns import device
            turns=device(row)
            if body != row["text"] or speaker != (row.get("speaker") or "unknown") or turns:
                self.review(uid, actor="import", text=row["text"], speaker=row.get("speaker") or "unknown",
                            speaker_turns=turns,base=seq)
        return uid

    def source(self, uid, *, known=MAX, full=False):
        row = self.db.execute("""
        SELECT s.uid,s.session,s.external_id,s.start_ms,s.end_ms,s.wall,s.original,s.speaker AS original_speaker,
               r.seq AS revision,r.original_review AS text,r.verified,r.actor,r.speaker
        FROM sources s JOIN revisions r ON r.source=s.uid
        WHERE s.uid=? AND r.seq<=? ORDER BY r.seq DESC LIMIT 1""", (uid, known)).fetchone()
        if not row:
            raise KeyError("No source at this time")
        result = dict(row)
        result["verified"] = bool(result["verified"])
        result["type"] = "verified_transcript" if result["verified"] else (
            "machine_transcript" if result["actor"] == "capture" else "unverified_edit")
        if full:
            result["raw"] = json.loads(self.db.execute("SELECT payload FROM sources WHERE uid=?", (uid,)).fetchone()[0])
        return result

    def history(self, uid, *, before=MAX, limit=25):
        return [dict(r) for r in self.db.execute("""SELECT r.*,c.observed FROM revisions r
        JOIN changes c USING(seq) WHERE source=? AND seq<? ORDER BY seq DESC LIMIT ?""",
            (uid, before, min(max(limit, 1), 100)))]

    def review(self, uid, *, actor, base, text=None, speaker=None, verified=False,speaker_turns=None):
        with self.atomic():
            current = self.source(uid)
            if type(base) is not int or current["revision"] != base:
                raise ValueError("Stale edit. Read the source and reconcile.")
            if type(verified) is not bool:
                raise ValueError("Verification must be explicit")
            body = current["text"] if text is None else string(text, 32768)
            voice = current["speaker"] if speaker is None else string(speaker, 128)
            from .turns import labels,record
            if speaker_turns is None:
                speaker_turns=labels(self.db,base)
                if speaker_turns and (body!=current["text"] or voice!=current["speaker"]):
                    raise ValueError("Replace or explicitly clear existing speaker turns")
            elif speaker_turns and speaker is None:
                voice="unknown"
            seq = self._event("review", uid, current["session"])
            self.db.execute("INSERT INTO revisions VALUES(?,?,?,?,?,?,?)",
                            (seq, uid, body, string(actor, 128), verified, voice, base))
            record(self.db,seq,body,voice,speaker_turns)
            self.db.execute("INSERT INTO search(rowid,content,uid) VALUES(?,?,?)", (seq, body, uid))
            self.db.execute("""INSERT OR REPLACE INTO dirty SELECT DISTINCT t.path,?
                  FROM topics t JOIN citations c ON c.entry=t.entry WHERE c.source=?""", (seq, uid))
            return seq

    def _path(self, entry, parts, seq):
        labels = normalized(parts)
        parent = None
        for n, display in enumerate(parts, 1):
            path_id = key("t_", labels[:n])
            self.db.execute("INSERT OR IGNORE INTO paths VALUES(?,?,?,?)",
                            (path_id, display.strip(), parent, canonical(labels[:n])))
            self.db.execute("""INSERT INTO topics VALUES(?,?,?)
            ON CONFLICT(path,entry) DO UPDATE SET leaf=max(leaf,excluded.leaf)""",
                            (entry, path_id, n == len(parts)))
            self.db.execute("INSERT OR REPLACE INTO dirty VALUES(?,?)", (path_id, seq))
            parent = path_id

    def propose(self, supports, *, kind, summary, topics, producer, project=None,
                relevance=0.5, valid_from=None, valid_to=None, accepted=False, perspective=None, links=()):
        """Citations bind to a concrete revision. A later edit forces fresh review."""
        if not isinstance(supports, (list, tuple)) or not 1 <= len(supports) <= 24:
            raise ValueError("Citations required")
        if not isinstance(topics, (list, tuple)) or not 1 <= len(topics) <= 12:
            raise ValueError("At least one path required")
        if kind not in KINDS or type(relevance) not in (int, float) or not 0 <= relevance <= 1:
            raise ValueError("Invalid kind or relevance")
        if type(accepted) is not bool or len(links) > 24:
            raise ValueError("Invalid decision or edge count")
        if project is not None:
            project = string(project, 128)
        with self.atomic():
            citations = [self.source(uid) for uid in sorted(set(supports))]
            owners = {s["session"] + "/" + s["speaker"] for s in citations}
            if perspective is None:
                perspective = next(iter(owners)) if len(owners) == 1 else "multiple"
            if perspective not in owners and perspective != "multiple":
                raise ValueError("Perspective must be in the source record")
            start = ms(valid_from) if valid_from is not None else max(r["wall"] for r in citations)
            if valid_to is not None and ms(valid_to) <= start:
                raise ValueError("Invalid interval")
            fields = (kind, string(summary, 4096), string(producer, 128), perspective, project,
                      float(relevance), start, valid_to, "accepted" if accepted else "proposal")
            refs = [(c["uid"], c["revision"]) for c in citations]
            edges = sorted(set(tuple(p) for p in links))
            uid = key("e_", [fields, refs, sorted(normalized(p) for p in topics), edges])
            if self.db.execute("SELECT 1 FROM entries WHERE id=?", (uid,)).fetchone():
                return uid
            seq = self._event("derive", uid)
            self.db.execute("INSERT INTO entries VALUES(?,?,?,?,?,?,?,?,?,?,?)", (uid, seq, *fields))
            self.db.executemany("INSERT INTO citations VALUES(?,?,?)", [(uid, *ref) for ref in refs])
            for path in topics:
                self._path(uid, path, seq)
            from .recall import index
            index(self,seq,uid)
            for relation, dst in edges:
                target = self.db.execute("SELECT * FROM entries WHERE id=?", (dst,)).fetchone()
                if not target or relation not in LINKS:
                    raise ValueError("Unsupported relation or target")
                if relation == "supersedes":
                    if (not accepted or perspective == "multiple" or target["perspective"] != perspective
                            or target["project"] != project or target["kind"] != kind or start < target["valid_from"]):
                        raise ValueError("A revision requires confirmation, same perspective, scope and later valid time")
                self.db.execute("INSERT INTO links VALUES(?,?,?,?)", (uid, relation, dst, seq))
                self.db.execute("INSERT OR REPLACE INTO dirty SELECT path,? FROM topics WHERE entry=?", (seq,dst))
            return uid


    def search(self, query="", *, after=None, start=0, end=MAX, known=None, limit=25,
               session=None, speaker=None, verified_only=False, budget=24000):
        """Bounded chronological page, stable across live writes when the returned snapshot is reused."""
        known = self.position() if known is None else known
        limit = max(1, min(100, limit))
        budget = min(max(1000, budget), 200000)
        when, uid = after or (-1, "")
        args = dict(when=when, uid=uid, known=known, start=start, end=end, n=limit + 1)
        clauses = ["s.wall>=:start", "s.wall<:end", "(s.wall,s.uid)>(:when,:uid)",
                   "r.seq=(SELECT max(seq) FROM revisions WHERE source=s.uid AND seq<=:known)"]
        joins = ""
        if session:
            clauses.append("s.session=:session")
            args["session"] = string(session)
        if speaker:
            if not session:
                raise ValueError("Specify a session to scope an anonymous speaker")
            clauses.append("r.speaker=:speaker")
            args["speaker"] = string(speaker)
        if verified_only:
            clauses.append("r.verified=1")
        if query.strip():
            terms = re.findall(r"[^\W_]+", string(query, 512))[:16]
            if not terms:
                return dict(items=[], cursor=None, known=known)
            args["match"] = " AND ".join('"' + t + '"' for t in terms)
            joins = " JOIN search ON search.rowid=r.seq"
            clauses.append("search MATCH :match")
        sql = """SELECT s.uid,s.wall,s.session,s.start_ms,s.end_ms,r.speaker,r.verified,
                   r.original_review AS text,r.actor,r.seq AS revision
                 FROM sources s JOIN revisions r ON s.uid=r.source""" + joins + " WHERE "
        rows = self.db.execute(sql + " AND ".join(clauses) + " ORDER BY s.wall,s.uid LIMIT :n", args)
        items = []
        left = budget - 150
        for row in rows:
            item = dict(row)
            item["verified"] = bool(item["verified"])
            item["type"] = "verified_transcript" if item["verified"] else (
                "machine_transcript" if item["actor"] == "capture" else "unverified_edit")
            size = len(canonical(item).encode()) + 2
            if len(items) >= limit or (items and size > left):
                return dict(items=items, known=known, cursor=[items[-1]["wall"], items[-1]["uid"]])
            if size > left:
                item.pop("text")
                item["expand_source"] = True
                size = len(canonical(item).encode()) + 2
                if size > left:
                    item = {"uid": item["uid"], "wall": item["wall"], "expand_source": True}
                    size = len(canonical(item).encode()) + 2
            left -= size
            items.append(item)
        return dict(items=items, known=known, cursor=None)

    def entry(self, uid, *, known=MAX):
        row = self.db.execute("SELECT * FROM entries WHERE id=? AND seq<=?", (uid, known)).fetchone()
        if not row:
            raise KeyError("No interpretation at this time")
        data = dict(row)
        data["type"] = "interpretation"
        data["topics"] = [json.loads(p[0]) for p in self.db.execute("""
            SELECT lineage FROM paths p JOIN topics t ON p.id=t.path WHERE t.entry=? AND leaf=1
            ORDER BY lineage""", (uid,))]
        data["citations"] = [dict(c) for c in self.db.execute("""
            SELECT c.source,c.revision,s.session,s.start_ms,s.end_ms,s.wall,r.speaker,r.verified,
            (SELECT max(rr.seq) FROM revisions rr WHERE rr.source=c.source AND rr.seq<=?) AS current_revision
            FROM citations c JOIN sources s ON s.uid=c.source JOIN revisions r ON c.revision=r.seq
            WHERE c.entry=? ORDER BY s.wall,s.uid""", (known,uid))]
        data["stale"] = any(r["revision"] != r["current_revision"] for r in data["citations"])
        data["links"] = [dict(l) for l in self.db.execute("""SELECT src,rel,dst,since FROM links
            WHERE (src=? OR dst=?) AND since<=? ORDER BY since DESC LIMIT 64""", (uid,uid,known))]
        return data

    def browse(self, *, topic=None, project=None, kind=None, start=0, end=MAX, known=None,
               valid=None, after=0, limit=25, minimum=0.0, include_stale=False,
               accepted_only=False, session=None, budget=24000):
        """Select by evidence time, knowledge revision, and optionally the state at a valid time."""
        known = self.position() if known is None else known
        limit = max(1, min(100, limit))
        args = dict(known=known, start=start, end=end, low=minimum, after=after, n=limit+1)
        filters = ["e.seq<=:known", "e.seq>:after", "e.relevance>=:low"]
        joins = ""
        narrow = False
        if session or start != 0 or end != MAX:
            # An entry can cite disjoint sessions, so checking a min/max envelope
            # would admit holes. Always require a concrete matching citation.
            clock = "s.wall>=:start AND s.wall<:end"
            if session:
                clock += " AND s.session=:sid"
                args["sid"] = session
            # Probe at most 16k source pointers before materializing a candidate
            # set. Wide requests keep the streaming entry-first plan.
            narrow = not self.db.execute(
                "SELECT 1 FROM sources s WHERE " + clock + " LIMIT 1 OFFSET 16384", args).fetchone()
            if narrow:
                filters.append("""e.id IN (SELECT c.entry FROM sources s
                    CROSS JOIN citations c ON c.source=s.uid WHERE """ + clock + ")")
            else:
                filters.append("""EXISTS (SELECT 1 FROM citations c JOIN sources s ON s.uid=c.source
                    WHERE c.entry=e.id AND """ + clock + ")")
        if topic:
            args["path"] = key("t_", normalized(topic))
            if narrow:
                filters.append("EXISTS (SELECT 1 FROM topics t WHERE t.entry=e.id AND t.path=:path)")
            else:
                joins = " JOIN topics t ON e.id=t.entry"
                filters.append("t.path=:path")
        for field, value in [("project",project),("kind",kind)]:
            if value:
                filters.append(f"e.{field}=:{field}")
                args[field] = value
        if not include_stale:
            filters.append("""NOT EXISTS (SELECT 1 FROM citations c JOIN revisions r ON r.source=c.source
                WHERE c.entry=e.id AND r.seq>c.revision AND r.seq<=:known)""")
        if accepted_only:
            filters.append("e.status='accepted'")
        if valid is not None:
            args["valid"] = valid
            filters += ["e.valid_from<=:valid", "(e.valid_to IS NULL OR :valid<e.valid_to)",
                        """NOT EXISTS(SELECT 1 FROM links l JOIN entries n ON n.id=l.src
                        WHERE l.dst=e.id AND l.rel='supersedes' AND l.since<=:known
                        AND n.valid_from<=:valid
                        AND NOT EXISTS (SELECT 1 FROM citations z JOIN revisions zr ON zr.source=z.source
                            WHERE z.entry=n.id AND zr.seq>z.revision AND zr.seq<=:known))"""]
        sql = "SELECT e.id FROM entries e" + joins + " WHERE " + " AND ".join(filters)
        items, left = [], min(200000,max(1000,budget))-150
        for row in self.db.execute(sql + " ORDER BY e.seq LIMIT :n", args):
            item = self.entry(row[0], known=known)
            size = len(canonical(item).encode()) + 2
            if len(items) == limit or (size > left and items):
                return dict(items=items, known=known, cursor=items[-1]["seq"])
            if size > left:
                item = dict(id=item["id"], seq=item["seq"], type="interpretation", expand_entry=True)
                size = len(canonical(item).encode()) + 2
            left -= size
            items.append(item)
        return dict(items=items, known=known, cursor=None)

    def forget(self, session):
        """Delete sources and dependent interpretations. Replayed old inputs must not revive them."""
        tombstone = key("x_", string(session, 128))
        with self.atomic():
            if self.db.execute("SELECT 1 FROM tombstones WHERE session=?", (tombstone,)).fetchone():
                return False
            if not self.db.execute("SELECT 1 FROM sources WHERE session=?", (session,)).fetchone():
                raise KeyError("No such session")
            seq = self._event("erase", tombstone)
            self.db.execute("INSERT INTO tombstones VALUES(?,?)", (tombstone,seq))
            self.db.execute("CREATE TEMP TABLE removed(id TEXT PRIMARY KEY)")
            self.db.execute("""INSERT INTO removed
                WITH RECURSIVE doomed(id) AS (
                  SELECT c.entry FROM citations c JOIN sources s ON c.source=s.uid WHERE s.session=?
                  UNION SELECT l.src FROM links l JOIN doomed d ON l.dst=d.id
                ) SELECT id FROM doomed""", (session,))
            self.db.execute("""INSERT OR REPLACE INTO dirty
                SELECT DISTINCT path,? FROM topics WHERE entry IN removed""", (seq,))
            self.db.execute("DELETE FROM entries WHERE id IN removed")
            self.db.execute("DELETE FROM changes WHERE entity IN removed")
            self.db.execute("DROP TABLE removed")
            self.db.execute("""DELETE FROM search WHERE rowid IN
                (SELECT r.seq FROM revisions r JOIN sources s ON r.source=s.uid WHERE s.session=?)""", (session,))
            self.db.execute("DELETE FROM sources WHERE session=?", (session,))
            self.db.execute("DELETE FROM changes WHERE session=?", (session,))
            for _ in range(12):
                if not self.db.execute("""DELETE FROM paths WHERE id NOT IN (SELECT path FROM topics)
                AND id NOT IN (SELECT parent FROM paths WHERE parent IS NOT NULL)""").rowcount:
                    break
        # Compact FTS segments so removed terms are no longer in old FTS pages.
        self.db.execute("INSERT INTO search(search) VALUES('optimize')")
        self.db.execute("INSERT INTO recall_entries(recall_entries) VALUES('optimize')")
        self.db.execute("PRAGMA wal_checkpoint(TRUNCATE)")
        return True

