package org.chronicleatlas.app

import android.Manifest
import android.content.Context
import android.os.Build
import android.os.SystemClock
import android.view.ViewGroup
import android.webkit.WebView
import androidx.test.core.app.ActivityScenario
import androidx.test.core.app.ApplicationProvider
import androidx.test.ext.junit.runners.AndroidJUnit4
import androidx.test.rule.GrantPermissionRule
import org.json.JSONObject
import org.junit.After
import org.junit.Assert.*
import org.junit.Before
import org.junit.Rule
import org.junit.Test
import org.junit.runner.RunWith
import java.io.ByteArrayOutputStream
import java.io.File
import java.util.zip.ZipInputStream
import java.nio.ByteBuffer
import java.nio.ByteOrder
import java.util.concurrent.CountDownLatch
import java.util.concurrent.TimeUnit
import kotlin.math.PI
import kotlin.math.sin

@RunWith(AndroidJUnit4::class)
class CaptureTest {
    private val ctx get() = ApplicationProvider.getApplicationContext<Context>()
    @get:Rule val grant: GrantPermissionRule =
        if (Build.VERSION.SDK_INT >= 33) GrantPermissionRule.grant(
            Manifest.permission.RECORD_AUDIO, Manifest.permission.POST_NOTIFICATIONS)
        else GrantPermissionRule.grant(Manifest.permission.RECORD_AUDIO)

    /** ~10x real time sine wave. Does not access the microphone or a prerecorded fixture. */
    private class Tone : AudioInput {
        private var n = 0L
        override fun start() {}
        override fun read(buffer: ByteBuffer, length: Int): Int {
            buffer.order(ByteOrder.LITTLE_ENDIAN)
            for (i in 0 until length step 2) {
                buffer.putShort(i, (sin(2 * PI * 440 * n++ / Adts.RATE) * 12000).toInt().toShort())
            }
            Thread.sleep(4)
            return length
        }
        override fun stop() {}
        override fun release() {}
    }

    private lateinit var screen: ActivityScenario<MainActivity>
    private var originalRetention = 0
    private val created = mutableSetOf<String>()

    @Before fun setup() {
        InputFactory.synthetic = { Tone() }
        originalRetention = Archive.days(ctx)
    }

    private fun launch() {
        screen = openTestScreen()
        awaitReady()
    }

    @After fun cleanup() {
        Capture.command("stop")
        await("capture cleanup") { Capture.status == "idle" }
        if (::screen.isInitialized) screen.finishTestScreen()
        created.forEach { if (Archive.dir(ctx, it).isDirectory) Archive.delete(ctx, it) }
        Archive.setDays(ctx, originalRetention)
        InputFactory.synthetic = null
    }

    private fun await(label: String, condition: () -> Boolean) {
        val deadline = SystemClock.elapsedRealtime() + 35_000L
        do {
            if (condition()) return
            Thread.sleep(150)
        } while (SystemClock.elapsedRealtime() < deadline)
        fail("Timeout waiting for $label. Capture status ${Capture.status}, saved ${Capture.savedMs}.")
    }

    private fun js(expression: String): String {
        var result = ""
        val latch = CountDownLatch(1)
        screen.onActivity { activity ->
            val content = activity.findViewById<ViewGroup>(android.R.id.content)
            val browser = content.findViewWithTag<WebView>("atlas-shell")
            if (browser == null) {
                result = "false"
                latch.countDown()
                return@onActivity
            }
            browser.evaluateJavascript(expression) {
                result = it ?: ""
                latch.countDown()
            }
        }
        check(latch.await(10, TimeUnit.SECONDS)) { "No JavaScript result" }
        return result
    }

    private fun awaitReady() = await("Atlas UI and bridge") {
        js("Boolean(window.AtlasNative && document.querySelector('#main') && " +
            "document.querySelector('#main').children.length && typeof window.atlasEvent === 'function')") == "true"
    }

    private fun call(action: String, vararg args: Pair<String, Any>): JSONObject {
        val request = JSONObject().put("action", action)
        args.forEach { (k, v) -> request.put(k, v) }
        return JSONObject(js("JSON.parse(AtlasNative.call(JSON.stringify($request)))"))
    }

    private fun ok(action: String, vararg args: Pair<String, Any>): JSONObject {
        val result = call(action, *args)
        assertTrue("$action rejected: ${result.optString("error")}", result.getBoolean("ok"))
        return result
    }

    @Test fun bridgeAndForegroundServicePersistAcrossActivityRecreation() {
        launch()
        assertFalse(call("start").getBoolean("ok"))
        assertFalse(call("delete", "id" to "../").getBoolean("ok"))
        assertFalse(call("settings", "retentionDays" to -1).getBoolean("ok"))
        ok("settings", "retentionDays" to 7)
        assertEquals(7, ok("state").getInt("retentionDays"))
        ok("start", "consent" to true)
        await("recording") { Capture.status == "recording" && Capture.savedMs >= 2000 }
        val id = ok("state").getString("id")
        created += id
        assertFalse(call("start", "consent" to true).getBoolean("ok"))
        assertFalse(call("delete", "id" to id).getBoolean("ok"))
        screen.recreate()
        awaitReady()
        assertEquals(id, ok("state").getString("id"))
        await("first automatic rollover") { Capture.savedMs > 32_000 }
        ok("pause")
        await("paused") { Capture.status == "paused" }
        val cursor = Capture.savedMs
        assertEquals(cursor, Capture.elapsedMs)
        Thread.sleep(250)
        assertEquals(cursor, Capture.savedMs)
        ok("resume")
        await("new audio after resume") { Capture.savedMs >= cursor + 2000 }
        ok("stop")
        await("finalized") { Capture.status == "idle" }
        ok("settings", "retentionDays" to 1)
        val rows = ok("list").getJSONArray("sessions")
        val row = (0 until rows.length()).map { rows.getJSONObject(it) }.single { it.getString("id") == id }
        assertEquals(7, row.getInt("retentionDays"))
        assertEquals("completed", row.getString("status"))
        val segments = Archive.segments(ctx, id)
        assertTrue(segments.size >= 3)
        assertEquals(row.getLong("durationMs"), segments.sumOf { it.durationMs })
        assertEquals(row.getLong("bytes"), segments.sumOf { it.file.length() })
        assertEquals(Adts.SEGMENT_FRAMES.toLong(), segments.first().frames)
        for (chunk in segments) {
            val inspected = Adts.inspect(chunk.file)
            assertEquals(inspected.frames, chunk.frames)
            assertEquals(inspected.bytes.toLong(), chunk.file.length())
        }
        verifyTimeline(id, segments)
        ok("play", "id" to id, "offsetMs" to 29_750)
        await("playback crossing a segment boundary") {
            (ok("state").optJSONObject("playback")?.optLong("offsetMs") ?: 0L) >= 30_400L
        }
        ok("pausePlayback")
        assertFalse(ok("state").getJSONObject("playback").getBoolean("playing"))
        ok("delete", "id" to id)
        assertFalse(Archive.dir(ctx, id).exists())
        assertFalse(File(Archive.dir(ctx, id).parentFile, ".$id.deleting").exists())
    }

    private fun verifyTimeline(id: String, segments: List<Segment>) {
        val bytes = ByteArrayOutputStream()
        val raw = ByteArrayOutputStream()
        Timeline.write(bytes, id, segments, true)
        Timeline.write(raw, id, segments, false)
        ZipInputStream(bytes.toByteArray().inputStream()).use { zip ->
            assertEquals("timeline.json", zip.nextEntry.name)
            val manifest = JSONObject(zip.readBytes().toString(Charsets.UTF_8))
            assertEquals("chronicle.timeline.v1", manifest.getString("schema"))
            assertEquals(id, manifest.getString("sessionId"))
            assertEquals(raw.size().toLong(), manifest.getLong("bytes"))
            val rows = manifest.getJSONArray("segments")
            assertEquals(segments.size, rows.length())
            var cursor = 0L
            segments.forEachIndexed { i, chunk ->
                val item = rows.getJSONObject(i)
                assertEquals(cursor, item.getLong("byteOffset"))
                assertEquals(chunk.startedAt, item.getLong("startedAt"))
                assertEquals(chunk.offsetMs, item.getLong("offsetMs"))
                assertEquals(chunk.startFrame, item.getLong("startFrame"))
                cursor += item.getLong("bytes")
            }
            assertEquals(raw.size().toLong(), cursor)
            assertEquals("recording.aac", zip.nextEntry.name)
            assertArrayEquals(raw.toByteArray(), zip.readBytes())
            assertNull(zip.nextEntry)
        }
    }

    @Test fun stopStillWorksWhenTheAudioRouteStalls() {
        launch()
        val starved = CountDownLatch(1)
        val tone = Tone()
        InputFactory.synthetic = {
            object : AudioInput by tone {
                override fun read(buffer: ByteBuffer, length: Int): Int {
                    if (Capture.savedMs < 2000L) return tone.read(buffer, length)
                    starved.countDown()
                    return 0
                }
            }
        }
        ok("start", "consent" to true)
        check(starved.await(20, TimeUnit.SECONDS))
        val id = checkNotNull(Capture.id)
        created += id
        Thread.sleep(300)
        assertEquals("recording", Capture.status)
        ok("stop")
        await("stop during starvation") { Capture.status == "idle" }
        val rows = ok("list").getJSONArray("sessions")
        val row = (0 until rows.length()).map { rows.getJSONObject(it) }.single { it.getString("id") == id }
        assertEquals("completed", row.getString("status"))
        assertTrue(row.getLong("durationMs") >= 2000)
    }

    @Test fun tornFrameRecoveryAndRetention() {
        Archive.setDays(ctx, 1)
        val record = Archive.new(ctx)
        val id = record.getString("id")
        created += id
        val dir = Archive.dir(ctx, id)
        val header = ByteArray(96)
        Adts.header(header, header.size - Adts.HEADER)
        val partial = File(dir, "0000000000000000_1750000000000.part")
        partial.writeBytes(header + header + header.copyOf(43))
        Capture.reset() // process-local ownership is lost, as after process death
        repeat(2) { Archive.maintain(ctx) }
        val segment = Archive.segments(ctx, id).single()
        assertArrayEquals(header + header, segment.file.readBytes())
        val rows = Archive.list(ctx)
        val recovered = (0 until rows.length()).map { rows.getJSONObject(it) }.single { it.getString("id") == id }
        assertTrue(recovered.getBoolean("recovered"))
        assertEquals("interrupted", recovered.getString("status"))
        recovered.put("startedAt", System.currentTimeMillis() - 90_000_000L)
        Archive.write(dir, recovered)
        Archive.maintain(ctx)
        assertFalse(dir.exists())
        assertFalse(File(dir.parentFile, ".$id.deleting").exists())
    }
}
