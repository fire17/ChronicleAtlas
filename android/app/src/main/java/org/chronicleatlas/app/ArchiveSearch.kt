package org.chronicleatlas.app

import android.content.Context
import android.database.sqlite.SQLiteDatabase
import org.json.JSONArray
import org.json.JSONObject

/** Cursor search of current transcript wording. Never aggregate the entire store
 * for a sparse search. The client schedules the next slice or cancels locally. */
internal class ArchiveSearch(private val ctx: Context, private val db: SQLiteDatabase) {
    private val available = mutableMapOf<String,Boolean>()
    private fun present(id: String) = available.getOrPut(id) {
        val row = Archive.read(Archive.dir(ctx,id))
        row != null && (id == Capture.id || !Archive.expired(row))
    }

    fun run(request: JSONObject): JSONObject = when (request.optString("mode","hits")) {
        "topics" -> branches(request)
        "hits" -> hits(request)
        "resolve" -> resolve(request)
        else -> throw IllegalArgumentException()
    }

    private fun path(raw: JSONArray): List<String> {
        require(raw.length() in 1..6)
        return List(raw.length()) { i ->
            val label = raw.get(i) as String
            require(label.isNotBlank() && label.length<=80 && label.none { it.isISOControl() })
            label
        }
    }

    /** Seek past a whole path once live. On a missing or expired session,
     * skip only that session's occurrences, preserving a later live owner. */
    private fun branches(r: JSONObject): JSONObject {
        val items = JSONArray()
        val after = if (r.has("after")) r.getJSONObject("after") else null
        var key = if (after!=null) JSONArray(path(after.getJSONArray("path"))).toString() else ""
        var session = after?.optString("sessionId").orEmpty()
        if (session.isNotEmpty()) Archive.dir(ctx,session) // validate the cursor UUID
        var more = false
        for (i in 0..12) {
            val predicate = if (session.isEmpty()) "path>?" else "(path,s)>(?,?)"
            val args = if (session.isEmpty()) arrayOf(key) else arrayOf(key,session)
            val sql = "SELECT path,s FROM paths INDEXED BY topic_index WHERE $predicate ORDER BY path,s LIMIT 1"
            val pair = db.rawQuery(sql,args).use {
                if (it.moveToFirst()) it.getString(0) to it.getString(1) else null
            } ?: break
            if (i==12) { more=true; break }
            key=pair.first
            session=pair.second
            if (present(session)) {
                items.put(JSONArray(key))
                session=""
            }
        }
        val result = JSONObject().put("ok",true).put("paths",items).put("more",more)
        if (more) result.put("next",JSONObject().put("path",JSONArray(key)).put("sessionId",session))
        return result
    }

    private data class Key(val wall: Long,val id: String,val pos: Long) {
        fun cursor(): JSONArray = JSONArray().put(wall).put(id).put(pos)
    }

    private fun read(key: Key): JSONObject? {
        if (!present(key.id)) return null
        val sql = "SELECT payload FROM evidence WHERE s=? AND pos=? AND wall=?"
        return db.rawQuery(sql,arrayOf(key.id,key.pos.toString(),key.wall.toString())).use {
            if (it.moveToFirst()) JSONObject(it.getString(0)) else null
        }
    }

    /** A tap re-checks the current identity, timestamp and edit revision.
     * Missing/changed rows produce no text or substitute result. */
    private fun resolve(r: JSONObject): JSONObject {
        val row = read(Key(r.getLong("startedAt"),r.getString("sessionId"),r.getLong("offsetMs")))
        val valid = row!=null && row.getString("id")==r.getString("id") &&
            row.optLong("revision",0)==r.getLong("revision")
        return JSONObject().put("ok",true).put("valid",valid)
    }

    private fun project(row: JSONObject,key: Key,term: String,branch: List<String>): JSONObject? {
        // A review between the cursor query and this read can remove a match.
        val text = row.getString("text")
        val match = text.indexOf(term,ignoreCase=true)
        if (match<0) return null
        val paths = row.getJSONArray("topics")
        val matched = (0 until paths.length()).map { path(paths.getJSONArray(it)) }
            .firstOrNull { it.take(branch.size)==branch }
        if (branch.isNotEmpty() && matched==null) return null
        var start = maxOf(0,match-48)
        var end = minOf(start+196,text.length)
        if (start>0 && text[start].isLowSurrogate()) start--
        if (end<text.length && text[end].isLowSurrogate()) end++
        val result = JSONObject().put("id",row.getString("id")).put("sessionId",key.id)
            .put("startedAt",key.wall).put("offsetMs",key.pos)
            .put("revision",row.optLong("revision",0)).put("verified",row.optBoolean("verified",false))
            .put("snippet",text.substring(start,end)).put("match",match-start)
            .put("head",start>0).put("tail",end<text.length)
            .put("stale",row.optString("classification").endsWith(":prior-text"))
            .put("manual",row.optString("classification")=="human")
        if (matched!=null) result.put("path",JSONArray(matched))
        return result
    }

    private fun hits(r: JSONObject): JSONObject {
        val from = r.optLong("from",0)
        val to = r.optLong("to",Long.MAX_VALUE)
        require(from<to)
        val term = r.optString("q").trim()
        require(term.length<=120 && '\u0000' !in term)
        val branch = if (r.has("topic")) path(r.getJSONArray("topic")) else emptyList()
        val predicates = mutableListOf<String>()
        val params = mutableListOf<String>()
        if (term.isNotEmpty()) {
            predicates.add("instr(lower(body),lower(?))>0")
            params.add(term)
        }
        if (branch.isNotEmpty()) {
            val exact = JSONArray(branch).toString()
            val prefix = exact.dropLast(1)
            predicates.add("""EXISTS(SELECT 1 FROM paths p WHERE p.s=evidence.s AND p.pos=evidence.pos
                AND (p.path=? OR (p.path>=? AND p.path<?)))""")
            params.addAll(listOf(exact,prefix+",",prefix+"-"))
        }
        // Crucial: the match expression belongs in SELECT, not WHERE.
        // LIMIT bounds examined evidence keys even if zero rows match.
        val match = if (predicates.isEmpty()) "1" else predicates.joinToString(" AND ")
        var where = "wall>=? AND wall<?"
        params.addAll(listOf(from.toString(),to.toString()))
        if (r.has("after")) {
            val after = r.getJSONArray("after")
            require(after.length()==3 && after.get(1) is String && after.getString(1).length<=128)
            Archive.dir(ctx,after.getString(1)) // validate the cursor UUID
            where += " AND (wall,s,pos)<(CAST(? AS INTEGER),?,CAST(? AS INTEGER))"
            params.addAll(listOf(after.getLong(0).toString(),after.getString(1),after.getLong(2).toString()))
        }
        val sql = """SELECT wall,s,pos,$match FROM evidence INDEXED BY replay_time
            WHERE $where ORDER BY wall DESC,s DESC,pos DESC LIMIT 257"""
        val limit = r.optInt("limit",20).coerceIn(1,20)
        var scanned = 0
        var more = false
        var last: Key? = null
        val items = JSONArray()
        db.rawQuery(sql,params.toTypedArray()).use { cursor ->
            while (cursor.moveToNext()) {
                if (scanned==256 || items.length()==limit) { more=true; break }
                val key = Key(cursor.getLong(0),cursor.getString(1),cursor.getLong(2))
                scanned++
                last=key
                if (cursor.getInt(3)==0) continue
                val row = read(key) ?: continue
                project(row,key,term,branch)?.let { items.put(it) }
            }
        }
        val result = JSONObject().put("ok",true).put("items",items).put("scanned",scanned).put("more",more)
        if (more) result.put("next",checkNotNull(last).cursor())
        return result
    }
}
