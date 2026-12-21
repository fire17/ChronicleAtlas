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
    val suggestion = Topics.propose(text)
    val topics = JSONArray().apply { suggestion.topics.forEach { put(JSONArray(it)) } }
    return JSONObject().put("id","$session@$start-$end").put("sessionId",session)
        .put("session",session).put("start_ms",start).put("end_ms",end).put("offsetMs",start)
        .put("startedAt",wall).put("endAt",wall+end-start)
        .put("speaker",speaker).put("text",text).put("verified",false)
        .put("source","asr").put("model",model).put("kind",suggestion.kind).put("topics",topics)
        .put("relevance",suggestion.relevance).put("classification","rules-v2:proposal").put("revision",0)
}

/** Derived rows have a stable media key. A single commit advances queue, evidence and voice state. */
internal class Ledger(private val app: Context): SQLiteOpenHelper(app,"atlas.db",null,6) {
    init { setWriteAheadLoggingEnabled(true) }
    override fun onConfigure(db: SQLiteDatabase) { db.rawQuery("PRAGMA secure_delete=ON",null).use { it.moveToFirst() } }
    override fun onUpgrade(db: SQLiteDatabase, oldVersion:Int, newVersion:Int) {
        if (oldVersion<5) ReplayIndex.create(db)
        if (oldVersion<2) addHistory(db)
        if (oldVersion<4) SpeakerReview.create(db)
        if (oldVersion<3) addFacets(db)
        else if (oldVersion<6) addSpeakerAndRank(db)
        if (oldVersion<6) {
            db.rawQuery("SELECT payload FROM evidence ORDER BY rowid",null).use {
                while (it.moveToNext()) index(db,JSONObject(it.getString(0)))
            }
        }
    }
    private fun addSpeakerAndRank(db:SQLiteDatabase) {
        db.execSQL("ALTER TABLE facets ADD COLUMN speaker TEXT")
        db.execSQL("ALTER TABLE facets ADD COLUMN relevance REAL")
        db.execSQL("CREATE INDEX voice_filter ON facets(speaker,s,pos)")
    }
    private fun addHistory(db: SQLiteDatabase) {
        db.execSQL("CREATE TABLE versions(s TEXT, pos INTEGER, revision INTEGER, payload TEXT NOT NULL, PRIMARY KEY(s,pos,revision))")
    }
    private fun addFacets(db:SQLiteDatabase) {
        db.execSQL("CREATE TABLE facets(s TEXT,pos INTEGER,kind TEXT,decision TEXT,project TEXT,stale INTEGER,PRIMARY KEY(s,pos))")
        db.execSQL("CREATE INDEX review_filter ON facets(decision,kind,s,pos)")
        addSpeakerAndRank(db)
        db.execSQL("CREATE INDEX projects ON facets(project,s,pos)")
        db.execSQL("CREATE TABLE paths(s TEXT,pos INTEGER,path TEXT,PRIMARY KEY(s,pos,path))")
        db.execSQL("CREATE INDEX topic_index ON paths(path,s,pos)")
    }
    override fun onCreate(db:SQLiteDatabase) {
        SpeakerReview.create(db)
        addFacets(db)
        addHistory(db)
        db.execSQL("CREATE TABLE segments(s TEXT, pos INTEGER, name TEXT, duration INTEGER, wall INTEGER, done INTEGER DEFAULT 0, PRIMARY KEY(s,pos))")
        db.execSQL("CREATE INDEX pending ON segments(done,wall)")
        db.execSQL("CREATE TABLE evidence(s TEXT, pos INTEGER, wall INTEGER, body TEXT, payload TEXT, PRIMARY KEY(s,pos))")
        ReplayIndex.create(db)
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
    private fun index(db:SQLiteDatabase, row:JSONObject) {
        SpeakerReview.index(db,row)
        val id=row.getString("sessionId")
        val pos=row.getLong("start_ms")
        val stale=if (row.optString("classification").endsWith(":prior-text")) 1 else 0
        db.execSQL("INSERT OR REPLACE INTO facets VALUES(?,?,?,?,?,?,?,?)",arrayOf<Any>(
            id,pos,row.optString("kind","note"),row.optString("decision","pending"),row.optString("project",""),stale,
            row.optString("speaker","").ifBlank { "unknown" },row.optDouble("relevance",-1.0)))
        db.delete("paths","s=? AND pos=?",arrayOf(id,pos.toString()))
        val paths=row.optJSONArray("topics") ?: return
        for (i in 0 until paths.length()) db.execSQL("INSERT OR IGNORE INTO paths VALUES(?,?,?)",
            arrayOf<Any>(id,pos,paths.getJSONArray(i).toString()))
    }
    fun put(db:SQLiteDatabase, row:JSONObject) {
        val values=android.content.ContentValues().apply {
            put("s",row.getString("sessionId"))
            put("pos",row.getLong("start_ms"))
            put("wall",row.getLong("startedAt"))
            put("body",row.getString("text"))
            put("payload",row.toString())
        }
        // A replay or a concurrent import must never reclassify an edited excerpt.
        if (db.insertWithOnConflict("evidence",null,values,SQLiteDatabase.CONFLICT_IGNORE)!=-1L) index(db,row)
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
        transaction { db -> for (table in listOf("speaker_rows","facets","paths","versions","evidence","segments","centroid")) db.delete(table,"s=?",arrayOf(id)) }
    }
    fun speakerReview(r:JSONObject):JSONObject {
        val id=r.getString("sessionId")
        var result:JSONObject?=null
        transaction { db ->
            require(id!=Capture.id && Archive.dir(app,id).isDirectory)
            result=when (r.getString("action")) {
                "sessionSpeakers" -> SpeakerReview.sessions(db,id)
                "speakerRows" -> SpeakerReview.page(db,id,r)
                "labelSpeaker" -> SpeakerReview.change(db,id,r,this)
                else -> throw IllegalArgumentException()
            }
        }
        return checkNotNull(result)
    }
    internal fun current(db:SQLiteDatabase,r:JSONObject):JSONObject {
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
    private fun labels(path:JSONArray):JSONArray {
        require(path.length() in 1..6)
        val clean=JSONArray()
        for (i in 0 until path.length()) {
            val label=(path.get(i) as String).trim()
            require(label.length in 1..80 && label.none { it.isISOControl() })
            clean.put(label)
        }
        return clean
    }
    fun review(r:JSONObject): JSONObject {
        val edits=r.getJSONObject("changes")
        val result=JSONObject()
        require(edits.length()>0 && edits.keys().asSequence().all { it in setOf("text","speaker","speakerTurns","project","decision","verified","kind","topics","relevance") })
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
            SpeakerTurns.edit(row,edits)
            if (edits.has("text")) {
                val text=edits.get("text") as String
                require(text.isNotBlank() && text.length<=8192)
                row.put("text",text).put("verified",false).put("source","human_edit")
                row.remove("decision")
                row.put("classification",row.optString("classification","rules-v1").substringBefore(':')+":prior-text")
            }
            if (edits.has("verified")) row.put("verified",edits.get("verified") as Boolean)
            for (field in listOf("speaker","project")) if (edits.has(field)) {
                val value=(edits.get(field) as String).trim()
                require(value.length<=100 && (field=="project" || value.isNotBlank()))
                if (value.isEmpty()) row.remove(field) else row.put(field,value)
                if (field=="speaker") row.put("attribution","user_label")
            }
            if (edits.has("kind")) {
                val kind=edits.get("kind") as String
                require(kind in setOf("action","decision","question","vision","idea","note"))
                row.put("kind",kind)
            }
            if (edits.has("topics")) {
                val paths=edits.getJSONArray("topics")
                require(paths.length() in 1..8)
                val checked=JSONArray()
                val seen=HashSet<String>()
                for (i in 0 until paths.length()) {
                    val path=labels(paths.getJSONArray(i))
                    if (seen.add(path.toString())) checked.put(path)
                }
                row.put("topics",checked)
            }
            if (edits.has("relevance")) {
                val relevance=(edits.get("relevance") as Number).toDouble()
                require(relevance in 0.0..1.0)
                row.put("relevance",relevance)
            }
            if (listOf("topics","kind","relevance").any { edits.has(it) }) {
                row.remove("decision")
                row.put("classification","human")
            }
            if (edits.has("decision")) {
                val choice=edits.getString("decision")
                require(choice in setOf("accepted","rejected","pending"))
                if (choice=="pending") row.remove("decision") else row.put("decision",choice)
                if (choice=="accepted" && row.optString("classification").endsWith(":prior-text"))
                    row.put("classification","human")
            }
            row.put("revision",old+1).put("reviewedAt",System.currentTimeMillis())
            db.execSQL("UPDATE evidence SET body=?, payload=? WHERE s=? AND pos=?",
                arrayOf<Any>(row.getString("text"),row.toString(),sid,pos))
            index(db,row)
            result.put("ok",true).put("item",row)
        }
        return result
    }

    fun query(r:JSONObject,rollup:Boolean=false): JSONObject {
        val params = mutableListOf(r.optLong("from",0).toString(),r.optLong("to",Long.MAX_VALUE).toString())
        val where = StringBuilder("wall>=? AND wall<?")
        fun exact(field:String,column:String) {
            val value=r.optString(field)
            if (value.isNotBlank()) { where.append(" AND $column=?"); params.add(value) }
        }
        exact("sessionId","evidence.s")
        exact("project","project")
        exact("speaker","facets.speaker")
        if (r.has("minRelevance")) {
            val minimum=r.getDouble("minRelevance")
            require(minimum in 0.0..1.0)
            if (minimum>0.0) {
                where.append(" AND facets.relevance>=?")
                params.add(minimum.toString())
            }
        }
        val term = r.optString("q").trim().take(200)
        if (term.isNotBlank()) { where.append(" AND instr(lower(body),lower(?))>0"); params.add(term) }
        val result=JSONObject().put("ok",true)
        val joined="evidence JOIN facets USING(s,pos)"
        for (dimension in listOf("topic","related")) r.optJSONArray(dimension)?.let {
            if (it.length()>0) {
                val path=labels(it).toString()
                val stem=path.dropLast(1)
                // Descendant path JSON starts with the exact labels followed by a comma.
                where.append(" AND EXISTS (SELECT 1 FROM paths p WHERE p.s=evidence.s AND p.pos=evidence.pos AND (p.path=? OR (p.path>=? AND p.path<?)))")
                params.addAll(listOf(path,stem+",",stem+"-"))
            }
        }
        if (r.optBoolean("tally") && !rollup) {
            val sql="""SELECT count(*),sum(decision='pending'),sum(decision='accepted'),
                sum(decision='rejected'),sum(kind='action' AND decision!='rejected' AND stale=0),
                sum(kind='decision' AND decision!='rejected' AND stale=0),sum(stale)
                FROM $joined WHERE $where"""
            val tally=JSONObject()
            readableDatabase.rawQuery(sql,params.toTypedArray()).use {
                it.moveToFirst()
                for ((i,label) in listOf("all","pending","accepted","rejected","actions","decisions","stale").withIndex())
                    tally.put(label,it.getLong(i))
            }
            result.put("tally",tally)
        }
        exact("decision","decision")
        exact("kind","kind")
        if (r.optString("action")=="replayIndex") return ReplayIndex.page(readableDatabase,r,joined,where,params)
        if (rollup || r.optBoolean("tally")) {
            readableDatabase.rawQuery("SELECT count(*) FROM $joined WHERE $where",params.toTypedArray()).use {
                it.moveToFirst()
                result.put("matchedCount",it.getLong(0))
            }
        }
        val limit = r.optInt("limit",100).coerceIn(1,100)
        val offset = r.optInt("offset",0).coerceAtLeast(0)
        val items = JSONArray()
        var more = false
        val sql=if (rollup) "SELECT path,count(*) AS n,min(wall),max(wall) FROM $joined JOIN paths USING(s,pos) WHERE $where GROUP BY path ORDER BY n DESC,path"
            else if (r.optString("order")=="asc") "SELECT payload FROM $joined WHERE $where ORDER BY wall,evidence.s,evidence.pos"
            else "SELECT payload FROM $joined WHERE $where ORDER BY wall DESC,evidence.s,evidence.pos DESC"
        readableDatabase.rawQuery("$sql LIMIT ${limit+1} OFFSET $offset",params.toTypedArray()).use {
            while (it.moveToNext()) {
                if (items.length()==limit) { more=true; break }
                if (rollup) items.put(JSONObject().put("topics",JSONArray(it.getString(0)))
                    .put("count",it.getLong(1)).put("first",it.getLong(2)).put("last",it.getLong(3)))
                else items.put(JSONObject(it.getString(0)))
            }
        }
        return result.put("items",items).put("more",more)
    }
}
