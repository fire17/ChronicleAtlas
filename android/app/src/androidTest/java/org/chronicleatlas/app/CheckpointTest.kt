package org.chronicleatlas.app

import android.Manifest
import android.content.Context
import android.content.Intent
import android.content.pm.PackageManager
import android.os.Build
import android.os.Bundle
import android.os.Process
import android.os.SystemClock
import androidx.test.core.app.ApplicationProvider
import androidx.test.ext.junit.runners.AndroidJUnit4
import androidx.test.filters.SdkSuppress
import androidx.test.platform.app.InstrumentationRegistry
import org.json.JSONObject
import org.junit.Assert.*
import org.junit.Assume.assumeTrue
import org.junit.Test
import org.junit.runner.RunWith
import java.io.File
import java.io.FileOutputStream
import java.nio.ByteBuffer
import java.nio.ByteOrder
import java.util.concurrent.CountDownLatch
import java.util.concurrent.TimeUnit
import java.util.zip.CRC32
import kotlin.math.PI
import kotlin.math.sin

/**
 * Two processes on one disposable runner. Staging waits for the runner to kill a live foreground
 * capture. Recovery opens with RECORD_AUDIO revoked and one intentionally incomplete access unit.
 */
@RunWith(AndroidJUnit4::class)
@SdkSuppress(minSdkVersion=33)
class CheckpointTest {
    private val ctx get() = ApplicationProvider.getApplicationContext<Context>()
    private val args get() = InstrumentationRegistry.getArguments()
    private val phase get() = args.getString("checkpointPhase")
    private val nonce get() = checkNotNull(args.getString("checkpointNonce"))
    private val seconds get() = checkNotNull(args.getString("checkpointSeconds")).toLong()
    private val mode get() = checkNotNull(args.getString("checkpointMode"))
    private val inference get() = mode in setOf("inference","combined")
    private val revocation get() = mode in setOf("grant","combined")
    private val marker get() = File(ctx.noBackupFilesDir,"synthetic-checkpoint.json")
    private val profile = RecordingProfile(10,32)
    private val start = SystemClock.elapsedRealtime()
    private val cpu = Process.getElapsedCpuTime()
    private val tornHeader = byteArrayOf(0xff.toByte(),0xf1.toByte(),0x58,0x40)

    private fun now() = SystemClock.elapsedRealtime()

    private fun eligible() {
        check(Build.HARDWARE in setOf("ranchu","goldfish") || Build.MODEL.contains("sdk_gphone"))
        check(nonce.matches(Regex("[0-9]+_[0-9]+")))
        check(seconds in setOf(180L,3600L,36_000L,86_400L))
        check(mode in setOf("tail","grant","inference","combined"))
        check(InputFactory.synthetic == null && Capture.status == "idle")
    }

    private fun report(stage: String, values: JSONObject = JSONObject()) {
        val runtime = Runtime.getRuntime()
        val json = values.put("phase",phase).put("stage",stage).put("targetSeconds",seconds)
            .put("mode",mode).put("wallMs",now()-start).put("cpuMs",Process.getElapsedCpuTime()-cpu)
            .put("heapBytes",runtime.totalMemory()-runtime.freeMemory())
            .put("nativeHeapBytes",android.os.Debug.getNativeHeapAllocatedSize())
            .put("freeBytes",ctx.filesDir.usableSpace).put("encodedMs",Capture.elapsedMs)
            .put("syncedMs",Capture.savedMs)
        InstrumentationRegistry.getInstrumentation().sendStatus(2,Bundle().apply {
            putString("stream","AtlasCheckpoint $json\n")
        })
    }

    private fun until(label: String, timeout: Long = 40_000, done: () -> Boolean) {
        val deadline = now()+timeout
        var next = now()+25_000
        while (!done()) {
            check(now() < deadline) { "Timeout waiting for $label" }
            if (now() >= next) {
                next = now()+25_000
                report("waiting-$label")
            }
            Thread.sleep(80)
        }
    }

    private inner class PacketSource(val voice: ByteArray) : AudioInput {
        private val tone = ShortArray(2400) { (sin(2*PI*530*it/Adts.RATE)*8192).toInt().toShort() }
        private val lengths = intArrayOf(1,113,512,114,1024,779,1024,1024,1024,1024,1024,1024,1024,1024)
        private val goalMs = seconds*1000
        private var epoch = 0L
        private var cursor = 0L
        private var reads = 0L
        var fragmented = 0L
            private set
        @Volatile var paced = inference || revocation
        val frozen = CountDownLatch(1)
        val unblock = CountDownLatch(1)

        override fun start() { epoch = now() }
        override fun isSilenced(): Boolean? = null
        override fun routeId(): Int? = null

        override fun read(buffer: ByteBuffer, length: Int): Int {
            val saved = Capture.savedMs
            if (!paced && saved >= goalMs && Adts.frameAt(saved)%profile.segmentFrames in 47L..141L) {
                // The writer is blocked at a durable checkpoint while a .part is still open.
                frozen.countDown()
                unblock.await(75,TimeUnit.SECONDS)
            }
            val count = minOf(length/2,lengths[(reads++%lengths.size).toInt()])
            if (count*2 < length) fragmented++
            if (paced) {
                val due = epoch+(cursor+count)*1000/Adts.RATE
                val waitMs = due-now()
                if (waitMs > 0) Thread.sleep(waitMs)
            }
            buffer.order(ByteOrder.LITTLE_ENDIAN)
            var sample = cursor
            var position = (sample%tone.size).toInt()
            repeat(count) { i ->
                if (sample < voice.size/2) {
                    val offset = sample.toInt()*2
                    buffer.put(2*i,voice[offset])
                    buffer.put(2*i+1,voice[offset+1])
                } else buffer.putShort(2*i,tone[position])
                if (++position == tone.size) position = 0
                sample++
            }
            cursor += count
            return count*2
        }

        override fun stop() {}
        override fun release() {}
    }

    private fun call(host: MainActivity, action: String): JSONObject {
        val result = checkNotNull(Integration.call(host,JSONObject().put("action",action)))
        check(result.getBoolean("ok"))
        return result
    }

    private fun install(host: MainActivity): ByteArray {
        call(host,"installEngine")
        until("model",480_000) {
            val engine = call(host,"engine")
            check(engine.getString("state") != "error")
            engine.getString("state") == "ready"
        }
        report("installed")
        return ctx.assets.open("fixture.pcm").use { it.readBytes() }.also {
            check(it.size in 4*Adts.RATE*2..24*Adts.RATE*2 && it.size%2 == 0)
        }
    }

    private fun verifyInference(host: MainActivity, id: String) {
        until("inference",240_000) {
            check(Capture.id == id && Capture.status == "recording")
            check(call(host,"engine").optString("state") == "ready")
            val state = Integration.db(ctx).readableDatabase.rawQuery(
                "SELECT done FROM segments WHERE s=? ORDER BY rowid LIMIT 1",arrayOf(id)).use {
                if (it.moveToFirst()) it.getInt(0) else 0
            }
            check(state != 2)
            state == 1
        }
        val rows = checkNotNull(Integration.call(host,JSONObject().put("action","query")
            .put("sessionId",id))).getJSONArray("items")
        val decoded = (0 until rows.length()).count {
            val row = rows.getJSONObject(it)
            check(row.getString("sessionId") == id && !row.getBoolean("verified"))
            row.getString("text").isNotBlank()
        }
        check(decoded > 0 && Capture.id == id && Capture.status == "recording")
        val before = Capture.savedMs
        call(host,"removeEngine")
        until("continued-recording") { Capture.savedMs > before && Capture.id == id }
        report("inference-complete",JSONObject().put("unverifiedNonemptyRows",decoded))
    }

    private fun digest(file: File): String {
        val hash = AudioIntegrity.digest()
        file.inputStream().use { input ->
            val block = ByteArray(16_384)
            while (true) {
                val count = input.read(block)
                if (count < 0) break
                hash.update(block,0,count)
            }
        }
        return hash.digest().joinToString("") { "%02x".format(it.toInt() and 255) }
    }

    @Test fun stageLongCapture() {
        assumeTrue(phase == "stage")
        eligible()
        check(Archive.list(ctx).length() == 0 && !marker.exists() && !Integration.enabled(ctx))
        check(ctx.contentResolver.persistedUriPermissions.isEmpty() && AudioBackup.scope(ctx) == null)
        check(ctx.checkSelfPermission(Manifest.permission.RECORD_AUDIO) == PackageManager.PERMISSION_GRANTED)
        Archive.configure(ctx,JSONObject().put("segmentSeconds",profile.segmentSeconds)
            .put("bitrateKbps",profile.bitrateKbps).put("retentionDays",0))
        val screen = openTestScreen()
        lateinit var host: MainActivity
        var source: PacketSource? = null
        try {
            screen.onActivity { host = it }
            val pcm = PacketSource(if (inference) install(host) else byteArrayOf())
            source = pcm
            InputFactory.synthetic = { pcm }
            val grant = if (revocation) CheckpointGrant(ctx).also { it.acquire(host) } else null
            report("begin")
            screen.onActivity {
                check(Capture.begin())
                it.startForegroundService(Intent(it,RecorderService::class.java).setAction("start"))
            }
            until("recording") { Capture.status == "recording" }
            val id = checkNotNull(Capture.id)
            if (grant != null) {
                grant.revokeDuringCapture()
                report("permission-lost")
            }
            if (inference) verifyInference(host,id)
            pcm.paced = false
            var previous = -1L
            var next = now()+20_000L
            while (!pcm.frozen.await(200,TimeUnit.MILLISECONDS)) {
                check(Capture.id == id && Capture.status == "recording")
                if (now() >= next) {
                    check(Capture.savedMs > previous)
                    previous = Capture.savedMs
                    next = now()+20_000L
                    report("recording")
                }
            }
            val folder = Archive.dir(ctx,id)
            val metadata = checkNotNull(Archive.read(folder))
            val partial = folder.listFiles().orEmpty().single { it.extension == "part" }
            val sealed = metadata.getInt("sealedDigests")
            val tail = partial.readBytes()
            val scan = Adts.scan(tail)
            assertEquals(tail.size,scan.bytes)
            assertTrue(scan.frames in 47L..233L)
            assertEquals(Adts.ms(profile.segmentFrames.toLong()*sealed+scan.frames),Capture.elapsedMs)
            assertTrue(Capture.savedMs >= seconds*1000L)
            assertTrue(pcm.fragmented > sealed)
            val row = JSONObject().put("id",id).put("nonce",nonce).put("mode",mode)
                .put("durationMs",Capture.elapsedMs).put("syncedMs",Capture.savedMs)
                .put("hashIndex",digest(File(folder,"audio.sha256")))
                .put("tailCrc",CRC32().apply { update(tail) }.value)
                .put("tailFrames",scan.frames).put("closed",sealed)
            FileOutputStream(marker).use { it.write(row.toString().toByteArray()); it.fd.sync() }
            report("checkpoint",JSONObject().put("sealed",sealed).put("tailFrames",scan.frames)
                .put("fragmentedReads",pcm.fragmented))
            InstrumentationRegistry.getInstrumentation().sendStatus(2,Bundle().apply {
                putString("stream","AtlasCheckpoint READY-$nonce\n")
            })
            Thread.sleep(45_000)
            error("Expected the runner to interrupt the test process")
        } finally {
            // On an actual force-stop no Android cleanup callback runs.
            Capture.command("stop")
            source?.unblock?.countDown()
            InputFactory.synthetic = null
            screen.finishTestScreen()
        }
    }

    private fun verifySeeks(id: String, pieces: List<Segment>, duration: Long): JSONObject {
        val player = Playback(ctx)
        val starts = listOf(duration-1600,pieces.last().offsetMs-300,pieces[1].offsetMs-300,
            pieces[pieces.size/2].offsetMs-300,pieces[pieces.size-2].offsetMs-300,duration-1200)
        val deltas = mutableListOf<Long>()
        try {
            for (position in starts) {
                val began = now()
                player.play(id,position)
                until("playback") {
                    val state = player.state() as? JSONObject
                    val trace = player.progress()
                    check(trace.getLong("failures") == 0L && state?.optBoolean("playing") == true) {
                        "Playback stopped during the recovery test $trace"
                    }
                    checkNotNull(state).getLong("offsetMs") > position+500L
                }
                deltas.add(now()-began)
                player.pause()
            }
        } finally { player.release() }
        return JSONObject().put("seeks",starts.size).put("coldSeekTo500Ms",deltas.first())
            .put("maxWarmSeekTo500Ms",deltas.drop(1).maxOrNull())
    }

    @Test fun recoverWithRevokedMicrophone() {
        assumeTrue(phase == "verify")
        eligible()
        check(ctx.checkSelfPermission(Manifest.permission.RECORD_AUDIO) == PackageManager.PERMISSION_DENIED)
        check(ctx.contentResolver.persistedUriPermissions.isEmpty() && AudioBackup.scope(ctx) == null)
        check(!Integration.enabled(ctx))
        val checkpoint = JSONObject(marker.readText())
        check(nonce == checkpoint.getString("nonce") && mode == checkpoint.getString("mode"))
        val id = checkpoint.getString("id")
        val folder = Archive.dir(ctx,id)
        val partial = folder.listFiles().orEmpty().single { it.extension == "part" }
        val prefix = partial.readBytes()
        check(CRC32().apply { update(prefix) }.value == checkpoint.getLong("tailCrc"))
        // The synthetic prefix is durable. Simulate an incomplete write after the last checkpoint.
        FileOutputStream(partial,true).use { it.write(tornHeader); it.fd.sync() }
        val screen = openTestScreen()
        try {
            until("recovery") { Archive.read(folder)?.optBoolean("recovered") == true }
            check(Capture.status == "idle")
            val metadata = checkNotNull(Archive.read(folder))
            val audit = AudioIntegrity.audit(ctx,id)
            val parts = Archive.segments(ctx,id)
            val closed = checkpoint.getInt("closed")
            assertEquals(closed+1,parts.size)
            assertEquals("interrupted",metadata.getString("status"))
            assertEquals(10,metadata.getInt("segmentSeconds"))
            assertEquals(32,metadata.getInt("bitrateKbps"))
            assertEquals(0L,metadata.getJSONObject("inputSignal").getLong("policyObservedSamples"))
            assertEquals("partial",audit.getString("state"))
            assertEquals(0,audit.getInt("gaps"))
            assertEquals(0,audit.getInt("corruptSegments"))
            assertEquals(1,audit.getInt("preservedFragments"))
            assertEquals(closed,audit.getInt("checkedDigests"))
            assertEquals(checkpoint.getString("hashIndex"),digest(File(folder,"audio.sha256")))
            assertArrayEquals(prefix,parts.last().audio())
            val fragment = folder.listFiles().orEmpty().single { it.extension == "fragment" }
            assertArrayEquals(prefix+tornHeader,fragment.readBytes())
            val duration = audit.getLong("durationMs")
            assertEquals(checkpoint.getLong("durationMs"),duration)
            assertTrue(checkpoint.getLong("syncedMs") <= duration)
            assertTrue(parts.dropLast(1).all { it.frames == profile.segmentFrames.toLong() })
            val seeks = verifySeeks(id,parts,duration)
            report("recovered",seeks.put("verifiedDigests",closed).put("segments",parts.size)
                .put("durationMs",duration).put("bytes",audit.getLong("bytes"))
                .put("gaps",audit.getInt("gaps")).put("corrupt",audit.getInt("corruptSegments"))
                .put("preservedTornBytes",tornHeader.size).put("prefixExact",true).put("micPermission",false))
        } finally {
            screen.finishTestScreen()
            if (Archive.dir(ctx,id).exists()) Archive.delete(ctx,id)
            marker.delete()
        }
    }
}
