package org.chronicleatlas.app

import android.database.sqlite.SQLiteDatabase
import org.json.JSONArray
import org.json.JSONObject

/** A user may label selected excerpts. Session voice prototypes are never edited here. */
internal object SpeakerReview {
    private val anonymous=Regex("S[0-9]{3,6}")
    private val bidi=setOf('\u061c','\u200e','\u200f')+('\u202a'..'\u202e')+('\u2066'..'\u2069')
    fun create(db: SQLiteDatabase) {
        db.execSQL("CREATE TABLE speaker_rows(s TEXT,pos INTEGER,alias TEXT,blocked TEXT,PRIMARY KEY(s,pos))")
        db.execSQL("CREATE INDEX anonymous_speaker ON speaker_rows(s,alias,pos,blocked)")
    }

    private fun blocker(row:JSONObject,speaker:String):String {
        if (row.has("speakerTurns") || row.optInt("revision")!=0 || row.optBoolean("verified") || row.has("reviewedAt") ||
            row.optString("attribution")=="user_label") return "reviewed"
        if (row.optBoolean("overlap") || row.optString("attribution")=="overlap") return "overlap"
        if (row.optString("attribution")!="hypothesis" || row.optString("model")=="import" ||
            row.optString("speaker")!=speaker || row.optString("source")!="asr") return "uncertain"
        val alternatives=row.optJSONArray("candidates")
        if (alternatives!=null && (alternatives.length()!=1 || alternatives.optString(0)!=speaker))
            return "conflict"
        if (row.optString("cross_check")=="disagree") return "conflict"
        return ""
    }

    fun index(db:SQLiteDatabase,row:JSONObject) {
        val id=row.getString("sessionId")
        val pos=row.getLong("start_ms")
        val speaker=row.optString("originalSpeaker",row.getString("speaker"))
        if (anonymous.matches(speaker)) {
            db.execSQL("INSERT OR REPLACE INTO speaker_rows VALUES(?,?,?,?)",
                arrayOf<Any>(id,pos,speaker,blocker(row,speaker)))
        }
    }

    fun sessions(db:SQLiteDatabase,id:String):JSONObject {
        val result=JSONArray()
        db.rawQuery("""SELECT alias,count(*),sum(blocked='') FROM speaker_rows
            WHERE s=? GROUP BY alias ORDER BY alias LIMIT 256""",arrayOf(id)).use {
            while (it.moveToNext()) result.put(JSONObject().put("speaker",it.getString(0))
                .put("total",it.getInt(1)).put("eligible",it.getInt(2)))
        }
        return JSONObject().put("ok",true).put("items",result)
    }

    private fun card(row:JSONObject,speaker:String):JSONObject {
        val reason=blocker(row,speaker)
        val result=JSONObject()
        for (key in listOf("id","sessionId","speaker","revision","startedAt","endAt","offsetMs"))
            result.put(key,row.get(key))
        if (reason.isNotEmpty()) result.put("reason",reason)
        val text=row.getString("text")
        val cut=if (text.length>800 && text[799].isHighSurrogate()) 799 else minOf(800,text.length)
        return result.put("eligible",reason.isEmpty()).put("text",text.take(cut)).put("truncated",cut<text.length)
    }

    fun page(db:SQLiteDatabase,id:String,request:JSONObject):JSONObject {
        val speaker=request.getString("speaker")
        require(anonymous.matches(speaker))
        val offset=request.optInt("offset",0)
        require(offset>=0)
        val limit=request.optInt("limit",25).coerceIn(1,50)
        val total=db.rawQuery("SELECT count(*) FROM speaker_rows WHERE s=? AND alias=?",
            arrayOf(id,speaker)).use { it.moveToFirst(); it.getInt(0) }
        val result=JSONArray()
        db.rawQuery("""SELECT payload FROM speaker_rows JOIN evidence USING(s,pos)
            WHERE s=? AND alias=? ORDER BY pos LIMIT ? OFFSET ?""",
            arrayOf(id,speaker,limit.toString(),offset.toString())).use {
            while(it.moveToNext()) result.put(card(JSONObject(it.getString(0)),speaker))
        }
        return JSONObject().put("ok",true).put("items",result).put("total",total)
            .put("more",offset.toLong()+result.length()<total)
    }

    fun change(db:SQLiteDatabase,id:String,request:JSONObject,ledger:Ledger):JSONObject {
        val speaker=request.getString("speaker")
        val label=(request.get("label") as String).trim()
        val apply=request.get("apply") as Boolean
        require(anonymous.matches(speaker) && label.length in 1..80 && !label.equals("unknown",true))
        require(!anonymous.matches(label.uppercase()) && label.none { it.isISOControl() || it in bidi })
        val rows=request.getJSONArray("rows")
        require(rows.length() in 1..50)
        val selected=mutableSetOf<String>()
        val preview=JSONArray()
        for (i in 0 until rows.length()) {
            val candidate=rows.getJSONObject(i)
            val key=candidate.getString("id")
            require(selected.add(key) && key.startsWith(id+"@"))
            val row=ledger.current(db,JSONObject().put("sessionId",id).put("id",key))
            require(blocker(row,speaker).isEmpty())
            require((candidate.get("baseRevision") as Number).toDouble()==row.getInt("revision").toDouble())
            require((candidate.get("startedAt") as Number).toDouble()==row.getLong("startedAt").toDouble())
            preview.put(card(row,speaker))
        }
        if (!apply) return JSONObject().put("ok",true).put("items",preview).put("label",label)
        // Nested reviews participate in the single outer SQLite transaction.
        for (key in selected) {
            val edit=JSONObject().put("sessionId",id).put("id",key).put("baseRevision",0)
                .put("changes",JSONObject().put("speaker",label))
            check(ledger.review(edit).getBoolean("ok"))
        }
        return JSONObject().put("ok",true).put("count",selected.size)
    }
}
