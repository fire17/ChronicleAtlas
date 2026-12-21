package org.chronicleatlas.app

import android.Manifest
import android.content.Context
import android.content.Intent
import android.os.Build
import android.os.Debug
import android.os.Process
import android.os.SystemClock
import android.util.Log
import androidx.test.core.app.ApplicationProvider
import androidx.test.ext.junit.runners.AndroidJUnit4
import androidx.test.platform.app.InstrumentationRegistry
import androidx.test.rule.GrantPermissionRule
import org.json.JSONObject
import org.junit.Assert.*
import org.junit.Assume.assumeTrue
import org.junit.Rule
import org.junit.Test
import org.junit.runner.RunWith
import java.io.File
import java.nio.ByteBuffer
import java.nio.ByteOrder
import kotlin.math.PI
import kotlin.math.sin

/**
 * Explicit opt-in on disposable emulators. Duration is media time. Speed 0 means unpaced.
 * No device microphone, model download or voice data. Only aggregate numbers reach logcat.
 */
@RunWith(AndroidJUnit4::class)
class SoakTest {
    @get:Rule val grant: GrantPermissionRule =
        if (Build.VERSION.SDK_INT >= 33) GrantPermissionRule.grant(
            Manifest.permission.RECORD_AUDIO, Manifest.permission.POST_NOTIFICATIONS)
        else GrantPermissionRule.grant(Manifest.permission.RECORD_AUDIO)
    private val ctx get() = ApplicationProvider.getApplicationContext<Context>()
    private val args get() = InstrumentationRegistry.getArguments()
    private val seconds get() = args.getString("soakSeconds")?.toLong() ?: 0L
    private val speed get() = args.getString("soakSpeed")?.toInt() ?: 1
    private val started = SystemClock.elapsedRealtime()
    private val cpu = Process.getElapsedCpuTime()
    @Volatile private var samples = 0L
    @Volatile private var sampleCeiling = 0L
    @Volatile private var maxReadInterval = 0L
    private var peakHeap = 0L
    private var peakNativeHeap = 0L
    private val sine = ShortArray(2400) { (sin(2 * PI * 530 * it / Adts.RATE) * 8192).toInt().toShort() }

    private inner class Pcm : AudioInput {
        private val pace = speed
        private var origin = 0L
        private var base = 0L
        private var previous = 0L
        override fun start() {
            base = samples
            origin = SystemClock.elapsedRealtimeNanos()
            previous = SystemClock.elapsedRealtime()
        }
        override fun read(buffer: ByteBuffer, length: Int): Int {
            val n = minOf((length / 2).toLong(), sampleCeiling - samples).toInt()
            if (n <= 0) return 0
            if (pace > 0) {
                val due = origin + ((samples - base + n) * 1_000_000_000L / Adts.RATE) / pace
                val delay = due - SystemClock.elapsedRealtimeNanos()
                if (delay > 0) Thread.sleep(delay / 1_000_000L, (delay % 1_000_000L).toInt())
            }
            val now = SystemClock.elapsedRealtime()
            maxReadInterval = maxOf(maxReadInterval, now - previous)
            previous = now
            buffer.order(ByteOrder.LITTLE_ENDIAN)
            var phase = (samples % sine.size).toInt()
            repeat(n) { i ->
                buffer.putShort(i*2, sine[phase])
                if (++phase == sine.size) phase = 0
            }
            samples += n
            return n * 2
        }
        override fun stop() {}
        override fun release() {}
    }

    private fun report(stage: String, id: String?, extra: JSONObject = JSONObject()) {
        val runtime = Runtime.getRuntime()
        val heap = runtime.totalMemory() - runtime.freeMemory()
        val nativeHeap = Debug.getNativeHeapAllocatedSize()
        peakHeap = maxOf(peakHeap, heap)
        peakNativeHeap = maxOf(peakNativeHeap, nativeHeap)
        val list = Archive.list(ctx)
        val row = (0 until list.length()).map { list.getJSONObject(it) }.firstOrNull { it.getString("id") == id }
        val active = Capture.status != "idle"
        val media = if (active) Capture.elapsedMs else row?.getLong("durationMs") ?: 0L
        val saved = if (active) Capture.savedMs else media
        val json = extra.put("stage", stage).put("targetSeconds", seconds).put("speed", speed)
            .put("wallMs", SystemClock.elapsedRealtime() - started)
            .put("processCpuMs", Process.getElapsedCpuTime() - cpu)
            .put("heapBytes", heap).put("nativeHeapBytes", nativeHeap)
            .put("maxSampledHeapBytes", peakHeap).put("maxSampledNativeHeapBytes", peakNativeHeap)
            .put("freeBytes", ctx.filesDir.usableSpace)
            .put("closedSegments", row?.optInt("segments") ?: 0)
            .put("closedBytes", row?.optLong("bytes") ?: 0L)
            .put("encodedMs", media).put("syncedMs", saved).put("unsyncedMs", media - saved)
            .put("inputMs", samples * 1000L / Adts.RATE)
            .put("maxInputIntervalMs", maxReadInterval)
        Log.i("AtlasSoak", json.toString())
        // Keep long-running instrumentation sessions visibly active on CI.
        InstrumentationRegistry.getInstrumentation().sendStatus(2,
            android.os.Bundle().apply { putString("stream", "AtlasSoak $stage $media ms\n") })
    }

    private fun until(label: String, condition: () -> Boolean) {
        val deadline = SystemClock.elapsedRealtime() + 30_000
        while (!condition()) {
            check(SystemClock.elapsedRealtime() < deadline) { "Timeout waiting for $label" }
            Thread.sleep(100)
        }
    }

    @Test fun syntheticPcm() {
        assumeTrue("Supply soakSeconds on an emulator to opt in", seconds > 0)
        check(seconds in 60L..86_400L && speed in 0..1000)
        check(Build.HARDWARE in listOf("ranchu", "goldfish") || Build.MODEL.contains("sdk_gphone"))
        check(Archive.list(ctx).length() == 0 && !Integration.enabled(ctx)) {
            "Use a clean emulator with no prior sessions or analysis models"
        }
        val targetSamples = seconds * Adts.RATE
        sampleCeiling = targetSamples / 2
        InputFactory.synthetic = { Pcm() }
        val screen = openTestScreen()
        var session: String? = null
        try {
            report("begin", null)
            screen.onActivity {
                check(Capture.begin())
                it.startForegroundService(Intent(it, RecorderService::class.java).setAction("start"))
            }
            until("capture start") { Capture.status == "recording" }
            val id = checkNotNull(Capture.id)
            session = id
            val goal = seconds * 1000L
            var nextReport = SystemClock.elapsedRealtime() + 15_000L
            var lastCursor = -1L
            var recreated = false
            var paused = false
            while (samples < targetSamples) {
                check(Capture.status == "recording") { "Capture stopped prematurely" }
                if (!recreated && Capture.elapsedMs >= goal / 4) {
                    screen.recreate()
                    assertEquals(id, Capture.id)
                    recreated = true
                    report("recreated", id)
                }
                if (!paused && samples >= sampleCeiling) {
                    check(Capture.command("pause"))
                    until("pause") { Capture.status == "paused" }
                    val cursor = Capture.savedMs
                    Thread.sleep(1250)
                    assertEquals(cursor, Capture.elapsedMs)
                    report("paused", id)
                    sampleCeiling = targetSamples
                    check(Capture.command("resume"))
                    until("resume") { Capture.status == "recording" }
                    paused = true
                }
                if (SystemClock.elapsedRealtime() >= nextReport) {
                    report("progress", id)
                    check(Capture.savedMs > lastCursor) { "No durable progress" }
                    lastCursor = Capture.savedMs
                    nextReport = SystemClock.elapsedRealtime() + 30_000
                }
                Thread.sleep(100)
            }
            check(Capture.command("stop"))
            until("finalization") { Capture.status == "idle" }
            report("sealed", id)
            val chunks = Archive.segments(ctx, id)
            var frames = 0L
            var bytes = 0L
            var discontinuities = 0
            for (s in chunks) {
                val scan = Adts.inspect(s.file)
                if (s.startFrame != frames) discontinuities++
                assertEquals(s.file.length(), scan.bytes.toLong())
                assertEquals(s.frames, scan.frames)
                frames += scan.frames
                bytes += scan.bytes
            }
            val media = Adts.ms(frames)
            val padding = media - samples * 1000L / Adts.RATE
            val metrics = JSONObject().put("frameGaps", discontinuities).put("verifiedFrames", frames)
                .put("verifiedBytes", bytes).put("codecPaddingMs", padding)
            report("verified", id, metrics)
            assertEquals(0, discontinuities)
            assertTrue("Missing input or excessive codec padding", padding in 0L..400L)
            assertEquals(targetSamples, samples)
            assertTrue(media >= goal)
            val row = Archive.list(ctx).getJSONObject(0)
            assertEquals("completed", row.getString("status"))
            val input = row.getJSONObject("inputSignal")
            assertEquals(samples,input.getLong("inputSamples"))
            assertEquals(2,input.getInt("runs"))
            assertFalse(input.getBoolean("checkpointOnly"))
            assertEquals(media, row.getLong("durationMs"))
            assertEquals(bytes, row.getLong("bytes"))
            assertEquals(chunks.size, row.getInt("segments"))
            verifyPlayback(id, media)
            verifyRecovery(chunks.first())
            report("passed", id, metrics.put("playback", true).put("tornTailRecovered", true))
        } catch (ex: Throwable) {
            report("failed", session)
            throw ex
        } finally {
            Capture.command("stop")
            until("cleanup") { Capture.status == "idle" }
            screen.finishTestScreen()
            session?.let { if (Archive.dir(ctx, it).isDirectory) Archive.delete(ctx, it) }
            InputFactory.synthetic = null
        }
    }

    private fun verifyPlayback(id: String, durationMs: Long) {
        val player = Playback(ctx)
        try {
            for (start in listOf(29_750L, durationMs - 2_500L)) {
                player.play(id, start)
                until("seek at $start") {
                    val playback = player.state() as? JSONObject
                    playback != null && playback.getLong("offsetMs") > start + 500L
                }
                player.pause()
            }
        } finally { player.release() }
    }

    private fun verifyRecovery(first: Segment) {
        val record = Archive.new(ctx)
        val id = record.getString("id")
        val dir = Archive.dir(ctx, id)
        try {
            val data = first.file.readBytes()
            val partial = File(dir, "0000000000000000_1750000000000.part")
            partial.writeBytes(data.copyOf(data.size - 3))
            Capture.reset()
            Archive.maintain(ctx)
            val recovered = Archive.segments(ctx, id).single()
            assertEquals(first.frames - 1L, recovered.frames)
            assertFalse(partial.exists())
            assertArrayEquals(data.copyOf(recovered.file.length().toInt()), recovered.file.readBytes())
        } finally {
            Capture.reset()
            Archive.delete(ctx, id)
        }
    }
}
