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
import androidx.test.core.app.ActivityScenario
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
        val screen = ActivityScenario.launch(MainActivity::class.java)
        var session: String? = null
        try {
            screen.onActivity { activity = it }
            report("begin", JSONObject().put("fixtureMs", fixture.size * 500L / Adts.RATE))
            install()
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
            screen.close()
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
                monitor.hits > 0 && resolver.openInputStream(uri)?.bufferedReader()?.use {
                    it.readLines().size == items.size
                } == true
            }
            val exported = checkNotNull(resolver.openInputStream(uri)).bufferedReader().use {
                it.readLines().map { line -> JSONObject(line) }
            }
            val expected = items.associate { it.getString("id") to it.getString("text") }
            assertEquals(expected, exported.associate { it.getString("id") to it.getString("text") })
            report("exported",JSONObject().put("lines", exported.size))
        } finally {
            instrumentation.removeMonitor(monitor)
            resolver.delete(uri, null, null)
        }
    }
}
