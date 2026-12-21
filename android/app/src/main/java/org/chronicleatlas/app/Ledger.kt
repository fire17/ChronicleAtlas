package org.chronicleatlas.app

import android.content.Context
import android.database.sqlite.SQLiteDatabase
import android.database.sqlite.SQLiteOpenHelper
import org.json.JSONArray
import org.json.JSONObject
import java.io.File
import java.nio.ByteBuffer

internal fun evidence(session:String, start:Long, end:Long, wall:Long, speaker:String,
                      text:String, model:String): JSONObject {
    val token = text.lowercase()
    val kind = when {
        text.trimEnd().endsWith("?") || text.trimEnd().endsWith("؟") -> "question"
        listOf("צריך","אשלח","עליי","i will ","we need to ","سأرسل","يجب").any { it in token } -> "action"
        listOf("הרעיון","רעיון","maybe ","what if ","فكرة").any { it in token } -> "idea"
        listOf("החלטנו","we decided","قررنا").any { it in token } -> "decision"
        else -> "note"
    }
    val topics = JSONArray()
    for ((path, words) in listOf(
        "עבודה/טכנולוגיה" to listOf("קוד","ממשק","שרת","אפליקצי","server","code","design","خادم","برمجة"),
        "עבודה/תכנון" to listOf("פרויקט","דדליין","לקוח","project","deadline","client","مشروع"),
        "חיים/משפחה" to listOf("ילדים","משפחה","family","children","عائلة"),
        "חיים/תרבות" to listOf("מוזיק","ספר ","מסורת","music","tradition","religion","موسيقى")
    )) if (words.any { it in token }) topics.put(JSONArray(path.split('/')))
    if (topics.length()==0) topics.put(JSONArray(listOf("שיחה")))
    return JSONObject().put("id","$session@$start-$end").put("sessionId",session)
        .put("session",session).put("start_ms",start).put("end_ms",end).put("offsetMs",start)
        .put("startedAt",wall).put("endAt",wall+end-start)
        .put("speaker",speaker).put("text",text).put("verified",false)
        .put("source","asr").put("model",model).put("kind",kind).put("topics",topics)
        .put("classification","rules-v1:proposal").put("revision",0)
}

/** Derived rows have a stable media key. A single commit advances queue, evidence and voice state. */
internal class Ledger(private val app: Context): SQLiteOpenHelper(app,"atlas.db",null,2) {
    init { setWriteAheadLoggingEnabled(true) }
    override fun onConfigure(db: SQLiteDatabase) { db.rawQuery("PRAGMA secure_delete=ON",null).use { it.moveToFirst() } }
    override fun onUpgrade(db: SQLiteDatabase, oldVersion:Int, newVersion:Int) {
        if (oldVersion<2) addHistory(db)
    }
    private fun addHistory(db: SQLiteDatabase) {
        db.execSQL("CREATE TABLE versions(s TEXT, pos INTEGER, revision INTEGER, payload TEXT NOT NULL, PRIMARY KEY(s,pos,revision))")
    }
    override fun onCreate(db:SQLiteDatabase) {
        addHistory(db)
        db.execSQL("CREATE TABLE segments(s TEXT, pos INTEGER, name TEXT, duration INTEGER, wall INTEGER, done INTEGER DEFAULT 0, PRIMARY KEY(s,pos))")
        db.execSQL("CREATE INDEX pending ON segments(done,wall)")
        db.execSQL("CREATE TABLE evidence(s TEXT, pos INTEGER, wall INTEGER, body TEXT, payload TEXT, PRIMARY KEY(s,pos))")
        db.execSQL("CREATE INDEX timeline ON evidence(wall)")
        db.execSQL("CREATE INDEX session_time ON evidence(s,wall)")
        db.execSQL("CREATE TABLE centroid(s TEXT, n INTEGER, vector BLOB, PRIMARY KEY(s,n))")
    }

    fun transaction(f: (SQLiteDatabase)->Unit) {
        val db = writableDatabase
        db.beginTransactionNonExclusive()
        try { f(db); db.setTransactionSuccessful() } finally { db.endTransaction() }
    }

    fun schedule(c: Chunk) {
        transaction { db ->
            if (c.file.isFile) db.execSQL("INSERT OR IGNORE INTO segments(s,pos,name,duration,wall) VALUES(?,?,?,?,?)",
                arrayOf(c.session,c.offset,c.file.name,c.duration,c.wall))
        }
    }
    fun pending() = readableDatabase.rawQuery("SELECT count(*) FROM segments WHERE done=0",null).use { it.moveToFirst(); it.getInt(0) }
    fun next(): Chunk? = readableDatabase.rawQuery("SELECT s,pos,name,duration,wall FROM segments WHERE done=0 ORDER BY wall,pos LIMIT 1",null).use {
        if (!it.moveToFirst()) null else {
            val id = it.getString(0)
            Chunk(id,File(Archive.dir(app,id),it.getString(2)),it.getLong(1),it.getLong(3),it.getLong(4))
        }
    }
    fun load(id: String): VoiceIndex {
        val index = VoiceIndex()
        readableDatabase.rawQuery("SELECT vector FROM centroid WHERE s=? ORDER BY n",arrayOf(id)).use {
            while(it.moveToNext()) {
                val b = ByteBuffer.wrap(it.getBlob(0))
                index.profiles.add(FloatArray(b.capacity()/4) { b.float })
            }
        }
        return index
    }
    fun put(db:SQLiteDatabase, row:JSONObject) {
        db.execSQL("INSERT OR IGNORE INTO evidence VALUES(?,?,?,?,?)",arrayOf(row.getString("sessionId"),
            row.getLong("start_ms"),row.getLong("startedAt"),row.getString("text"),row.toString()))
    }
    fun complete(chunk:Chunk, rows:List<JSONObject>, index:VoiceIndex, state:Int=1) {
        transaction { db ->
            if (chunk.file.isFile) {
                for (row in rows) put(db,row)
                for ((n,p) in index.profiles.withIndex()) {
                    val buf = ByteBuffer.allocate(p.size*4)
                    p.forEach { buf.putFloat(it) }
                    db.execSQL("INSERT OR REPLACE INTO centroid VALUES(?,?,?)",arrayOf(chunk.session,n,buf.array()))
                }
            }
            db.execSQL("UPDATE segments SET done=? WHERE s=? AND pos=?",arrayOf<Any>(state,chunk.session,chunk.offset))
        }
    }
    fun delete(id:String) {
        transaction { db -> for (table in listOf("versions","evidence","segments","centroid")) db.delete(table,"s=?",arrayOf(id)) }
    }
    private fun current(db:SQLiteDatabase,r:JSONObject):JSONObject {
        val sid = r.getString("sessionId")
        require(Archive.dir(app,sid).isDirectory)
        val id = r.getString("id")
        val pos = id.substringAfter('@').substringBefore('-').toLong()
        return db.rawQuery("SELECT payload FROM evidence WHERE s=? AND pos=?",arrayOf(sid,pos.toString())).use {
            check(it.moveToFirst())
            JSONObject(it.getString(0)).apply { require(getString("id")==id) }
        }
    }
    fun history(r:JSONObject): JSONObject {
        val items = JSONArray()
        transaction { db ->
            val row=current(db,r)
            val args=arrayOf(row.getString("sessionId"),row.getLong("start_ms").toString())
            db.rawQuery("SELECT payload FROM versions WHERE s=? AND pos=? ORDER BY revision",args).use {
                while(it.moveToNext()) items.put(JSONObject(it.getString(0)))
            }
            items.put(row)
        }
        return JSONObject().put("ok",true).put("items",items)
    }
    fun review(r:JSONObject): JSONObject {
        val edits=r.getJSONObject("changes")
        val result=JSONObject()
        require(edits.length()>0 && edits.keys().asSequence().all { it in setOf("text","speaker","project","decision","verified") })
        transaction { db ->
            val row=current(db,r)
            val old=row.optInt("revision",0)
            if (old!=r.getInt("baseRevision")) {
                result.put("ok",false).put("error","This excerpt changed. Reopen it before saving.")
                return@transaction
            }
            val sid=row.getString("sessionId")
            val pos=row.getLong("start_ms")
            db.execSQL("INSERT INTO versions VALUES(?,?,?,?)", arrayOf<Any>(sid,pos,old,row.toString()))
            if (old==0) row.put("originalText",row.getString("text")).put("originalSpeaker",row.getString("speaker"))
            if (edits.has("text")) {
                val text=edits.get("text") as String
                require(text.isNotBlank() && text.length<=8192)
                row.put("text",text).put("verified",false).put("source","human_edit")
                row.remove("decision")
                row.put("classification","rules-v1:prior-text")
            }
            if (edits.has("verified")) row.put("verified",edits.get("verified") as Boolean)
            for (field in listOf("speaker","project")) if (edits.has(field)) {
                val value=(edits.get(field) as String).trim()
                require(value.length<=100 && (field=="project" || value.isNotBlank()))
                if (value.isEmpty()) row.remove(field) else row.put(field,value)
                if (field=="speaker") row.put("attribution","user_label")
            }
            if (edits.has("decision")) {
                val choice=edits.getString("decision")
                require(choice in setOf("accepted","rejected"))
                row.put("decision",choice)
            }
            row.put("revision",old+1).put("reviewedAt",System.currentTimeMillis())
            db.execSQL("UPDATE evidence SET body=?, payload=? WHERE s=? AND pos=?",
                arrayOf<Any>(row.getString("text"),row.toString(),sid,pos))
            result.put("ok",true).put("item",row)
        }
        return result
    }

    fun query(r:JSONObject): JSONObject {
        val params = mutableListOf(r.optLong("from",0).toString(),r.optLong("to",Long.MAX_VALUE).toString())
        val where = StringBuilder("wall>=? AND wall<?")
        val filter = r.optString("sessionId")
        if (filter.isNotBlank()) { where.append(" AND s=?"); params.add(filter) }
        val term = r.optString("q").trim().take(200)
        if (term.isNotBlank()) { where.append(" AND instr(lower(body),lower(?))>0"); params.add(term) }
        val limit = r.optInt("limit",100).coerceIn(1,100)
        val offset = r.optInt("offset",0).coerceAtLeast(0)
        val items = JSONArray()
        var more = false
        readableDatabase.rawQuery("SELECT payload FROM evidence WHERE $where ORDER BY wall DESC,s,pos DESC LIMIT ${limit+1} OFFSET $offset",params.toTypedArray()).use {
            while (it.moveToNext()) {
                if (items.length()==limit) { more=true; break }
                items.put(JSONObject(it.getString(0)))
            }
        }
        return JSONObject().put("ok",true).put("items",items).put("more",more)
    }
}
