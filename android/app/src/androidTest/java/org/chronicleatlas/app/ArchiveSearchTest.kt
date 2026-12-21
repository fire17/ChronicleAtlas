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

/** Synthetic rows on a disposable runner. No recordings, model download or network. */
@RunWith(AndroidJUnit4::class)
class ArchiveSearchTest {
    @Test fun topicResumesAfterAnExpiredOwnerWithoutDroppingLiveSibling() {
        val ctx = ApplicationProvider.getApplicationContext<Context>()
        val store = Integration.db(ctx)
        val sessions = List(14){UUID.randomUUID().toString()}.sorted()
        val request=JSONObject().put("mode","topics")
        val expected=JSONArray("""[["Branch","Visible"]]""")
        fun page()=ArchiveSearch(ctx,store.readableDatabase).run(request)
        try {
            for (id in sessions) {
                val dir=Archive.dir(ctx,id)
                check(dir.mkdirs())
                Archive.write(dir,JSONObject().put("id",id).put("startedAt",1L)
                    .put("retentionDays",if (id==sessions.last()) 0 else 1))
            }
            store.transaction { sql ->
                for (id in sessions) for (pos in 0L..2L)
                    store.put(sql,evidence(id,pos,pos+1,1L,"S001","sample","fixture").put("topics",expected))
            }
            val first=page()
            assertTrue(first.getBoolean("more"))
            assertEquals(0,first.getJSONArray("paths").length())
            request.put("after",first.getJSONObject("next"))
            val last=page()
            assertEquals(expected.toString(),last.getJSONArray("paths").toString())
            assertFalse(last.getBoolean("more"))
            request.getJSONObject("after").put("sessionId","../")
            assertTrue(runCatching { page() }.isFailure)
        } finally {
            sessions.forEach { if (Archive.dir(ctx,it).isDirectory) Archive.delete(ctx,it) }
        }
    }

    @Test fun cursorBoundedAcrossTiedTimesTopicsEditsAndDeletion() {
        val ctx = ApplicationProvider.getApplicationContext<Context>()
        val store = Integration.db(ctx)
        val sessions = List(2){UUID.randomUUID().toString()}.sorted()
        val first = 1_720_000_000_000L
        val paths = JSONArray("""[["Field","Sky"],["Work","Studio"]]""")
        val other = JSONArray("""[["Workshop","Studio"]]""")
        val key = "אור%_"
        fun run(r:JSONObject) = ArchiveSearch(ctx,store.readableDatabase).run(r)
        fun base() = JSONObject().put("from",first).put("to",first+3)
        try {
            sessions.forEach {
                val dir = Archive.dir(ctx,it)
                check(dir.mkdirs())
                Archive.write(dir,JSONObject().put("id",it).put("startedAt",first))
            }
            store.transaction { sql ->
                for (i in 0 until 320) for (id in sessions) {
                    val offset = i*100L
                    val text = if (i==0) "🪐".repeat(90)+" $key ORBIT "+"x".repeat(400)+"never-in-snippet" else "Orbit"
                    // Separate the two rare matches from the other tied rows.
                    // At one time instant, session sorts before media offset.
                    val wall=if (i==0) first else first+1+i/160
                    store.put(sql,evidence(id,offset,offset+100,wall,"S001",text,"fixture")
                        .put("topics",if (i<10) paths else other)
                        .put("verified",id==sessions[0]).put("words",JSONArray("""[{"text":"private-word"}]""")))
                }
            }
            val q = base().put("q",key+" orbit").put("topic",JSONArray("""["Work"]"""))
            repeat(2) {
                val batch=run(q)
                assertEquals(256,batch.getInt("scanned"))
                assertEquals(0,batch.getJSONArray("items").length())
                assertTrue(batch.getBoolean("more"))
                q.put("after",batch.getJSONArray("next"))
            }
            val last=run(q)
            assertFalse(last.getBoolean("more"))
            assertFalse(last.has("next"))
            assertEquals(128,last.getInt("scanned"))
            val found=last.getJSONArray("items")
            assertEquals(2,found.length())
            assertFalse(last.toString().contains("never-in-snippet"))
            assertFalse(last.toString().contains("private-word"))
            val hit=found.getJSONObject(1)
            assertTrue(hit.getBoolean("verified"))
            assertEquals(sessions[0],hit.getString("sessionId"))
            assertEquals("""["Work","Studio"]""",hit.getJSONArray("path").toString())
            assertTrue(hit.getString("snippet").substring(hit.getInt("match")).startsWith(key))
            assertFalse(hit.getString("snippet").first().isLowSurrogate())
            assertTrue(hit.getBoolean("head") && hit.getBoolean("tail"))
            val lookup=hit.put("mode","resolve")
            assertTrue(run(lookup).getBoolean("valid"))
            val wrong=JSONObject(lookup.toString()).put("startedAt",first+1)
            assertFalse(run(wrong).getBoolean("valid"))
            val today=base().put("from",first+2).put("limit",999)
            val all=mutableListOf<Pair<String,Long>>()
            for (i in 0 until 16) {
                val batch=run(today)
                val items=batch.getJSONArray("items")
                assertEquals(20,items.length())
                for (j in 0 until items.length()) {
                    val item=items.getJSONObject(j)
                    all.add(item.getString("sessionId") to item.getLong("offsetMs"))
                }
                if (i==15) assertFalse(batch.getBoolean("more"))
                else today.put("after",batch.getJSONArray("next"))
            }
            assertEquals(320,all.toSet().size)
            assertEquals(all.sortedWith(compareByDescending<Pair<String,Long>>{it.first}.thenByDescending{it.second}),all)
            val branch=base().put("topic",JSONArray("""["Work"]"""))
            // The first 320 rows are Workshop. An empty slice must preserve
            // continuation to both sessions' Work / Studio descendants.
            val work=mutableListOf<Pair<String,Long>>()
            repeat(3) { slice ->
                val batch=run(branch)
                val items=batch.getJSONArray("items")
                assertEquals(listOf(0,9,11)[slice],items.length())
                for (j in 0 until items.length()) {
                    val item=items.getJSONObject(j)
                    work.add(item.getString("sessionId") to item.getLong("offsetMs"))
                }
                assertEquals(slice<2,batch.getBoolean("more"))
                if (slice<2) branch.put("after",batch.getJSONArray("next"))
            }
            assertEquals(sessions.flatMap { id -> (0..9).map { id to it*100L } }.toSet(),work.toSet())
            assertTrue(run(base().put("q","absent")).getBoolean("more"))
            assertTrue(runCatching { run(base().put("after",JSONArray("[1]"))) }.isFailure)
            assertTrue(runCatching { run(base().put("after",JSONArray("""[5,"../",1]"""))) }.isFailure)
            assertTrue(runCatching { run(base().put("topic",JSONArray("[1]"))) }.isFailure)
            assertTrue(runCatching { run(base().put("q","a".repeat(121))) }.isFailure)

            val topics=run(JSONObject().put("mode","topics"))
            assertTrue(topics.getJSONArray("paths").toString().contains("""["Work","Studio"]"""))
            store.review(JSONObject().put("sessionId",sessions[0]).put("id",hit.getString("id"))
                .put("baseRevision",0).put("changes",JSONObject().put("text","revised")))
            assertFalse(run(lookup).getBoolean("valid"))
            val second=found.getJSONObject(0).put("mode","resolve")
            assertTrue(run(second).getBoolean("valid"))
            Archive.delete(ctx,sessions[1])
            assertFalse(run(second).getBoolean("valid"))
            assertEquals(0,run(q).getJSONArray("items").length())
        } finally {
            sessions.forEach { if (Archive.dir(ctx,it).isDirectory) Archive.delete(ctx,it) }
        }
    }
}
