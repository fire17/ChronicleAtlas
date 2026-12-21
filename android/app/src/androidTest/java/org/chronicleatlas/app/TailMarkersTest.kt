package org.chronicleatlas.app

import android.Manifest
import android.content.Context
import android.content.Intent
import android.media.MediaCodec
import android.media.MediaCodecInfo
import android.media.MediaFormat
import android.os.Build
import android.os.Bundle
import android.os.SystemClock
import androidx.test.core.app.ApplicationProvider
import androidx.test.ext.junit.runners.AndroidJUnit4
import androidx.test.filters.SdkSuppress
import androidx.test.platform.app.InstrumentationRegistry
import androidx.test.rule.GrantPermissionRule
import org.json.JSONObject
import org.junit.Assume.assumeTrue
import org.junit.Rule
import org.junit.Test
import org.junit.runner.RunWith
import java.io.ByteArrayOutputStream
import java.nio.ByteBuffer
import java.nio.ByteOrder
import java.util.concurrent.atomic.AtomicInteger
import kotlin.math.PI
import kotlin.math.sin
import kotlin.math.sqrt

/** Synthetic continuous chirps expose lost tails that silent fixture endings cannot detect. */
@RunWith(AndroidJUnit4::class)
@SdkSuppress(minSdkVersion=29)
class TailMarkersTest {
    @get:Rule val permission: GrantPermissionRule =
        if (Build.VERSION.SDK_INT >= 33) GrantPermissionRule.grant(
            Manifest.permission.RECORD_AUDIO,Manifest.permission.POST_NOTIFICATIONS)
        else GrantPermissionRule.grant(Manifest.permission.RECORD_AUDIO)
    private val ctx get() = ApplicationProvider.getApplicationContext<Context>()
    private lateinit var host: MainActivity
    private val deadlines = 45_000L
    private fun clock() = SystemClock.elapsedRealtime()

    private fun report(stage: String, row: JSONObject) {
        row.put("stage",stage).put("api",Build.VERSION.SDK_INT)
        InstrumentationRegistry.getInstrumentation().sendStatus(2,Bundle().apply {
            putString("stream","AtlasPhase $row\n")
        })
    }

    private fun until(phase: String, predicate: () -> Boolean) {
        val end = clock()+deadlines
        while (!predicate()) {
            check(clock() < end) { "Marker timeout at $phase" }
            Thread.sleep(20)
        }
    }

    private class Chirp(val remainder: Int, val padding: Int) : AudioInput {
        val length = 48*Adts.SAMPLES+remainder
        val total = length+padding*Adts.SAMPLES
        val pcm = ShortArray(length) { i ->
            val t = i.toDouble()/Adts.RATE
            val up = 2*PI*(390*t+860*t*t)
            val down = 2*PI*(2260*t-394*t*t)
            (11900*sin(up)+7100*sin(down)).toInt().toShort()
        }
        @Volatile var submitted = 0
        override fun start() {}
        override fun stop() {}
        override fun release() {}
        override fun read(buffer: ByteBuffer, length: Int): Int {
            val n = minOf(length/2,total-submitted)
            buffer.order(ByteOrder.LITTLE_ENDIAN)
            for (i in 0 until n) buffer.putShort(pcm.getOrElse(submitted+i) { 0 })
            submitted += n
            return n*2
        }
    }

    private fun compare(chirp: Chirp, data: ShortArray): JSONObject {
        val pcm = chirp.pcm
        fun score(shift: Int, start: Int, count: Int, stride: Int = 1): Double {
            var ref = 0L
            var power = 0L
            var cross = 0L
            for (i in start until start+count step stride) {
                val sample = pcm[i].toLong()
                val value = if (i+shift in data.indices) data[i+shift].toLong() else 0L
                ref += sample*sample
                power += value*value
                cross += sample*value
            }
            return if (power > 0 && ref > 0) cross/sqrt(ref.toDouble()*power) else 0.0
        }
        val delay = (-2*Adts.SAMPLES..5*Adts.SAMPLES).maxBy { score(it,12000,7200,9) }
        val fit = score(delay,12000,7200)
        check(fit > 0.80) { "Marker alignment failed" }
        val missing = maxOf(0,delay+pcm.size-data.size)
        return JSONObject().put("signalSamples",pcm.size).put("submittedSamples",chirp.total)
            .put("decodedSamples",data.size).put("extraInputFrames",chirp.padding)
            .put("partialSamples",chirp.remainder).put("lagSamples",delay)
            .put("unrepresentedSamples",missing).put("bodyCorrelation",fit)
            .put("head20",score(delay,0,480)).put("head100",score(delay,0,2400))
            .put("tail20",score(delay,pcm.size-480,480)).put("tail100",score(delay,pcm.size-2400,2400))
    }

    // Separate software-encoder observation. Compare an empty EOS with EOS on the last data buffer.
    // Never assume optional MediaFormat keys are present on another Android implementation.
    private fun probe(withData: Boolean) {
        val chirp = Chirp(0,0)
        val codec = MediaCodec.createEncoderByType(MediaFormat.MIMETYPE_AUDIO_AAC)
        val encoded = mutableListOf<ByteArray>()
        val row = JSONObject().put("eosWithData",withData)
            .put("platformEncoder",codec.name == "c2.android.aac.encoder")
        try {
            val format = MediaFormat.createAudioFormat(MediaFormat.MIMETYPE_AUDIO_AAC,Adts.RATE,1)
            format.setInteger(MediaFormat.KEY_AAC_PROFILE,MediaCodecInfo.CodecProfileLevel.AACObjectLC)
            format.setInteger(MediaFormat.KEY_BIT_RATE,Adts.BITRATE)
            format.setInteger(MediaFormat.KEY_MAX_INPUT_SIZE,Adts.SAMPLES*2)
            codec.configure(format,null,null,MediaCodec.CONFIGURE_FLAG_ENCODE)
            codec.start()
            val info = MediaCodec.BufferInfo()
            val deadline = clock()+deadlines
            var sent = 0
            var ending = false
            while (true) {
                check(clock() < deadline)
                if (!ending) {
                    val slot = codec.dequeueInputBuffer(2000)
                    if (slot >= 0) {
                        val n = minOf(Adts.SAMPLES,chirp.length-sent)
                        val buffer = checkNotNull(codec.getInputBuffer(slot))
                        buffer.clear()
                        buffer.order(ByteOrder.LITTLE_ENDIAN).asShortBuffer().put(chirp.pcm,sent,n)
                        ending = n == 0 || (withData && sent+n == chirp.length)
                        codec.queueInputBuffer(slot,0,n*2,sent*1_000_000L/Adts.RATE,
                            if (ending) MediaCodec.BUFFER_FLAG_END_OF_STREAM else 0)
                        sent += n
                    }
                }
                val slot = codec.dequeueOutputBuffer(info,2000)
                if (slot >= 0) {
                    try {
                        if (info.flags and MediaCodec.BUFFER_FLAG_CODEC_CONFIG == 0 && info.size > 0) {
                            val packet = ByteArray(info.size+Adts.HEADER)
                            Adts.header(packet,info.size)
                            val buffer = checkNotNull(codec.getOutputBuffer(slot))
                            buffer.position(info.offset)
                            buffer.get(packet,Adts.HEADER,info.size)
                            encoded.add(packet)
                        }
                    } finally { codec.releaseOutputBuffer(slot,false) }
                    if (info.flags and MediaCodec.BUFFER_FLAG_END_OF_STREAM != 0) break
                }
            }
            val actual = codec.outputFormat
            for (key in listOf(MediaFormat.KEY_ENCODER_DELAY,MediaFormat.KEY_ENCODER_PADDING,MediaFormat.KEY_LATENCY))
                if (actual.containsKey(key)) row.put(key,actual.getInteger(key))
        } finally {
            runCatching { codec.stop() }
            codec.release()
        }
        val audio = decodeProbe(encoded.asSequence(),encoded.size)
        report("codec",row.put("packets",encoded.size).put("measurements",compare(chirp,audio)))
    }

    /** Round trip the same exact stream, including every pre-roll and partial input boundary. */
    private fun timeline(id: String, parts: List<Segment>, audit: JSONObject) {
        val output = ByteArrayOutputStream()
        Timeline.write(output,id,parts,true)
        val zip = output.toByteArray()
        val preview = TimelineReader.preview(zip.inputStream())
        check(preview.sourceSessionId == id && preview.segments == parts.size)
        check(preview.bytes == audit.getLong("bytes") && preview.durationMs == audit.getLong("durationMs"))
        check(preview.startedAt == parts.first().startedAt)
        check(preview.endedAt == parts.last().startedAt+parts.last().durationMs)
        var count = 0
        TimelineReader.extract(zip.inputStream(),preview,{}) { piece,audio ->
            val source = parts[count++]
            check(piece.wall == source.startedAt && piece.start == source.startFrame)
            check(piece.frames == source.frames && piece.bytes.toLong() == source.file.length())
            check(source.audio().contentEquals(audio))
        }
        check(count == parts.size)
        report("timeline",JSONObject().put("segments",count).put("durationMs",preview.durationMs)
            .put("roundTrip",true))
    }

    private fun session(padding: Int) {
        val chirps = listOf(1023,1,511,0).map { Chirp(it,padding) }
        val run = AtomicInteger()
        InputFactory.synthetic = { chirps[run.getAndIncrement()] }
        var session: String? = null
        try {
            InstrumentationRegistry.getInstrumentation().runOnMainSync {
                check(Capture.begin())
                host.startForegroundService(Intent(host,RecorderService::class.java).setAction("start"))
            }
            for ((i,chirp) in chirps.withIndex()) {
                if (i > 0) check(Capture.command("resume"))
                until("input") { Capture.status == "recording" && chirp.submitted == chirp.total }
                session = checkNotNull(Capture.id)
                val last = i == chirps.lastIndex
                check(Capture.command(if (last) "stop" else "pause"))
                until("seal") { Capture.status == if (last) "idle" else "paused" }
            }
            val id = checkNotNull(session)
            val audit = AudioIntegrity.audit(ctx,id)
            check(audit.getString("state") == "verified" && audit.getInt("gaps") == 0)
            val input = audit.getJSONObject("inputSignal")
            check(input.getInt("runs") == chirps.size && input.getInt("inputSamples") == chirps.sumOf { it.total })
            check(input.getInt("inputDurationMs") == chirps.sumOf { it.total }/(Adts.RATE/1000))
            check(input.getInt("encoderFlushSamples") >= 2*Adts.SAMPLES*chirps.size)
            check(input.getInt("partialPaddingSamples") == chirps.sumOf { Adts.paddingSamples(it.total.toLong()) })
            report("input",JSONObject().put("extraInputFrames",padding)
                .put("inputMs",input.getLong("inputDurationMs")).put("playableMs",audit.getLong("durationMs"))
                .put("encoderFlushSamples",input.getInt("encoderFlushSamples"))
                .put("partialPaddingSamples",input.getInt("partialPaddingSamples")))
            val parts = Archive.segments(ctx,id)
            check(parts.size == chirps.size && run.get() == chirps.size)
            timeline(id,parts,audit)
            for ((index,part) in parts.withIndex()) {
                val chirp = chirps[index]
                val encoded = packets(listOf(part)).toList()
                val data = decodeProbe(encoded.asSequence(),encoded.size)
                val stats = compare(chirp,data)
                report("marker",stats.put("action",if (index == parts.lastIndex) "stop" else "pause")
                    .put("packets",encoded.size))
                check(stats.getInt("unrepresentedSamples") == 0)
                for (key in listOf("head20","head100","tail20","tail100")) {
                    check(stats.getDouble(key) >= 0.95) { "Incomplete marker in $key" }
                }
                if (padding == 0 && chirp.remainder == 0) {
                    for (discard in 1..2) {
                        val trimmed = decodeProbe(encoded.asSequence().drop(discard),encoded.size-discard)
                        report("trim",compare(chirp,trimmed).put("discardedPackets",discard))
                    }
                }
            }
        } finally {
            Capture.command("stop")
            until("cleanup") { Capture.status == "idle" }
            InputFactory.synthetic = null
            session?.let { if (Archive.dir(ctx,it).isDirectory) Archive.delete(ctx,it) }
        }
    }

    @Test fun stopAndResume() {
        assumeTrue(InstrumentationRegistry.getArguments().getString("phaseSweep") == "synthetic")
        check(InstrumentationRegistry.getArguments().getString("phaseApi")?.toInt() == Build.VERSION.SDK_INT)
        check(Build.HARDWARE in setOf("ranchu","goldfish") || Build.MODEL.contains("sdk_gphone"))
        check(AudioBackup.scope(ctx) == null && InputFactory.synthetic == null)
        check(!Integration.enabled(ctx) && Archive.list(ctx).length() == 0)
        val screen = openTestScreen()
        try {
            screen.onActivity { host = it }
            probe(withData=false)
            probe(withData=true)
            for (padding in 0..3) session(padding)
            report("passed",JSONObject().put("study","tail").put("sessions",4).put("markers",16))
        } finally {
            screen.finishTestScreen()
        }
    }
}
