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
class FacetsTest {
    @Test fun completeTimelineFiltersAndPrefixesSurviveReplayAndEdits() {
        val ctx = ApplicationProvider.getApplicationContext<Context>()
        val db = Integration.db(ctx)
        val id = UUID.randomUUID().toString()
        check(Archive.dir(ctx,id).mkdirs())
        try {
            val source = evidence(id,0L,2000L,1000L,"S001"," preserve me ","fixture")
            db.transaction { sql ->
                db.put(sql,source)
                for (n in 1..115) db.put(sql,evidence(id,3000L*n,3000L*n+1000,
                    1000+3000L*n,"?","text","fixture"))
            }
            val paths=JSONArray("""[["a","b","c"],["aa"],["z"],["z"]]""")
            val edits=JSONObject().put("kind","vision").put("topics",paths).put("project","alpha")
                .put("decision","accepted").put("relevance",0.9)
            val request=JSONObject().put("sessionId",id).put("id",source.getString("id"))
                .put("baseRevision",0).put("changes",edits)
            val edited=db.review(request).getJSONObject("item")
            assertEquals(3,edited.getJSONArray("topics").length())
            assertEquals("human",edited.getString("classification"))
            db.transaction { db.put(it,source) }
            val frame=JSONObject().put("sessionId",id).put("tally",true).put("decision","accepted")
            val first=JSONObject().put("sessionId",id).put("order","asc").put("limit",1)
            assertEquals(0L,db.query(first).getJSONArray("items").getJSONObject(0).getLong("start_ms"))
            assertEquals(3000L,db.query(first.put("offset",1)).getJSONArray("items").getJSONObject(0).getLong("start_ms"))
            val page=db.query(frame)
            assertEquals(116,page.getJSONObject("tally").getInt("all"))
            assertEquals(115,page.getJSONObject("tally").getInt("pending"))
            assertEquals(1,page.getInt("matchedCount"))
            frame.put("topic",JSONArray("""["a","b"]""")).put("project","alpha").put("kind","vision")
            val rolled=db.query(frame,rollup=true)
            assertEquals(1,rolled.getInt("matchedCount"))
            assertEquals(3,rolled.getJSONArray("items").length())
            frame.put("speaker","S001").put("minRelevance",0.9).put("related",JSONArray("""["aa"]"""))
            assertEquals(1,db.query(frame,true).getInt("matchedCount"))
            frame.put("action","replayIndex")
            assertEquals(1,db.query(frame).getJSONArray("rows").length())
            assertEquals(0,db.query(frame.put("related",JSONArray("""["missing"]"""))).getJSONArray("rows").length())
            frame.remove("related")
            assertEquals(0,db.query(frame.put("speaker","S002")).getJSONArray("rows").length())
            frame.remove("speaker")
            assertEquals(0,db.query(frame.put("minRelevance",0.91)).getJSONArray("rows").length())
            frame.remove("minRelevance")
            frame.remove("action")
            frame.put("topic",JSONArray("""["a","bc"]"""))
            assertEquals(0,db.query(frame).getInt("matchedCount"))
            request.put("baseRevision",1).put("changes",JSONObject().put("topics",JSONArray("""[[" "]]""")))
            assertTrue(runCatching { db.review(request) }.isFailure)
            assertEquals(2,db.history(request).getJSONArray("items").length())
            request.put("changes",JSONObject().put("text","different"))
            assertFalse(db.review(request).getJSONObject("item").has("decision"))
            frame.remove("topic")
            val stale=db.query(frame)
            assertEquals(1,stale.getJSONObject("tally").getInt("stale"))
            assertEquals(0,stale.getInt("matchedCount"))
        } finally {
            Archive.delete(ctx,id)
        }
    }
}
