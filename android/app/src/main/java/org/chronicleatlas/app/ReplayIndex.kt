package org.chronicleatlas.app

import android.database.sqlite.SQLiteDatabase
import org.json.JSONArray
import org.json.JSONObject

/** Small, ascending metadata pages. No excerpt, embedding, or model payload crosses the bridge. */
internal object ReplayIndex {
    fun create(db:SQLiteDatabase) {
        db.execSQL("CREATE INDEX IF NOT EXISTS replay_time ON evidence(wall,s,pos)")
        db.execSQL("DROP INDEX IF EXISTS timeline")
    }

    private data class Key(val wall:Long,val session:String,val pos:Long) {
        fun cursor():JSONArray = JSONArray().put(wall).put(session).put(pos)
    }

    fun page(db:SQLiteDatabase,r:JSONObject,joined:String,where:StringBuilder,params:MutableList<String>):JSONObject {
        if (r.has("after")) {
            val cursor=r.getJSONArray("after")
            require(cursor.length()==3 && cursor.get(1) is String)
            where.append(" AND (wall,evidence.s,evidence.pos)>(CAST(? AS INTEGER),?,CAST(? AS INTEGER))")
            params.addAll(listOf(cursor.getLong(0).toString(),cursor.getString(1),cursor.getLong(2).toString()))
        }
        val limit=r.optInt("limit",512).coerceIn(1,512)
        // Apply the limit before the one-to-many join so a page cannot split an excerpt.
        val sql="""SELECT page.wall,page.s,page.pos,p.path FROM
            (SELECT wall,evidence.s AS s,evidence.pos AS pos FROM $joined
             WHERE $where ORDER BY wall,evidence.s,evidence.pos LIMIT ${limit+1}) page
            LEFT JOIN paths p ON p.s=page.s AND p.pos=page.pos
            ORDER BY page.wall,page.s,page.pos,p.path"""
        val rows=JSONArray()
        val keys=JSONArray()
        val paths=JSONArray()
        val dictionary=mutableMapOf<String,Int>()
        var more=false
        var last:Key?=null
        var bytes=1024
        fun emit(key:Key,labels:List<String>):Boolean {
            val ids=JSONArray().put(key.wall)
            val pair=JSONArray().put(key.session).put(key.pos)
            val extra=pair.toString().toByteArray().size+32+labels.sumOf {
                6+(if (it in dictionary) 0 else it.toByteArray().size+1)
            }
            if (rows.length()>=limit || bytes+extra>500*1024) {
                require(last!=null) { "Replay item exceeds page budget" }
                return false
            }
            bytes+=extra
            for (label in labels) {
                ids.put(dictionary.getOrPut(label) {
                    paths.put(JSONArray(label))
                    paths.length()-1
                })
            }
            rows.put(ids)
            keys.put(pair)
            last=key
            return true
        }
        db.rawQuery(sql,params.toTypedArray()).use {
            var prev:Key?=null
            val labels=ArrayList<String>()
            while (it.moveToNext()) {
                val key=Key(it.getLong(0),it.getString(1),it.getLong(2))
                if (prev!=null && prev!=key) {
                    if (!emit(prev,labels)) { more=true; break }
                    labels.clear()
                }
                prev=key
                if (!it.isNull(3)) labels.add(it.getString(3))
            }
            if (!more && prev!=null) more=!emit(prev,labels)
        }
        val result=JSONObject().put("ok",true).put("rows",rows).put("keys",keys)
            .put("paths",paths).put("more",more)
        if (more) result.put("next",checkNotNull(last).cursor())
        return result
    }
}
