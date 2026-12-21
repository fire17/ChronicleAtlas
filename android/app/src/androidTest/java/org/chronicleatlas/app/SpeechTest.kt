package org.chronicleatlas.app

import android.Manifest
import android.app.Activity
import android.app.Instrumentation
import android.content.ContentValues
import android.content.Context
import android.content.Intent
import android.content.IntentFilter
import android.os.Build
import android.os.SystemClock
import android.provider.MediaStore
import android.util.Log
import androidx.test.core.app.ApplicationProvider
import androidx.test.ext.junit.runners.AndroidJUnit4
import androidx.test.filters.SdkSuppress
import androidx.test.platform.app.InstrumentationRegistry
import androidx.test.rule.GrantPermissionRule
import org.json.JSONObject
import org.junit.Assert.*
import org.junit.Assume.assumeTrue
import org.junit.Rule
import org.junit.Test
import org.junit.runner.RunWith
import java.nio.ByteBuffer
import java.security.MessageDigest

/** Opt-in synthetic end-to-end test. Fixture is generated only for this job, outside the repository. */
@RunWith(AndroidJUnit4::class)
@SdkSuppress(minSdkVersion = 33)
class SpeechTest {
    @get:Rule val grant: GrantPermissionRule = GrantPermissionRule.grant(
        Manifest.permission.RECORD_AUDIO, Manifest.permission.POST_NOTIFICATIONS)
    private val ctx get() = ApplicationProvider.getApplicationContext<Context>()
    private val start = SystemClock.elapsedRealtime()
    private lateinit var activity: MainActivity

    private class Sample(private val bytes: ByteArray) : AudioInput {
        private var cursor = 0
        @Volatile var consumed = false
        override fun start() {}
        override fun read(buffer: ByteBuffer, length: Int): Int {
            val n = minOf(bytes.size - cursor, length)
            if (n > 0) {
                buffer.put(bytes, cursor, n)
                cursor += n
                if (cursor == bytes.size) consumed = true
                Thread.sleep(5)
                return n
            }
            // Deliver a short tail of digital silence until the test requests stop.
            repeat(length) { buffer.put(it, 0.toByte()) }
            Thread.sleep(42)
            return length
        }
        override fun stop() {}
        override fun release() {}
    }

    private fun report(stage: String, extra: JSONObject = JSONObject()) {
        extra.put("stage", stage).put("elapsedMs", SystemClock.elapsedRealtime() - start)
        Log.i("AtlasSpeech", extra.toString())
        InstrumentationRegistry.getInstrumentation().sendStatus(2,
            android.os.Bundle().apply { putString("stream", "AtlasSpeech $extra\n") })
    }

    private fun until(label: String, seconds: Int = 30, test: () -> Boolean) {
        val deadline = SystemClock.elapsedRealtime() + seconds * 1000L
        var heartbeat = SystemClock.elapsedRealtime() + 25_000L
        while (!test()) {
            val now = SystemClock.elapsedRealtime()
            check(now < deadline) { "Timeout waiting for $label" }
            if (now > heartbeat) {
                report("waiting-$label", JSONObject().put("pending", Integration.db(ctx).pending())
                    .put("modelBytes", VoicePack(ctx).dir.listFiles().orEmpty().sumOf { it.length() }))
                heartbeat = now + 25_000L
            }
            Thread.sleep(125)
        }
    }

    private fun call(action: String, vararg args: Pair<String, Any>): JSONObject {
        val request = JSONObject().put("action", action)
        for ((key, value) in args) request.put(key, value)
        val result = checkNotNull(Integration.call(activity, request))
        assertTrue(result.getBoolean("ok"))
        return result
    }

    private fun install() {
        call("installEngine")
        until("installation", 480) {
            val status = call("engine")
            check(status.optString("state") != "error") { "Voice pack installation failed" }
            status.optString("state") == "ready"
        }
        val manifest = org.json.JSONArray(ctx.assets.open("voicepack.json").bufferedReader().use { it.readText() })
        for (i in 0 until manifest.length()) {
            val item = manifest.getJSONArray(i)
            val file = java.io.File(VoicePack(ctx).dir, item.getString(0))
            assertEquals(item.getLong(1), file.length())
            val digest = MessageDigest.getInstance("SHA-256")
            file.inputStream().buffered().use { input ->
                val block = ByteArray(64 * 1024)
                while (true) {
                    val n = input.read(block)
                    if (n < 0) break
                    digest.update(block, 0, n)
                }
            }
            assertEquals(item.getString(2), digest.digest().joinToString("") { "%02x".format(it.toInt() and 255) })
        }
        report("installed", JSONObject().put("verifiedFiles", manifest.length()))
    }

    @Test fun localSpeechEngine() {
        assumeTrue(InstrumentationRegistry.getArguments().getString("modelTest") == "yes")
        check(Build.HARDWARE in listOf("ranchu", "goldfish") || Build.MODEL.contains("sdk_gphone"))
        check(Archive.list(ctx).length() == 0 && !Integration.enabled(ctx))
        val fixture = ctx.assets.open("fixture.pcm").use { it.readBytes() }
        check(fixture.size in 4*Adts.RATE*2..24*Adts.RATE*2 && fixture.size % 2 == 0)
        val input = Sample(fixture)
        InputFactory.synthetic = { input }
        val screen = openTestScreen()
        var session: String? = null
        try {
            screen.onActivity { activity = it }
            report("begin", JSONObject().put("fixtureMs", fixture.size * 500L / Adts.RATE))
            install()
            val review=InstrumentationRegistry.getArguments().getString("acousticTest")=="yes"
            val initial=call("engine")
            assertEquals("absent",initial.getString("reviewState"))
            assertEquals(review,initial.getBoolean("reviewAvailable"))
            assertTrue(runCatching { call("installReview") }.isFailure)
            if (review) {
                call("installReview","consent" to true)
                until("acoustics",420) {
                    val state=call("engine").getString("reviewState")
                    check(state!="error") { "Acoustic pack installation failed" }
                    state=="ready"
                }
                assertEquals(107_012_128L,java.io.File(VoicePack(ctx,true).dir,"review-q8.gguf").length())
            }
            screen.onActivity {
                check(Capture.begin())
                it.startForegroundService(Intent(it, RecorderService::class.java).setAction("start"))
            }
            until("recording") { Capture.status == "recording" }
            val id = checkNotNull(Capture.id)
            session = id
            until("pcm") { input.consumed }
            check(Capture.command("stop"))
            until("seal") { Capture.status == "idle" }
            val segment = Archive.segments(ctx, id).single()
            report("sealed", JSONObject().put("durationMs", segment.durationMs))
            until("inference", 360) {
                val engine = call("engine")
                check(engine.getString("state") == "ready") { "Inference engine failed" }
                val done = Integration.db(ctx).readableDatabase.rawQuery(
                    "SELECT done FROM segments WHERE s=?", arrayOf(id)).use {
                    if (it.moveToFirst()) it.getInt(0) else 0
                }
                check(done != 2) { "Segment failed to decode" }
                done == 1
            }
            val result = call("query", "sessionId" to id, "from" to segment.startedAt,
                "to" to segment.startedAt + segment.durationMs).getJSONArray("items")
            check(result.length() > 0) { "No speech intervals returned" }
            val items = (0 until result.length()).map { result.getJSONObject(it) }
            val nonempty = items.filter { it.getString("text").isNotBlank() }
            check(nonempty.isNotEmpty()) { "No ASR text returned" }
            for (item in items) {
                val begin = item.getLong("start_ms")
                val end = item.getLong("end_ms")
                assertEquals(id, item.getString("sessionId"))
                assertFalse(item.getBoolean("verified"))
                assertEquals("asr", item.getString("source"))
                assertTrue(begin >= 0 && begin < end && end <= segment.durationMs)
                assertEquals(segment.startedAt + begin, item.getLong("startedAt"))
                assertEquals(segment.startedAt + end, item.getLong("endAt"))
            }
            val timed=nonempty.filter { it.has("words") }
            val count=timed.sumOf { it.getJSONArray("words").length() }
            report("alignment",JSONObject().put("windows",nonempty.size).put("wordRows",timed.size)
                .put("wordCount",count).put("decoderBytes",java.io.File(VoicePack(ctx).dir,"decoder.onnx").length()))
            assertTrue("Timing missing on two English phrases",count>=8)
            for (row in timed) {
                assertEquals("whisper-dtw-base-v1",row.getString("timing"))
                val pieces=row.getJSONArray("words")
                val words=(0 until pieces.length()).map { pieces.getJSONObject(it) }
                assertEquals(row.getString("text"),words.joinToString("") { it.getString("text") })
                var last=row.getLong("start_ms")
                for (w in words) {
                    val a=w.getLong("start_ms")
                    val b=w.getLong("end_ms")
                    assertTrue(a>=last && b>a && b<=row.getLong("end_ms"))
                    if (w.getLong("overlap_ms")>0L) assertEquals("unknown",w.getString("speaker"))
                    last=b
                }
            }
            for (item in items) {
                assertFalse(item.optBoolean("reviewFallback"))
                assertEquals(review,item.optBoolean("acousticReview"))
                if (item.optBoolean("overlap")) assertEquals("unknown",item.getString("speaker"))
            }
            if (review) {
                assertFalse(call("engine").getBoolean("reviewFallback"))
                assertTrue(items.all { it.getString("model").contains("nemotron-3-q8") })
                // The client accepts only same-UID replies from a different process.
                report("reviewed",JSONObject().put("spans",items.size)
                    .put("overlapWarnings",items.count { it.optBoolean("overlap") }))
                call("removeReview")
                until("review-removal",90) { !VoicePack(ctx,true).dir.exists() }
                assertEquals("absent",call("engine").getString("reviewState"))
                assertTrue(VoicePack(ctx).ready())
            }
            val term = nonempty.first().getString("text").trim().take(8)
            assertTrue(call("query","sessionId" to id,"q" to term).getJSONArray("items").length() > 0)
            report("transcribed", JSONObject().put("intervals", items.size).put("decoded", nonempty.size)
                .put("characters", nonempty.sumOf { it.getString("text").length })
                .put("distinctVoiceLabels", items.map { it.getString("speaker") }.filter { it != "unknown" }.distinct().size)
                .put("unknown", items.count { it.getString("speaker") == "unknown" }))
            verifyExport(id, items)
            Archive.delete(ctx, id)
            assertEquals(0, call("query","sessionId" to id).getJSONArray("items").length())
            assertTrue(Integration.db(ctx).load(id).profiles.isEmpty())
            assertEquals(0, Integration.db(ctx).pending())
            assertFalse(Archive.dir(ctx,id).exists())
            call("removeEngine")
            until("model-removal",60) { !VoicePack(ctx).dir.exists() }
            report("passed")
        } finally {
            Capture.command("stop")
            until("cleanup") { Capture.status == "idle" }
            session?.let { if (Archive.dir(ctx,it).exists()) Archive.delete(ctx,it) }
            if (Integration.enabled(ctx)) call("removeEngine")
            screen.finishTestScreen()
            InputFactory.synthetic = null
        }
    }

    /** Substitute a pending, private MediaStore item for the system picker result. */
    private fun verifyExport(id: String, items: List<JSONObject>) {
        val instrumentation = InstrumentationRegistry.getInstrumentation()
        val resolver = ctx.contentResolver
        val uri = checkNotNull(resolver.insert(MediaStore.Downloads.EXTERNAL_CONTENT_URI, ContentValues().apply {
            put(MediaStore.MediaColumns.DISPLAY_NAME, "atlas-synthetic-test.jsonl")
            put(MediaStore.MediaColumns.MIME_TYPE,"application/octet-stream")
            put(MediaStore.MediaColumns.IS_PENDING,1)
        }))
        val filter = IntentFilter(Intent.ACTION_CREATE_DOCUMENT).apply {
            addCategory(Intent.CATEGORY_OPENABLE)
            addDataType("application/octet-stream")
        }
        val monitor = instrumentation.addMonitor(filter, Instrumentation.ActivityResult(
            Activity.RESULT_OK, Intent().setData(uri)), true)
        try {
            call("exportEvidence","id" to id)
            until("export") {
                // The picker can return before the writer first opens the pending MediaStore file.
                monitor.hits > 0 && try {
                    resolver.openInputStream(uri)?.bufferedReader()?.use { stream ->
                        val lines=stream.readLines()
                        lines.size==items.size && lines.lastOrNull()?.endsWith("}")==true
                    }==true
                } catch (_:java.io.FileNotFoundException) {
                    false
                }
            }
            val exported = checkNotNull(resolver.openInputStream(uri)).bufferedReader().use {
                it.readLines().map { line -> JSONObject(line) }
            }
            val expected = items.associate { it.getString("id") to it.getString("text") }
            assertEquals(expected, exported.associate { it.getString("id") to it.getString("text") })
            val words=items.associate { it.getString("id") to it.optJSONArray("words")?.toString() }
            assertEquals(words,exported.associate { it.getString("id") to it.optJSONArray("words")?.toString() })
            report("exported",JSONObject().put("lines", exported.size))
        } finally {
            instrumentation.removeMonitor(monitor)
            resolver.delete(uri, null, null)
        }
    }
}
