package org.chronicleatlas.app

import android.content.Context
import androidx.test.core.app.ApplicationProvider
import androidx.test.ext.junit.runners.AndroidJUnit4
import org.json.JSONArray
import org.json.JSONObject
import org.junit.Assert.*
import org.junit.Test
import org.junit.runner.RunWith
import java.util.UUID

@RunWith(AndroidJUnit4::class)
class ReplayIndexTest {
    @Test fun simultaneousExcerptsStayWholeAndOrderedAcrossPages() {
        val ctx=ApplicationProvider.getApplicationContext<Context>()
        val db=Integration.db(ctx)
        val sessions=List(2){UUID.randomUUID().toString()}.sorted()
        val project=UUID.randomUUID().toString()
        val paths=JSONArray("""[["p","same"],["p","other"]]""")
        try {
            for (id in sessions) check(Archive.dir(ctx,id).mkdirs())
            db.transaction { sql ->
                for (n in 500 downTo 0) for (id in sessions.reversed()) {
                    val pos=n*50L
                    val row=evidence(id,pos,pos+40L,1000L+n/100,"S001","hidden text","fixture")
                        .put("project",project).put("kind","idea")
                        .put("topics",if (n%3==0) JSONArray() else paths)
                    db.put(sql,row)
                }
            }
            val q=JSONObject().put("action","replayIndex").put("project",project).put("limit",999)
            val all=mutableListOf<Triple<Long,String,Long>>()
            repeat(2) { number ->
                val p=db.query(q)
                assertFalse(p.toString().contains("hidden text"))
                assertEquals(2,p.getJSONArray("paths").length())
                val rows=p.getJSONArray("rows")
                val keys=p.getJSONArray("keys")
                assertEquals(if (number==0) 512 else 490,rows.length())
                assertEquals(rows.length(),keys.length())
                for (i in 0 until keys.length()) {
                    val k=keys.getJSONArray(i)
                    val row=rows.getJSONArray(i)
                    assertEquals(if (k.getLong(1)%150==0L) 1 else 3,row.length())
                    all.add(Triple(row.getLong(0),k.getString(0),k.getLong(1)))
                }
                assertEquals(number==0,p.getBoolean("more"))
                if (number==0) q.put("after",p.getJSONArray("next")) else assertFalse(p.has("next"))
            }
            assertEquals(1002,all.toSet().size)
            assertEquals(all.sortedWith(compareBy({it.first},{it.second},{it.third})),all)
            q.remove("after")
            q.put("sessionId",sessions[0]).put("from",1001).put("to",1002)
                .put("topic",JSONArray("""["p"]""")).put("decision","pending")
                .put("kind","idea").put("q","hidden")
            assertEquals(67,db.query(q).getJSONArray("rows").length())
            assertEquals(0,db.query(q.put("q","other")).getJSONArray("rows").length())
            assertTrue(runCatching { db.query(q.put("after",JSONArray("[1]"))) }.isFailure)
        } finally {
            sessions.forEach { Archive.delete(ctx,it) }
        }
    }
}
