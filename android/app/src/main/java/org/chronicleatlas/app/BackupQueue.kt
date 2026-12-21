package org.chronicleatlas.app

import android.content.Context
import android.database.sqlite.SQLiteDatabase
import android.database.sqlite.SQLiteOpenHelper
import org.json.JSONObject

internal data class BackupItem(
    val session: String, val start: Long, val ordinal: Int, val name: String,
    val audio: String? = null, val receipt: String? = null
)

/** Independent, app-private queue. No recording bytes or transcripts enter SQLite. */
internal class BackupQueue(context: Context, name: String? = "audio-backup-v1.db") :
    SQLiteOpenHelper(context.applicationContext, name, null, 1) {
    override fun onCreate(db: SQLiteDatabase) {
        db.execSQL("CREATE TABLE folders(alias TEXT PRIMARY KEY, uri TEXT NOT NULL)")
        db.execSQL("""CREATE TABLE jobs(
            session TEXT NOT NULL, start INTEGER NOT NULL, ordinal INTEGER NOT NULL, name TEXT NOT NULL,
            audio TEXT, receipt TEXT, state INTEGER NOT NULL DEFAULT 0,
            bytes INTEGER NOT NULL DEFAULT 0, checked INTEGER NOT NULL DEFAULT 0,
            PRIMARY KEY(session,start))""")
        db.execSQL("CREATE INDEX next_job ON jobs(state,session,start)")
        db.execSQL("CREATE INDEX last_verified ON jobs(checked)")
        db.execSQL("CREATE TABLE summary(pending INTEGER, verified INTEGER, skipped INTEGER, bytes INTEGER, checked INTEGER)")
        db.execSQL("INSERT INTO summary VALUES(0,0,0,0,0)")
        db.execSQL("""CREATE TRIGGER queued AFTER INSERT ON jobs BEGIN
            UPDATE summary SET pending=pending+(new.state=0), skipped=skipped+(new.state=2);
            END""")
        db.execSQL("""CREATE TRIGGER finalized AFTER UPDATE OF state ON jobs WHEN old.state=0 AND new.state!=0 BEGIN
            UPDATE summary SET pending=pending-1, verified=verified+(new.state=1),
                skipped=skipped+(new.state=2), bytes=bytes+new.bytes, checked=max(checked,new.checked);
            END""")
        db.execSQL("""CREATE TRIGGER forgotten AFTER DELETE ON jobs BEGIN
            UPDATE summary SET pending=pending-(old.state=0), verified=verified-(old.state=1),
                skipped=skipped-(old.state=2), bytes=bytes-old.bytes;
            END""")
    }
    override fun onUpgrade(db: SQLiteDatabase, oldVersion: Int, newVersion: Int) =
        error("Unknown audio backup schema")

    fun clear() {
        transaction { db ->
            db.delete("jobs", null, null)
            db.delete("folders", null, null)
            db.execSQL("UPDATE summary SET pending=0,verified=0,skipped=0,bytes=0,checked=0")
        }
    }
    fun remove(session: String) {
        transaction { db ->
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
        for (item in items) {
            val state = if (item.ordinal in 0 until trustedCount) 0 else 2
            db.execSQL("INSERT OR IGNORE INTO jobs(session,start,ordinal,name,state) VALUES(?,?,?,?,?)",
                arrayOf<Any>(item.session, item.start, item.ordinal, item.name, state))
        }
    }
    fun folder(alias: String): String? = readableDatabase.rawQuery(
        "SELECT uri FROM folders WHERE alias=?", arrayOf(alias)).use {
        if (it.moveToFirst()) it.getString(0) else null
    }
    fun folder(alias: String, uri: String) {
        writableDatabase.execSQL("INSERT OR REPLACE INTO folders VALUES(?,?)",arrayOf(alias,uri))
    }
    fun attach(item: BackupItem, audio: Boolean, uri: String) {
        val field = if (audio) "audio" else "receipt"
        writableDatabase.execSQL("UPDATE jobs SET $field=? WHERE session=? AND start=? AND state=0",
            arrayOf<Any>(uri,item.session,item.start))
    }
    fun finish(item: BackupItem, verifiedBytes: Long?) {
        val state = if (verifiedBytes == null) 2 else 1
        val checked = if (verifiedBytes == null) 0L else System.currentTimeMillis()
        writableDatabase.execSQL("UPDATE jobs SET state=?,bytes=?,checked=? WHERE session=? AND start=? AND state=0",
            arrayOf<Any>(state,verifiedBytes ?: 0L,checked,item.session,item.start))
    }
    fun next(): BackupItem? = readableDatabase.rawQuery(
        "SELECT session,start,ordinal,name,audio,receipt FROM jobs WHERE state=0 ORDER BY session,start LIMIT 1", null
    ).use { if (it.moveToFirst()) BackupItem(it.getString(0), it.getLong(1), it.getInt(2),
            it.getString(3), it.getString(4), it.getString(5)) else null }

    fun summary(): JSONObject = readableDatabase.rawQuery(
        "SELECT pending,verified,skipped,bytes,checked FROM summary",null).use {
        check(it.moveToFirst())
        JSONObject().put("pending",it.getLong(0)).put("verified",it.getLong(1))
            .put("skipped",it.getLong(2)).put("verifiedBytes",it.getLong(3))
            .put("lastVerifiedAt",it.getLong(4))
    }
}
