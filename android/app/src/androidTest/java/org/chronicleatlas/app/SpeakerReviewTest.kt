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
class SpeakerReviewTest {
    private val ctx=ApplicationProvider.getApplicationContext<Context>()
    private val ledger=Integration.db(ctx)
    private fun withSession(test:(String)->Unit) {
        val sid=UUID.randomUUID().toString()
        check(Archive.dir(ctx,sid).mkdirs())
        try {
            ledger.transaction { db ->
                for (i in 0..5) {
                    val row=evidence(sid,i*1000L,i*1000L+700L,100000L+i*1000L,"S001",
                        if(i==0) "w".repeat(799)+"🌿" else "source $i","fixture")
                        .put("overlap",i==2)
                        .put("attribution",if(i==3) "insufficient" else "hypothesis")
                    if(i==4) row.put("candidates",JSONArray(listOf("S001","S003")))
                    ledger.put(db,row)
                }
            }
            test(sid)
        } finally { Archive.delete(ctx,sid) }
        ledger.readableDatabase.rawQuery("SELECT count(*) FROM speaker_rows WHERE s=?",arrayOf(sid)).use {
            assertTrue(it.moveToFirst())
            assertEquals(0,it.getInt(0))
        }
    }
    private fun request(sid:String,action:String)=JSONObject().put("sessionId",sid).put("speaker","S001")
        .put("action",action)
    private fun item(sid:String,i:Int)=JSONObject().put("id",sid+"@"+(1000L*i)+"-"+(1000L*i+700L))
        .put("baseRevision",0).put("startedAt",100000L+i*1000L)
    private fun label(sid:String,vararg indices:Int)=request(sid,"labelSpeaker").put("apply",true)
        .put("label","River").put("rows",JSONArray(indices.map {item(sid,it)}))
    private fun history(sid:String,i:Int)=ledger.history(item(sid,i).put("sessionId",sid)).getJSONArray("items")

    @Test fun selectedRowsKeepSourceAndNeverChangeFutureOrOtherSessions() {
        withSession { sid ->
            withSession { other ->
                val stats=ledger.speakerReview(request(sid,"sessionSpeakers")).getJSONArray("items")
                assertEquals(1,stats.length())
                assertEquals(6,stats.getJSONObject(0).getInt("total"))
                assertEquals(3,stats.getJSONObject(0).getInt("eligible"))
                val first=ledger.speakerReview(request(sid,"speakerRows").put("limit",1))
                assertTrue(first.getBoolean("more"))
                assertTrue(first.getJSONArray("items").getJSONObject(0).getBoolean("truncated"))
                assertEquals(799,first.getJSONArray("items").getJSONObject(0).getString("text").length)
                val req=label(sid,0,1).put("apply",false)
                assertEquals(2,ledger.speakerReview(req).getJSONArray("items").length())
                assertEquals(1,history(sid,0).length())
                assertEquals(2,ledger.speakerReview(req.put("apply",true)).getInt("count"))
                for(i in 0..1) {
                    val history=history(sid,i)
                    val saved=history.getJSONObject(1)
                    assertEquals("S001",saved.getString("originalSpeaker"))
                    assertEquals("River",saved.getString("speaker"))
                    assertEquals(history.getJSONObject(0).getString("text"),saved.getString("text"))
                    assertFalse(saved.getBoolean("verified"))
                }
                assertEquals(1,history(other,0).length())
                assertEquals(1,history(sid,5).length())
                assertTrue(runCatching { ledger.speakerReview(req) }.isFailure)
                val page=ledger.speakerReview(request(sid,"speakerRows")).getJSONArray("items")
                assertEquals("reviewed",page.getJSONObject(0).getString("reason"))
                assertEquals("overlap",page.getJSONObject(2).getString("reason"))
                assertEquals("uncertain",page.getJSONObject(3).getString("reason"))
                assertEquals("conflict",page.getJSONObject(4).getString("reason"))
            }
        }
    }

    @Test fun batchRefusesMixedEvidenceSpoofedLabelsAndStalePreview() {
        withSession { sid ->
            for(i in 2..4) assertTrue(runCatching {ledger.speakerReview(label(sid,0,i))}.isFailure)
            assertTrue(runCatching {ledger.speakerReview(label(sid,0,0))}.isFailure)
            for(name in listOf(" ","unknown","S012","s020","x\u202ey","x\ny")) {
                assertTrue(runCatching {ledger.speakerReview(label(sid,0).put("label",name))}.isFailure)
            }
            val invalid=label(sid,0)
            invalid.getJSONArray("rows").getJSONObject(0).put("startedAt",1L)
            assertTrue(runCatching {ledger.speakerReview(invalid)}.isFailure)
            val batch=label(sid,0,1).put("apply",false)
            ledger.speakerReview(batch)
            ledger.review(item(sid,1).put("sessionId",sid).put("changes",JSONObject().put("verified",true)))
            assertTrue(runCatching {ledger.speakerReview(batch.put("apply",true))}.isFailure)
            assertEquals(1,history(sid,0).length())
            assertTrue(history(sid,1).getJSONObject(1).getBoolean("verified"))
        }
    }
}
