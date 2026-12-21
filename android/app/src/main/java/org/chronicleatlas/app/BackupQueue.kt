package org.chronicleatlas.app

import android.content.Context
import android.database.sqlite.SQLiteDatabase
import android.database.sqlite.SQLiteOpenHelper
import org.json.JSONObject

internal data class BackupItem(
    val session: String, val start: Long, val ordinal: Int, val name: String,
    val audio: String? = null, val receipt: String? = null, val expectedBytes: Long = 0,
    val completionCount: Int? = null
)

/** Independent, app-private queue. No recording bytes or transcripts enter SQLite. */
internal class BackupQueue(context: Context, name: String? = "audio-backup-v1.db") :
    SQLiteOpenHelper(context.applicationContext, name, null, 3) {
    override fun onCreate(db: SQLiteDatabase) {
        db.execSQL("CREATE TABLE folders(alias TEXT PRIMARY KEY, uri TEXT NOT NULL)")
        db.execSQL("""CREATE TABLE jobs(
            session TEXT NOT NULL, start INTEGER NOT NULL, ordinal INTEGER NOT NULL, name TEXT NOT NULL,
            audio TEXT, receipt TEXT, state INTEGER NOT NULL DEFAULT 0,
            bytes INTEGER NOT NULL DEFAULT 0, checked INTEGER NOT NULL DEFAULT 0,
            expected INTEGER NOT NULL DEFAULT 0,
            PRIMARY KEY(session,start))""")
        db.execSQL("CREATE INDEX next_job ON jobs(state,session,start)")
        db.execSQL("CREATE INDEX last_verified ON jobs(checked)")
        db.execSQL("""CREATE TABLE summary(pending INTEGER, verified INTEGER, skipped INTEGER, bytes INTEGER,
            checked INTEGER, pending_bytes INTEGER, missing_sizes INTEGER)""")
        db.execSQL("INSERT INTO summary VALUES(0,0,0,0,0,0,0)")
        triggers(db)
        completions(db)
    }

    override fun onUpgrade(db: SQLiteDatabase, oldVersion: Int, newVersion: Int) {
        check(oldVersion in 1..2 && newVersion == 3)
        if (oldVersion == 1) upgradeFromOne(db)
        completions(db)
    }

    private fun upgradeFromOne(db: SQLiteDatabase) {
        // Preserve partial provider handles, acknowledgements and counters. The next scan can
        // populate sizes for pending jobs. Reporting an incomplete total would be misleading.
        for (trigger in listOf("queued","finalized","forgotten"))
            db.execSQL("DROP TRIGGER IF EXISTS $trigger")
        db.execSQL("ALTER TABLE jobs ADD COLUMN expected INTEGER NOT NULL DEFAULT 0")
        db.execSQL("ALTER TABLE summary ADD COLUMN pending_bytes INTEGER NOT NULL DEFAULT 0")
        db.execSQL("ALTER TABLE summary ADD COLUMN missing_sizes INTEGER NOT NULL DEFAULT 0")
        db.execSQL("UPDATE summary SET missing_sizes=pending")
        db.execSQL("UPDATE jobs SET audio=NULL,receipt=NULL WHERE state!=0")
        triggers(db)
    }

    private fun completions(db: SQLiteDatabase) {
        db.execSQL("ALTER TABLE summary ADD COLUMN ending INTEGER NOT NULL DEFAULT 0")
        db.execSQL("ALTER TABLE summary ADD COLUMN ended INTEGER NOT NULL DEFAULT 0")
        db.execSQL("""CREATE TABLE completions(session TEXT PRIMARY KEY, expected INTEGER NOT NULL,
            receipt TEXT, state INTEGER NOT NULL DEFAULT 0)""")
        db.execSQL("CREATE INDEX next_end ON completions(state,session)")
        db.execSQL("""CREATE TRIGGER end_queued AFTER INSERT ON completions BEGIN
            UPDATE summary SET ending=ending+1;
            END""")
        db.execSQL("""CREATE TRIGGER end_written AFTER UPDATE OF state ON completions
            WHEN old.state=0 AND new.state!=0 BEGIN
            UPDATE summary SET ending=ending-1,ended=ended+(new.state=1);
            END""")
        db.execSQL("""CREATE TRIGGER end_forgotten AFTER DELETE ON completions BEGIN
            UPDATE summary SET ending=ending-(old.state=0),ended=ended-(old.state=1);
            END""")
    }

    private fun triggers(db: SQLiteDatabase) {
        db.execSQL("""CREATE TRIGGER queued AFTER INSERT ON jobs BEGIN
            UPDATE summary SET pending=pending+(new.state=0), skipped=skipped+(new.state=2),
                pending_bytes=pending_bytes+new.expected*(new.state=0),
                missing_sizes=missing_sizes+(new.state=0 AND new.expected=0);
            END""")
        db.execSQL("""CREATE TRIGGER measured AFTER UPDATE OF expected ON jobs WHEN old.state=0 BEGIN
            UPDATE summary SET pending_bytes=pending_bytes+new.expected-old.expected,
                missing_sizes=missing_sizes+(new.expected=0)-(old.expected=0);
            END""")
        db.execSQL("""CREATE TRIGGER finalized AFTER UPDATE OF state ON jobs WHEN old.state=0 AND new.state!=0 BEGIN
            UPDATE summary SET pending=pending-1, verified=verified+(new.state=1),
                skipped=skipped+(new.state=2), bytes=bytes+new.bytes, checked=max(checked,new.checked),
                pending_bytes=pending_bytes-old.expected, missing_sizes=missing_sizes-(old.expected=0);
            END""")
        db.execSQL("""CREATE TRIGGER forgotten AFTER DELETE ON jobs BEGIN
            UPDATE summary SET pending=pending-(old.state=0), verified=verified-(old.state=1),
                skipped=skipped-(old.state=2), bytes=bytes-old.bytes,
                pending_bytes=pending_bytes-old.expected*(old.state=0),
                missing_sizes=missing_sizes-(old.state=0 AND old.expected=0);
            END""")
    }

    fun clear() {
        transaction { db ->
            db.delete("completions", null, null)
            db.delete("jobs", null, null)
            db.delete("folders", null, null)
            db.execSQL("""UPDATE summary SET pending=0,verified=0,skipped=0,bytes=0,checked=0,
                pending_bytes=0,missing_sizes=0,ending=0,ended=0""")
        }
    }
    fun remove(session: String) {
        transaction { db ->
            db.delete("completions", "session=?", arrayOf(session))
            db.delete("jobs", "session=?", arrayOf(session))
            db.delete("folders", "alias=?", arrayOf(session))
            db.execSQL("UPDATE summary SET checked=coalesce((SELECT max(checked) FROM jobs),0)")
        }
    }
    private fun transaction(work: (SQLiteDatabase) -> Unit) {
        val db = writableDatabase
        db.beginTransactionNonExclusive()
        try { work(db); db.setTransactionSuccessful() } finally { db.endTransaction() }
    }

    fun insert(items: List<BackupItem>, trustedCount: Int) = transaction { db ->
        val unknown = db.rawQuery("SELECT missing_sizes FROM summary",null).use {
            it.moveToFirst() && it.getLong(0) > 0L
        }
        for (item in items) {
            val state = if (item.ordinal in 0 until trustedCount) 0 else 2
            db.execSQL("INSERT OR IGNORE INTO jobs(session,start,ordinal,name,state,expected) VALUES(?,?,?,?,?,?)",
                arrayOf<Any>(item.session,item.start,item.ordinal,item.name,state,item.expectedBytes))
            if (unknown && item.expectedBytes > 0) {
                db.execSQL("UPDATE jobs SET expected=? WHERE session=? AND start=? AND state=0 AND expected=0",
                    arrayOf<Any>(item.expectedBytes,item.session,item.start))
            }
        }
    }
    /** Skip per-file enumeration for closed sessions already fully represented in the index. */
    fun indexed(session: String, segments: Int): Boolean {
        if (segments <= 0) return false
        return readableDatabase.rawQuery("""SELECT
            (SELECT count(*) FROM jobs WHERE session=?)=CAST(? AS INTEGER) AND
            NOT EXISTS(SELECT 1 FROM jobs WHERE state=0 AND session=? AND expected=0)""", arrayOf(session,segments.toString(),session)).use {
            it.moveToFirst() && it.getInt(0) == 1
        }
    }

    fun folder(alias: String): String? = readableDatabase.rawQuery(
        "SELECT uri FROM folders WHERE alias=?", arrayOf(alias)).use {
        if (it.moveToFirst()) it.getString(0) else null
    }
    fun folder(alias: String, uri: String) {
        writableDatabase.execSQL("INSERT OR REPLACE INTO folders VALUES(?,?)",arrayOf(alias,uri))
    }
    fun complete(session: String, segments: Int) {
        require(segments > 0)
        writableDatabase.execSQL("INSERT OR IGNORE INTO completions(session,expected) VALUES(?,?)",
            arrayOf<Any>(session,segments))
    }

    fun allVerified(session: String, expected: Int): Boolean =
        readableDatabase.rawQuery("SELECT count(*) FROM jobs WHERE session=? AND state=1",
            arrayOf(session)).use { it.moveToFirst() && it.getInt(0) == expected }

    /** Only consider final receipts after queued audio has been drained. */
    fun nextCompletion(): BackupItem? = readableDatabase.rawQuery(
        """SELECT session,expected,receipt FROM completions WHERE state=0 AND
            NOT EXISTS(SELECT 1 FROM jobs WHERE state=0 AND session=completions.session)
            ORDER BY session LIMIT 1""",null).use {
        if (it.moveToFirst()) BackupItem(it.getString(0),0L,0,BackupEnd.NAME,
            receipt=it.getString(2),completionCount=it.getInt(1)) else null
    }

    fun attach(item: BackupItem, audio: Boolean, uri: String) {
        if (item.completionCount != null) {
            check(!audio)
            writableDatabase.execSQL("UPDATE completions SET receipt=? WHERE session=? AND state=0",
                arrayOf<Any>(uri,item.session))
            return
        }
        val field = if (audio) "audio" else "receipt"
        writableDatabase.execSQL("UPDATE jobs SET $field=? WHERE session=? AND start=? AND state=0",
            arrayOf<Any>(uri,item.session,item.start))
    }
    fun finish(item: BackupItem, verifiedBytes: Long?) {
        val state = if (verifiedBytes == null) 2 else 1
        if (item.completionCount != null) {
            writableDatabase.execSQL("UPDATE completions SET state=?,receipt=NULL WHERE session=? AND state=0",
                arrayOf<Any>(state,item.session))
            return
        }
        val checked = if (verifiedBytes == null) 0L else System.currentTimeMillis()
        // Acknowledged and skipped items never need the remote document URI again.
        writableDatabase.execSQL("""UPDATE jobs SET state=?,bytes=?,checked=?,audio=NULL,receipt=NULL
            WHERE session=? AND start=? AND state=0""",
            arrayOf<Any>(state,verifiedBytes ?: 0L,checked,item.session,item.start))
    }

    private fun find(predicate: String = "", session: String? = null): BackupItem? {
        val args = session?.let { arrayOf(it) }
        return readableDatabase.rawQuery("""SELECT session,start,ordinal,name,audio,receipt,expected
            FROM jobs WHERE state=0 $predicate ORDER BY session,start LIMIT 1""",args).use {
            if (it.moveToFirst()) BackupItem(it.getString(0),it.getLong(1),it.getInt(2),
                it.getString(3),it.getString(4),it.getString(5),it.getLong(6)) else null
        }
    }

    /** Use indexed ranges. One in four completions reserves a slot for historical work. */
    fun next(live: String? = null): BackupItem? {
        if (live == null) return find()
        val historyTurn = readableDatabase.rawQuery("SELECT (verified+skipped)%4 FROM summary",null).use {
            it.moveToFirst() && it.getInt(0) == 3
        }
        if (historyTurn) {
            find("AND session<?",live)?.let { return it }
            find("AND session>?",live)?.let { return it }
        }
        return find("AND session=?",live) ?: find()
    }

    fun summary(): JSONObject = readableDatabase.rawQuery(
        "SELECT pending,verified,skipped,bytes,checked,pending_bytes,missing_sizes,ending,ended FROM summary",null).use {
        check(it.moveToFirst())
        JSONObject().put("pending",it.getLong(0)).put("verified",it.getLong(1))
            .put("skipped",it.getLong(2)).put("verifiedBytes",it.getLong(3))
            .put("lastVerifiedAt",it.getLong(4)).put("pendingBytes",it.getLong(5))
            .put("pendingUnknown",it.getLong(6)).put("pendingCompletions",it.getLong(7))
            .put("completedSessions",it.getLong(8))
    }
}
