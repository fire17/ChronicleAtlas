package org.chronicleatlas.app

import android.content.Context
import androidx.test.core.app.ApplicationProvider
import androidx.test.ext.junit.runners.AndroidJUnit4
import java.util.UUID
import org.json.JSONArray
import org.json.JSONObject
import org.junit.Assert.*
import org.junit.Test
import org.junit.runner.RunWith

@RunWith(AndroidJUnit4::class)
class SpeakerTurnsTest {
    private fun turn(start:Int,label:String)=JSONObject().put("start",start).put("speaker",label)
    private fun pair(at:Int,label:String="B")=JSONArray().put(turn(0,"A")).put(turn(at,label))
    private fun changes(turns:JSONArray)=JSONObject().put("speakerTurns",turns)

    @Test fun boundariesPreserveAllOriginalCodeUnits() {
        val text="  שָׁלוֹם، \u00a0🪐   “טוֹב?”\r\nتمام"
        val row=JSONObject().put("text",text)
        val turns=pair(text.indexOf("🪐")).put(turn(text.indexOf("“"),"א")).put(turn(text.indexOf("تمام"),"A"))
        SpeakerTurns.edit(row,changes(turns))
        assertEquals(text,row.getString("text"))
        assertEquals(turns.toString(),row.getJSONArray("speakerTurns").toString())
        assertEquals("unknown",row.getString("speaker"))
        fun blocked(t:String,a:JSONArray){
            val current=JSONObject().put("text",t)
            assertTrue(runCatching { SpeakerTurns.edit(current,changes(a)) }.isFailure)
            assertFalse(current.has("speakerTurns"))
        }
        for (i in text.indices) {
            if (i !in listOf(text.indexOf("🪐"),text.indexOf("“"),text.indexOf("تمام"))) blocked(text,pair(i))
        }
        for (s in listOf("،עוד","?","\u05b0ב","\u200dב","\u202eב","\udc00","\ud800")) blocked("A $s",pair(2))
        for (label in listOf("A","S123","s001","UNKNOWN",""," B","B ","B\nC","B\u202dC","B\u2069","\u200b","🪐".repeat(41)))
            blocked("A B",pair(2,label))
        blocked("A B",JSONArray().put(turn(0,"A")))
        blocked("A B",JSONArray().put(turn(1,"A")).put(turn(2,"B")))
        blocked("A B",pair(2).put(turn(2,"C")))
        blocked("A B C",pair(4).put(turn(2,"C")))
        blocked("A B",pair(2).also { it.getJSONObject(1).put("start",2.5) })
        blocked("A B",pair(2).also { it.getJSONObject(1).put("start","2") })
        blocked("A B",pair(2).also { it.getJSONObject(1).put("extra","unexpected") })
        blocked("A ".repeat(17),JSONArray((0..16).map { turn(it*2,"V$it") }))
        blocked("— A",pair(2))
    }

    @Test fun reviewedPartitionIsVersionedAndNeverEnrolled() {
        val ctx=ApplicationProvider.getApplicationContext<Context>()
        val store=Integration.db(ctx)
        val session=UUID.randomUUID().toString()
        val row=evidence(session,250L,550L,1730000000000L,"S001","Moon Mars","fixture")
            .put("attribution","hypothesis").put("timing","window")
            .put("words",JSONArray("""[{"text":"Moon","speaker":"S001"},{"text":" Mars","speaker":"S001"}]"""))
        val dir=Archive.dir(ctx,session)
        val key=JSONObject().put("id",row.getString("id")).put("sessionId",session)
        fun edit(revision:Int,edit:JSONObject)=store.review(JSONObject(key.toString()).put("baseRevision",revision).put("changes",edit))
        fun bulk()=store.speakerReview(JSONObject().put("sessionId",session).put("speaker","S001")
            .put("action","speakerRows")).getJSONArray("items").getJSONObject(0)
        try {
            check(dir.mkdirs())
            Archive.write(dir,JSONObject().put("id",session).put("startedAt",1730000000000L))
            store.transaction { sql -> store.put(sql,row) }
            assertTrue(bulk().getBoolean("eligible"))
            val pair=pair(5,"ב")
            val revised=edit(0,changes(pair)).getJSONObject("item")
            assertEquals("S001",revised.getString("originalSpeaker"))
            assertEquals("user_turns",revised.getString("attribution"))
            assertFalse(revised.getBoolean("verified"))
            assertFalse(bulk().getBoolean("eligible"))
            for (name in listOf("text","id","offsetMs","start_ms","end_ms","startedAt","endAt","timing","words"))
                assertEquals(row.get(name).toString(),revised.get(name).toString())
            assertFalse(edit(0,changes(pair)).getBoolean("ok"))
            for (change in listOf(JSONObject().put("speaker","X"),JSONObject().put("text","replacement"),
                changes(pair).put("speaker","Y"),changes(pair).put("text","replacement"))) {
                assertTrue(runCatching { edit(1,change) }.isFailure)
            }
            val jsonl=store.readableDatabase.rawQuery("SELECT payload FROM evidence WHERE s=?",arrayOf(session)).use {
                assertTrue(it.moveToFirst()); it.getString(0)
            }
            val imported=JSONObject().put("text",row.getString("text"))
            SpeakerTurns.attachImported(JSONObject(jsonl),imported)
            assertEquals(pair.toString(),imported.getJSONArray("speakerTurns").toString())
            assertEquals("imported_turns",imported.getString("attribution"))
            assertTrue(runCatching { SpeakerTurns.attachImported(JSONObject(jsonl).put("speaker","S001"),imported) }.isFailure)
            assertTrue(runCatching { SpeakerTurns.attachImported(JSONObject(jsonl).put("text","Mars"),imported) }.isFailure)
            val clear=edit(1,changes(JSONArray())).getJSONObject("item")
            assertFalse(clear.has("speakerTurns"))
            assertEquals("unknown",clear.getString("speaker"))
            assertTrue(edit(2,JSONObject().put("text","Planet")).getBoolean("ok"))
            val history=store.history(key).getJSONArray("items")
            assertEquals(4,history.length())
            assertEquals("S001",history.getJSONObject(0).getString("speaker"))
            assertEquals(pair.toString(),history.getJSONObject(1).getJSONArray("speakerTurns").toString())
        } finally {
            if (dir.isDirectory) Archive.delete(ctx,session)
        }
    }
}
