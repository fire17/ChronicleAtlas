package org.chronicleatlas.app

import android.content.Context
import androidx.test.core.app.ApplicationProvider
import androidx.test.ext.junit.runners.AndroidJUnit4
import org.json.JSONObject
import org.junit.Assert.*
import org.junit.Test
import org.junit.runner.RunWith
import java.util.UUID

@RunWith(AndroidJUnit4::class)
class ReviewTest {
    @Test fun reviewIsVersionedAndDeletionPurgesAllVersions() {
        val context = ApplicationProvider.getApplicationContext<Context>()
        val db = Integration.db(context)
        val id = UUID.randomUUID().toString()
        val folder = Archive.dir(context,id)
        check(folder.mkdirs())
        try {
            val raw = evidence(id,0L,2000L,1700000000000L,"S001"," exact source ","fixture")
            db.transaction { db.put(it,raw) }
            val request = JSONObject().put("sessionId",id).put("id",raw.getString("id"))
                .put("baseRevision",0).put("changes",JSONObject().put("verified",true).put("speaker","A"))
            assertTrue(db.review(request).getJSONObject("item").getBoolean("verified"))
            assertFalse(db.review(request).getBoolean("ok"))
            request.put("baseRevision",1).put("changes",JSONObject().put("text","Edited").put("project","Map"))
            val edited = db.review(request).getJSONObject("item")
            assertEquals(" exact source ",edited.getString("originalText"))
            assertEquals("S001",edited.getString("originalSpeaker"))
            assertFalse(edited.getBoolean("verified"))
            assertEquals("Map",edited.getString("project"))
            val history = db.history(request).getJSONArray("items")
            assertEquals(3,history.length())
            assertEquals(" exact source ",history.getJSONObject(0).getString("text"))
            assertEquals("Edited",history.getJSONObject(2).getString("text"))
            assertEquals(1,db.query(request.put("q","edited")).getJSONArray("items").length())
            request.put("baseRevision",2).put("changes",JSONObject().put("id","replacement"))
            assertTrue(runCatching { db.review(request) }.isFailure)
            assertEquals(3,db.history(request).getJSONArray("items").length())
        } finally {
            Archive.delete(context,id)
        }
        for (table in listOf("paths","facets","evidence","versions","centroid","segments")) {
            db.readableDatabase.rawQuery("SELECT count(*) FROM $table WHERE s=?",arrayOf(id)).use {
                assertTrue(it.moveToFirst())
                assertEquals(0,it.getInt(0))
            }
        }
    }
}
