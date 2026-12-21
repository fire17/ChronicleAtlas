package org.chronicleatlas.app

import android.Manifest
import android.app.NotificationManager
import android.app.PendingIntent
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
import java.util.zip.CRC32
import java.util.zip.ZipEntry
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
    private var originalProfile = RecordingProfile()
    private val created = mutableSetOf<String>()

    @Before fun setup() {
        InputFactory.synthetic = { Tone() }
        originalRetention = Archive.days(ctx)
        originalProfile = Archive.profile(ctx)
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
        Archive.configure(ctx, JSONObject().put("retentionDays", originalRetention)
            .put("segmentSeconds", originalProfile.segmentSeconds)
            .put("bitrateKbps", originalProfile.bitrateKbps).put("quietCuts",originalProfile.quietCuts))
        InputFactory.synthetic = null
        InputFactory.availableBytes = null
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
        assertEquals("verified", AudioIntegrity.audit(ctx, id).getString("state"))
        assertEquals("checking", ok("auditRecording", "id" to id).getString("state"))
        fun stats(): JSONObject {
            lateinit var result: JSONObject
            screen.onActivity { result = it.playbackProgress() }
            assertEquals("Transient decoder error $result",0L,result.getLong("failures"))
            return result
        }
        fun advancing(wanted: Long): Boolean {
            val player = ok("state").optJSONObject("playback")
            val values = stats()
            check(player != null && player.optBoolean("playing")) { "Playback stopped early $values" }
            return player.getLong("offsetMs") >= wanted
        }
        ok("play", "id" to id, "offsetMs" to 29_750)
        await("playback crossing a segment boundary") { advancing(30_400L) }
        val crossing = stats()
        assertTrue("No decoder rollover $crossing",crossing.getInt("boundaries") >= 1)
        assertTrue("Output cursor did not cross boundary $crossing",
            crossing.getLong("presented") >= 650L*Adts.RATE/1000)
        ok("pausePlayback")
        assertFalse(ok("state").getJSONObject("playback").getBoolean("playing"))
        val boundary = segments[1].offsetMs
        // Superseded scrubs must not start playing after the last selected position.
        for (target in listOf(0L,boundary+1,boundary)) ok("play","id" to id,"offsetMs" to target)
        await("play from the exact segment timestamp") { advancing(boundary+250) }
        ok("pausePlayback")
        // A seek closer to the end than the output buffer still has to play and drain.
        ok("play","id" to id,"offsetMs" to row.getLong("durationMs")-125)
        await("short tail drain") { stats().getString("phase") == "ended" }
        val tail = stats()
        assertTrue("Empty tail $tail",tail.getLong("presented") >= 120L*Adts.RATE/1000)
        assertEquals(tail.getLong("submitted"),tail.getLong("presented"))
        assertTrue(ok("state").getBoolean("clipPlayback"))
        for (bad in listOf(-1,0,22_001,3.5,"100")) {
            assertFalse(call("play","id" to id,"offsetMs" to 0,"endMs" to bad).getBoolean("ok"))
        }
        // The first clip crosses two files. The second starts exactly at
        // the rounded-down millisecond timestamp of the first frame in file 2.
        for (start in listOf(boundary-310,boundary)) {
            val end=boundary+121
            ok("play","id" to id,"offsetMs" to start,"endMs" to end)
            await("bounded review playback") { stats().getString("phase")=="ended" }
            val clipped=stats()
            val first=if(start==boundary) segments[1].startFrame*Adts.SAMPLES else start*Adts.RATE/1000
            assertEquals(end*Adts.RATE/1000-first,clipped.getLong("submitted"))
            assertEquals(clipped.getLong("submitted"),clipped.getLong("presented"))
            if(start<boundary) assertTrue(clipped.getInt("boundaries")>=1)
        }
        ok("delete", "id" to id)
        assertFalse(Archive.dir(ctx, id).exists())
        assertFalse(File(Archive.dir(ctx, id).parentFile, ".$id.deleting").exists())
    }

    @Test fun unsupportedInputRatesAreClosedAndPermissionDenialIsNeverRetried() {
        val denied = mutableListOf<Int>()
        val input = Microphone { rate -> denied.add(rate); throw SecurityException() }
        assertTrue(runCatching { input.start() }.exceptionOrNull() is SecurityException)
        assertEquals(listOf(24_000),denied)
        input.release()

        launch()
        for (accepted in listOf(48_000,44_100)) {
            val attempted = mutableListOf<Int>()
            val released = mutableListOf<Int>()
            val exhausted = CountDownLatch(1)
            val samples = accepted*2+777
            InputFactory.synthetic = {
                Microphone { rate ->
                    attempted.add(rate)
                    if (rate == Adts.RATE) throw UnsupportedOperationException()
                    object : AudioInput {
                        private var cursor = 0
                        override val sourceRate = rate
                        override fun start() { check(rate == accepted) }
                        override fun read(buffer: ByteBuffer,length: Int): Int {
                            if (cursor == samples) { exhausted.countDown(); return 0 }
                            val n = minOf(701,length/2,samples-cursor)
                            buffer.order(ByteOrder.nativeOrder())
                            repeat(n) { i ->
                                val sample = (sin(2*PI*997*cursor++/rate)*8192).toInt().toShort()
                                buffer.putShort(i*2,sample)
                            }
                            return n*2
                        }
                        override fun stop() {}
                        override fun release() { released.add(rate) }
                    }
                }
            }
            ok("start","consent" to true)
            assertTrue(exhausted.await(15,TimeUnit.SECONDS))
            val id = checkNotNull(Capture.id)
            created += id
            ok("stop")
            await("converted input finalization") { Capture.status == "idle" }
            val route = if (accepted == 48_000) listOf(48_000) else listOf(48_000,44_100)
            assertEquals(listOf(24_000)+route,attempted)
            assertEquals(route,released)
            val audit = AudioIntegrity.audit(ctx,id)
            val observed = audit.getJSONObject("inputSignal")
            val expected = samples.toLong()*Adts.RATE/accepted
            assertEquals("verified",audit.getString("state"))
            assertEquals(accepted,observed.getJSONArray("sourceRatesHz").getInt(0))
            assertEquals(expected,observed.getLong("convertedSamples"))
            assertEquals(expected,observed.getLong("inputSamples"))
            assertEquals(0L,observed.getLong("zeroPacketSamples"))
        }
    }

    @Test fun notificationControlsCannotBeReplayedAgainstANewerRecording() {
        launch()
        val manager = checkNotNull(ctx.getSystemService(NotificationManager::class.java))
        fun button(label: Int): PendingIntent {
            var result: PendingIntent? = null
            await("notification control") {
                result = manager.activeNotifications.firstOrNull { it.id == 1 }
                    ?.notification?.actions.orEmpty()
                    .firstOrNull { it.title.toString() == ctx.getString(label) }?.actionIntent
                result != null
            }
            return checkNotNull(result)
        }
        ok("start","consent" to true)
        await("first controlled session") { Capture.status == "recording" && Capture.savedMs > 0 }
        created += checkNotNull(Capture.id)
        val stop = button(R.string.stop)
        button(R.string.pause).send()
        await("notification pause") { Capture.status == "paused" }
        val cursor = Capture.savedMs
        button(R.string.resume).send()
        await("notification resume") { Capture.status == "recording" && Capture.savedMs > cursor }
        stop.send()
        await("notification stop") { Capture.status == "idle" }

        ok("start","consent" to true)
        await("second controlled session") { Capture.status == "recording" && Capture.savedMs > 0 }
        val next = checkNotNull(Capture.id)
        created += next
        val current = button(R.string.stop)
        assertTrue(runCatching { stop.send() }.exceptionOrNull() is PendingIntent.CanceledException)
        Thread.sleep(200)
        assertEquals(next,Capture.id)
        assertEquals("recording",Capture.status)
        current.send()
        await("current notification stop") { Capture.status == "idle" }
    }

    private fun verifyTimeline(id: String, segments: List<Segment>) {
        val bytes = ByteArrayOutputStream()
        val raw = ByteArrayOutputStream()
        Timeline.write(bytes, id, segments, true)
        Timeline.write(raw, id, segments, false)
        ZipInputStream(bytes.toByteArray().inputStream()).use { zip ->
            val index = zip.nextEntry
            assertEquals("timeline.json", index.name)
            assertEquals(ZipEntry.DEFLATED, index.method)
            val json = zip.readBytes()
            assertEquals(CRC32().apply { update(json) }.value, index.crc)
            val manifest = JSONObject(json.toString(Charsets.UTF_8))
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
            val media = zip.nextEntry
            assertEquals("recording.aac", media.name)
            assertEquals(ZipEntry.STORED, media.method)
            val audio = zip.readBytes()
            assertEquals(CRC32().apply { update(audio) }.value, media.crc)
            assertEquals(raw.size().toLong(), media.size)
            assertEquals(media.size, media.compressedSize)
            assertArrayEquals(raw.toByteArray(), audio)
            assertNull(zip.nextEntry)
        }
    }

    @Test fun profileEditsAreAtomicAndApplyOnlyToNewSessions() {
        launch()
        ok("settings", "retentionDays" to 7, "segmentSeconds" to 10, "bitrateKbps" to 32, "quietCuts" to false)
        assertFalse(call("settings","retentionDays" to 1,"quietCuts" to "true").getBoolean("ok"))
        assertFalse(ok("state").getBoolean("quietCuts"))
        assertFalse(call("settings", "retentionDays" to 1, "bitrateKbps" to 31).getBoolean("ok"))
        assertFalse(call("settings", "segmentSeconds" to 10.5).getBoolean("ok"))
        assertEquals(7, ok("state").getInt("retentionDays"))
        assertEquals(32, ok("state").getInt("bitrateKbps"))
        ok("start", "consent" to true)
        await("short rollover") { Capture.savedMs > 11_000 }
        val id = checkNotNull(Capture.id)
        created += id
        ok("pause")
        await("paused profile") { Capture.status == "paused" }
        val cursor = Capture.savedMs
        ok("settings","quietCuts" to true)
        ok("settings", "bitrateKbps" to 64)
        ok("settings", "segmentSeconds" to 15)
        assertEquals(7, ok("state").getInt("retentionDays"))
        assertEquals(64, ok("state").getInt("bitrateKbps"))
        assertEquals(15, ok("state").getInt("segmentSeconds"))
        assertTrue(ok("state").getBoolean("quietCuts"))
        ok("resume")
        await("resumed short rollover") { Capture.savedMs > cursor + 11_000 }
        ok("stop")
        await("profile finalization") { Capture.status == "idle" }
        val rows = ok("list").getJSONArray("sessions")
        val row = (0 until rows.length()).map { rows.getJSONObject(it) }.single { it.getString("id") == id }
        assertEquals(10, row.getInt("segmentSeconds"))
        assertEquals(32, row.getInt("bitrateKbps"))
        assertFalse(row.getBoolean("quietCuts"))
        val chunks = Archive.segments(ctx, id)
        assertEquals(234L, chunks.first().frames)
        assertEquals(234L, chunks.first { it.offsetMs == cursor }.frames)
        assertTrue(chunks.all { it.frames in 1L..234L })
        ok("start", "consent" to true)
        await("new profile") { Capture.savedMs > 16_000L }
        val next = checkNotNull(Capture.id)
        created += next
        ok("stop")
        await("new profile finalization") { Capture.status == "idle" }
        val later = Archive.segments(ctx, next)
        assertEquals(352L, later.first().frames)
        val firstRate = chunks.first().file.length() / chunks.first().durationMs.toDouble()
        val laterRate = later.first().file.length() / later.first().durationMs.toDouble()
        assertTrue("Changing AAC bitrate did not change encoded density", laterRate > firstRate * 1.2)
    }

    @Test fun quietCutsUseInputPeaksAcrossRealCodecBuffering() {
        InputFactory.synthetic = {
            val tone = Tone()
            object : AudioInput by tone {
                private var frame = 0
                override fun read(buffer: ByteBuffer, length: Int): Int {
                    val count = tone.read(buffer,length)
                    if (++frame in 166..192) for (i in 0 until count) buffer.put(i,0)
                    return count
                }
            }
        }
        launch()
        ok("settings","segmentSeconds" to 10,"quietCuts" to true)
        ok("start","consent" to true)
        await("quiet and loud intervals") { Capture.elapsedMs > 19_500 }
        val id = checkNotNull(Capture.id)
        created += id
        ok("stop")
        await("quiet boundary stop") { Capture.status == "idle" }
        val parts = Archive.segments(ctx,id)
        assertEquals(176L,parts[0].frames)
        assertEquals(234L,parts[1].frames)
        assertTrue(parts.all { it.frames in 1..234L })
        assertTrue(checkNotNull(Archive.read(Archive.dir(ctx,id))).getBoolean("quietCuts"))
        assertEquals("verified",AudioIntegrity.audit(ctx,id).getString("state"))
    }

    @Test fun enablingAnalysisMidRunCannotReachBufferedAudio() {
        org.junit.Assume.assumeTrue(Build.HARDWARE in setOf("ranchu","goldfish") || Build.MODEL.contains("sdk_gphone"))
        org.junit.Assume.assumeTrue(!Integration.enabled(ctx) && Archive.list(ctx).length() == 0 &&
            !VoicePack(ctx).ready() && Integration.db(ctx).pending() == 0)
        launch()
        ok("settings","segmentSeconds" to 10,"quietCuts" to false)
        ok("start","consent" to true)
        await("initial disabled capture") { Capture.elapsedMs > 1000 }
        val id = checkNotNull(Capture.id)
        created += id
        try {
            // Install no model and start no network job. The durable ledger is enough to inspect scope.
            AnalysisGrant.enable(ctx)
            assertNull(AnalysisGrant.forRecording(ctx))
            assertTrue(ok("state").getBoolean("analysisWaitingForResume"))
            await("two disabled segments") { Capture.elapsedMs > 21000 }
            ok("pause")
            await("permission pause") { Capture.status == "paused" }
            assertFalse(ok("state").getBoolean("analysisWaitingForResume"))
            assertEquals(0,Integration.db(ctx).pending())
            val before = checkNotNull(Archive.read(Archive.dir(ctx,id)))
            assertFalse(before.has("analysisGrant") || before.has("analysisFromFrame"))
            val cursor = Capture.savedMs
            ok("resume")
            await("fresh encoder") { Capture.status == "recording" && Capture.elapsedMs > cursor+11000 }
            assertEquals(checkNotNull(AnalysisGrant.active(ctx)),AnalysisGrant.forRecording(ctx))
            assertFalse(ok("state").getBoolean("analysisWaitingForResume"))
            await("newly permitted recording") { Integration.db(ctx).pending() > 0 }
            ok("stop")
            await("granted stop") { Capture.status == "idle" }
            Integration.db(ctx).readableDatabase.rawQuery(
                "SELECT min(pos) FROM segments WHERE s=?",arrayOf(id)).use {
                assertTrue(it.moveToFirst() && !it.isNull(0))
                assertEquals(cursor,it.getLong(0))
            }
        } finally {
            check(AnalysisGrant.disable(ctx))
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
        check(Capture.command("stop"))
        await("stop during starvation") { Capture.status == "idle" }
        val rows = ok("list").getJSONArray("sessions")
        val row = (0 until rows.length()).map { rows.getJSONObject(it) }.single { it.getString("id") == id }
        assertEquals("completed", row.getString("status"))
        assertTrue(row.getLong("durationMs") >= 2000)
    }

    @Test fun sourceAuditDetectsChangedPayloadWithAnIntactHeader() {
        val row = Archive.new(ctx)
        val id = row.getString("id")
        created += id
        val source = ByteArray(96)
        Adts.header(source, source.size - Adts.HEADER)
        val journal = Journal(ctx, row)
        journal.append(source, source.size, row.getLong("startedAt"))
        journal.finish()
        Capture.reset()
        assertEquals("verified", AudioIntegrity.audit(ctx,id).getString("state"))
        val target = Archive.segments(ctx, id).single().file
        source[source.lastIndex] = 42
        target.writeBytes(source) // test fixture only, generated above
        assertEquals(1L, Adts.inspect(target).frames)
        val report = AudioIntegrity.audit(ctx,id)
        assertEquals("damaged", report.getString("state"))
        assertEquals(1, report.getInt("corruptSegments"))
        assertArrayEquals(source, target.readBytes())
    }

    @Test fun lowStorageStopsAtASyncedBoundaryWithoutLosingThePrefix() {
        launch()
        InputFactory.availableBytes = 0L
        assertFalse(call("start", "consent" to true).getBoolean("ok"))
        InputFactory.availableBytes = null
        ok("start", "consent" to true)
        await("recording") { Capture.status == "recording" && Capture.savedMs > 0 }
        val id = checkNotNull(Capture.id)
        created += id
        val safe = Capture.savedMs
        InputFactory.availableBytes = Capture.RESERVE_BYTES - 1
        await("reserve stop") { Capture.status == "idle" }
        InputFactory.availableBytes = null
        val report = AudioIntegrity.audit(ctx, id)
        assertEquals("low_storage", report.getString("stopReason"))
        assertTrue(report.getJSONObject("inputSignal").getBoolean("checkpointOnly"))
        assertTrue(report.getLong("durationMs") >= safe)
        assertEquals(0, report.getInt("gaps"))
        assertEquals(0, report.getInt("corruptSegments"))
    }

    @Test fun deadInputReopensOnceAndPreservesRouteEvidence() {
        launch()
        val openings = java.util.concurrent.atomic.AtomicInteger()
        InputFactory.synthetic = {
            val tone = Tone()
            val attempt = openings.incrementAndGet()
            object : AudioInput by tone {
                private var checks = 0
                override fun routeId() = if (checks++ < 1) 7 else 9
                override fun read(buffer: ByteBuffer, length: Int): Int {
                    if (attempt == 1 && Capture.savedMs >= 2000L)
                        return android.media.AudioRecord.ERROR_DEAD_OBJECT
                    return tone.read(buffer, minOf(length, 706))
                }
            }
        }
        ok("start", "consent" to true)
        await("audio route restored") { openings.get() == 2 && Capture.savedMs >= 4000 }
        val id = checkNotNull(Capture.id)
        created += id
        assertTrue(Capture.command("stop"))
        await("reconnected session") { Capture.status == "idle" }
        val report = AudioIntegrity.audit(ctx,id)
        assertEquals("verified", report.getString("state"))
        assertEquals(0, report.getInt("gaps"))
        assertTrue(report.getInt("routeChanges") >= 2)
        assertTrue(report.getInt("signalWarnings") >= 1)
        assertEquals(2, openings.get())
        val observations = report.getJSONObject("inputSignal")
        assertFalse(observations.getBoolean("checkpointOnly"))
        assertEquals(2,observations.getInt("runs"))
        assertEquals(0L,observations.getLong("policyObservedSamples"))
        val chunks = Archive.segments(ctx,id)
        assertEquals(2, chunks.size)
        assertEquals(chunks.first().durationMs, chunks.last().offsetMs)
    }

    @Test fun inputDiagnosticsSeparateShortDigitalZeroRunsFromPolicyReports() {
        launch()
        val tone = Tone()
        InputFactory.synthetic = {
            object : AudioInput by tone {
                var packets = 0
                var checks = 0
                override fun isSilenced() = checks++ == 0
                override fun read(buffer: ByteBuffer, length: Int): Int {
                    if (packets++ % 24 >= 8) return tone.read(buffer,length)
                    repeat(length) { buffer.put(it,0.toByte()) }
                    Thread.sleep(4)
                    return length
                }
            }
        }
        ok("start","consent" to true)
        await("intermittent signal") { Capture.savedMs >= 4000 }
        val id = checkNotNull(Capture.id)
        created += id
        ok("stop")
        await("signal finalization") { Capture.status == "idle" }
        val audit = AudioIntegrity.audit(ctx,id)
        assertEquals("verified",audit.getString("state"))
        assertTrue(audit.getInt("signalWarnings") >= 1)
        val signal = audit.getJSONObject("inputSignal")
        val samples = signal.getLong("inputSamples")
        assertEquals(Adts.RATE,signal.getInt("sampleRate"))
        assertEquals(1,signal.getInt("runs"))
        assertFalse(signal.getBoolean("checkpointOnly"))
        assertEquals(samples,signal.getLong("policyObservedSamples"))
        assertTrue(signal.getLong("policySilencedSamples") in 1L until samples)
        assertTrue(signal.getLong("zeroPacketSamples") in 1L until samples)
        assertEquals(8L*Adts.SAMPLES,signal.getLong("longestZeroSamples"))
    }

    @Test fun persistentDeadRouteHasABoundedRetryBudget() {
        launch()
        val openings = java.util.concurrent.atomic.AtomicInteger()
        InputFactory.synthetic = {
            openings.incrementAndGet()
            val tone = Tone()
            object : AudioInput by tone {
                var packets = 0
                override fun read(buffer: ByteBuffer, length: Int): Int {
                    if (++packets > 36) return android.media.AudioRecord.ERROR_DEAD_OBJECT
                    return tone.read(buffer, length)
                }
            }
        }
        ok("start", "consent" to true)
        await("first input") { Capture.status == "recording" && Capture.id != null }
        val id = checkNotNull(Capture.id)
        created += id
        await("retry exhaustion") { Capture.status == "idle" }
        val report = AudioIntegrity.audit(ctx, id)
        assertEquals("audio_route", report.getString("stopReason"))
        assertEquals("verified", report.getString("state"))
        assertEquals(3, openings.get())
        assertEquals(3, report.getInt("signalWarnings"))
        assertEquals(2, report.getInt("routeChanges"))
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
        val original = header + header + header.copyOf(43)
        partial.writeBytes(original)
        Capture.reset() // process-local ownership is lost, as after process death
        repeat(2) { Archive.maintain(ctx) }
        val segment = Archive.segments(ctx, id).single()
        assertArrayEquals(header + header, segment.file.readBytes())
        val fragment = dir.listFiles().orEmpty().single { it.extension == "fragment" }
        assertArrayEquals(original, fragment.readBytes())
        assertEquals("partial", AudioIntegrity.audit(ctx, id).getString("state"))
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
