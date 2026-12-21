package org.chronicleatlas.app

import android.Manifest
import android.content.Context
import android.content.Intent
import android.os.Build
import android.os.Bundle
import android.os.Debug
import android.os.Process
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
import java.nio.ByteBuffer
import kotlin.math.ceil

/** A real on-device worker stays enabled through the whole synthetic capture and final drain. */
@RunWith(AndroidJUnit4::class)
@SdkSuppress(minSdkVersion=33)
class PacedInferenceTest {
    @get:Rule val permission: GrantPermissionRule = GrantPermissionRule.grant(
        Manifest.permission.RECORD_AUDIO,Manifest.permission.POST_NOTIFICATIONS)
    private val ctx get() = ApplicationProvider.getApplicationContext<Context>()
    private val args get() = InstrumentationRegistry.getArguments()
    private val seconds get() = checkNotNull(args.getString("paceSeconds")).toLong()
    private val cadence get() = args.getString("paceCadence") ?: "per-window"
    private val period get() = checkNotNull(args.getString("paceWindow")).toInt()
    private val frames get() = RecordingProfile(period,48).segmentFrames.toLong()
    private val sessionSamples get() = Adts.RATE*seconds
    private val db get() = Integration.db(ctx).readableDatabase
    private val began = SystemClock.elapsedRealtime()
    private val processStart = Process.getElapsedCpuTime()
    private lateinit var host: MainActivity
    private var lastReport = 0L
    private var captureBegan = 0L
    private var captureCpu = 0L
    private var peakNative = 0L
    private var peakJava = 0L
    private var peakLag = 0L
    private var maxGap = 0L
    private var finalMedia = 0L
    private val queued = mutableMapOf<Long,Long>()
    private val delays = mutableListOf<Long>()
    private val completionAt = mutableListOf<Long>()
    private var completedThrough = 0L
    private var peakQueue = 0
    private var peakQueueAudio = 0L
    private var completedLive = 0
    private var remainingAtStop = 0
    private var lastSample = 0L

    private fun now() = SystemClock.elapsedRealtime()
    private fun call(action: String) =
        checkNotNull(Integration.call(host,JSONObject().put("action",action))).also { check(it.getBoolean("ok")) }

    private fun pct(values: List<Long>, quantile: Double): Long {
        if (values.isEmpty()) return -1L
        return values.sorted()[ceil(values.size*quantile).toInt()-1]
    }

    private fun memory() {
        val runtime = Runtime.getRuntime()
        peakJava = maxOf(peakJava,runtime.totalMemory()-runtime.freeMemory())
        peakNative = maxOf(peakNative,Debug.getNativeHeapAllocatedSize())
    }

    private fun report(stage: String, extra: JSONObject = JSONObject()) {
        memory()
        val elapsed = now()
        lastReport = elapsed
        val row = extra.put("cadence",cadence).put("stage",stage).put("targetSeconds",seconds).put("windowSeconds",period)
            .put("wallMs",elapsed-began).put("processCpuMs",Process.getElapsedCpuTime()-processStart)
            .put("nativeHeapBytes",Debug.getNativeHeapAllocatedSize()).put("peakNativeHeapBytes",peakNative)
            .put("peakJavaHeapBytes",peakJava).put("freeBytes",ctx.filesDir.usableSpace)
            .put("mediaMs",maxOf(Capture.elapsedMs,finalMedia)).put("doneThroughMs",completedThrough)
            .put("maxCheckpointLagMs",peakLag).put("pending",queued.size)
            .put("maxPending",peakQueue).put("maxPendingMediaMs",peakQueueAudio)
            .put("completedSegments",delays.size).put("completedLive",completedLive)
            .put("pendingAtStop",remainingAtStop).put("observedPollGapMaxMs",maxGap)
            .put("completionP50Ms",pct(delays,0.5)).put("completionP95Ms",pct(delays,0.95))
            .put("completionMaxMs",delays.maxOrNull() ?: -1L)
        InstrumentationRegistry.getInstrumentation().sendStatus(2,Bundle().apply {
            putString("stream","AtlasPaced $row\n")
        })
    }

    private fun until(stage: String, limitSeconds: Int, done: () -> Boolean) {
        val deadline = now()+limitSeconds*1000L
        while (!done()) {
            check(now() < deadline) { "Timed out in $stage" }
            if (now()-lastReport >= 15_000L) report(stage)
            Thread.sleep(250L)
        }
    }

    private inner class PacedPcm : AudioInput {
        private val clip = ctx.assets.open("pace.pcm").use { it.readBytes() }
        private val total = sessionSamples
        val stride = if (cadence.startsWith("fixed30")) 30L*Adts.RATE else frames*Adts.SAMPLES
        val lead = when (cadence) {
            "fixed30-1500" -> 3*Adts.RATE/2
            "fixed30-8000" -> 8*Adts.RATE
            else -> Adts.RATE/4
        }
        val length = clip.size/2
        fun cuts() = FixtureCuts(clip,split,stride,lead,frames*Adts.SAMPLES)
        val windows = ((total-lead-length)/stride+1).toInt()
        val split = ctx.assets.open("pace.split").bufferedReader().use { it.readText().trim().toLong() }
        private var origin = 0L
        private var last = 0L
        @Volatile var samples = 0L
        @Volatile var maxDeliveryGap = 0L
        init {
            check(clip.size%2 == 0 && length > Adts.RATE && lead+length < stride && split in 1L..length.toLong())
        }

        override fun start() {
            origin = SystemClock.elapsedRealtimeNanos()
            last = now()
        }

        override fun read(buffer: ByteBuffer, length: Int): Int {
            val n = minOf(total-samples,length/2L).toInt()
            if (n <= 0) return 0
            val due = origin+(samples+n)*1_000_000_000L/Adts.RATE
            val delay = due-SystemClock.elapsedRealtimeNanos()
            if (delay > 0) Thread.sleep(delay/1_000_000L,(delay%1_000_000L).toInt())
            val time = now()
            maxDeliveryGap = maxOf(maxDeliveryGap,time-last)
            last = time
            var index = samples/stride
            var within = samples%stride
            for (i in 0 until n) {
                val at = within.toInt()-lead
                if (index < windows && at in 0 until this.length) {
                    buffer.put(2*i,clip[2*at])
                    buffer.put(2*i+1,clip[2*at+1])
                } else {
                    buffer.put(2*i,0)
                    buffer.put(2*i+1,0)
                }
                if (++within == stride) { within = 0; index++ }
            }
            samples += n
            return n*2
        }
        override fun stop() {}
        override fun release() {}
    }

    /** Measure first observation in the ordinary queue to first observation of durable completion. */
    private fun poll(id: String) {
        val time = now()
        if (lastSample > 0) maxGap = maxOf(maxGap,time-lastSample)
        lastSample = time
        memory()
        peakLag = maxOf(peakLag,Capture.elapsedMs-Capture.savedMs)
        var pendingAudio = 0L
        db.rawQuery("SELECT pos,duration,done FROM segments WHERE s=? AND pos>=? ORDER BY pos",
            arrayOf(id,completedThrough.toString())).use { rows ->
            while (rows.moveToNext()) {
                val offset = rows.getLong(0)
                val duration = rows.getLong(1)
                val first = queued.getOrPut(offset) { time }
                when (rows.getInt(2)) {
                    0 -> pendingAudio += duration
                    1 -> {
                        check(offset == completedThrough) { "Non-contiguous completed queue" }
                        delays.add(time-first)
                        completionAt.add(time-captureBegan)
                        completedThrough += duration
                        queued.remove(offset)
                    }
                    else -> error("Segment inference failed")
                }
            }
        }
        peakQueue = maxOf(peakQueue,queued.size)
        peakQueueAudio = maxOf(peakQueueAudio,pendingAudio)
    }

    /** Score across rows and rollovers, checking exact word provenance where available. */
    private fun compare(id: String, pcm: PacedPcm, parts: List<Segment>): JSONObject {
        val score = PacedScores(pcm.windows,pcm.stride,pcm.lead,pcm.split,cadence.startsWith("fixed30"),
            fixtureSamples=pcm.length,windows=parts.map { it.offsetMs until it.offsetMs+it.durationMs })
        db.rawQuery("SELECT payload FROM evidence WHERE s=? ORDER BY pos",arrayOf(id)).use { cursor ->
            while (cursor.moveToNext()) {
                val item = JSONObject(cursor.getString(0))
                val begin = item.getLong("start_ms")
                val end = item.getLong("end_ms")
                check(!item.getBoolean("verified") && item.getString("sessionId") == id)
                check(begin >= 0 && end > begin && end <= finalMedia)
                val index = (Adts.frameAt(begin)/frames).toInt()
                val part = parts[index]
                check(begin >= part.offsetMs && end <= part.offsetMs+part.durationMs)
                check(item.getLong("startedAt") == part.startedAt+begin-part.offsetMs)
                check(item.getLong("endAt") == part.startedAt+end-part.offsetMs)
                score.add(item,index)
            }
        }
        // Include rollover time. The fixture is available only when every containing segment is done.
        val endLags = mutableListOf<Long>()
        var crossing = 0
        for (i in 0 until pcm.windows) {
            val start = i*pcm.stride+pcm.lead
            val end = start+pcm.length
            val size = frames*Adts.SAMPLES
            val last = ((end-1)/size).toInt()
            if (start/size != last.toLong()) crossing++
            endLags.add(completionAt[last]-end*1000/Adts.RATE)
        }
        val cuts = pcm.cuts()
        val result = score.summary(cuts)
        check(cuts.crossings == crossing)
        return result.put("fixtureLeadMs",pcm.lead*1000L/Adts.RATE)
            .put("fixtureStrideSamples",pcm.stride).put("crossingFixtures",crossing)
            .put("fixtureEndLagP50Ms",pct(endLags,0.5)).put("fixtureEndLagP95Ms",pct(endLags,0.95))
    }

    @Test fun workerRemainsEnabled() {
        assumeTrue(args.getString("pacedInference") == "synthetic")
        check(cadence in setOf("fixed30","fixed30-1500","fixed30-8000","per-window"))
        check(seconds in setOf(180L,900L,3600L) && period in setOf(10,30))
        check(Build.HARDWARE in setOf("ranchu","goldfish") || Build.MODEL.contains("sdk_gphone"))
        check(InputFactory.synthetic == null && Archive.list(ctx).length() == 0 && !Integration.enabled(ctx))
        check(AudioBackup.scope(ctx) == null)
        Archive.configure(ctx,JSONObject().put("segmentSeconds",period).put("bitrateKbps",48))
        val source = PacedPcm()
        InputFactory.synthetic = { source }
        val screen = openTestScreen()
        var session: String? = null
        try {
            screen.onActivity { host = it }
            call("installEngine")
            until("installation",480) {
                val state = call("engine").getString("state")
                check(state != "error")
                state == "ready"
            }
            report("installed")
            screen.onActivity {
                check(Capture.begin())
                it.startForegroundService(Intent(it,RecorderService::class.java).setAction("start"))
            }
            until("start",40) { Capture.status == "recording" }
            val id = checkNotNull(Capture.id)
            session = id
            captureBegan = now()
            captureCpu = Process.getElapsedCpuTime()
            val deadline = captureBegan+seconds*1000+60_000
            var durable = 0L
            var progress = now()
            while (source.samples < sessionSamples) {
                check(now() < deadline && Capture.status == "recording" && Capture.id == id)
                check(Integration.enabled(ctx))
                poll(id)
                if (Capture.savedMs > durable) { durable = Capture.savedMs; progress = now() }
                check(now()-progress < 15_000) { "No durable capture progress" }
                if (now()-lastReport >= 15_000) report("recording")
                Thread.sleep(250L)
            }
            completedLive = delays.size
            remainingAtStop = queued.size
            check(Capture.command("stop"))
            until("stop",40) { Capture.status == "idle" }
            val wall = now()-captureBegan
            val cpu = Process.getElapsedCpuTime()-captureCpu
            val audit = AudioIntegrity.audit(ctx,id)
            val parts = Archive.segments(ctx,id)
            finalMedia = audit.getLong("durationMs")
            check(audit.getString("state") == "verified" && audit.getInt("gaps") == 0)
            check(audit.getJSONObject("inputSignal").getLong("inputSamples") == sessionSamples)
            check(finalMedia-seconds*1000 in 0L..200L)
            check(completedLive > 0) { "No segment finished during recording" }
            val stop = now()
            report("sealed",JSONObject().put("segments",parts.size).put("wallCaptureMs",wall)
                .put("cpuCaptureMs",cpu).put("maxInputGapMs",source.maxDeliveryGap))
            until("drain",900) {
                poll(id)
                check(call("engine").getString("state") == "ready")
                delays.size == parts.size && completedThrough == finalMedia && queued.isEmpty()
            }
            val drained = now()-stop
            val metrics = compare(id,source,parts).put("segments",parts.size)
                .put("wallCaptureMs",wall).put("cpuCaptureMs",cpu).put("drainMs",drained)
                .put("maxInputGapMs",source.maxDeliveryGap).put("verifiedBytes",audit.getLong("bytes"))
                .put("frameGaps",audit.getInt("gaps"))
            report("passed",metrics)
        } catch (problem: Throwable) {
            report("failed")
            throw problem
        } finally {
            Capture.command("stop")
            until("cleanup",40) { Capture.status == "idle" }
            if (Integration.enabled(ctx)) call("removeEngine")
            session?.let { if (Archive.dir(ctx,it).exists()) Archive.delete(ctx,it) }
            InputFactory.synthetic = null
            screen.finishTestScreen()
        }
    }
}
