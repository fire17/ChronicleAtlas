package org.chronicleatlas.app

import android.content.Context
import android.os.Debug
import android.os.SystemClock
import org.json.JSONObject
import java.io.File
import java.nio.ByteBuffer
import java.nio.ByteOrder
import kotlin.math.abs
import kotlin.math.ceil
import kotlin.math.sqrt

/**
 * Observes the production analysis queue on a disposable emulator. The empty marker tells
 * the isolated PulseAudio controller when to start generating speech. No microphone replacement.
 */
internal class LockedInference(private val ctx: Context, private val seconds: Long, val period: Int,
                               val review: Boolean, val quiet: Boolean, val captions: Boolean, hold: Boolean) {
    private val backlog = if (hold) BacklogProbe(ctx,period) else null
    private val request = File(ctx.cacheDir,"atlas-voice-request")
    private val database get() = Integration.db(ctx).readableDatabase
    private val pending = mutableMapOf<Long,Long>()
    private val latencies = mutableListOf<Long>()
    private var through = 0L
    private var reviewFallback = false
    private var peakPending = 0
    private var peakPendingMs = 0L
    private var pollGap = 0L
    private var previous = 0L
    private var lockedCompletions = 0
    private var lockedEvidence = 0
    private var peakNative = 0L
    private var stopped = 0L
    private var liveCompletions = 0
    private var drainMs = 0L
    private var captionVisibleMs = 0L
    private var captionPssKiB = 0
    private var captionClosed = false
    private var captionCompletedAtMs = 0L
    private val profile = RecordingProfile(period,48,quiet)
    private val earliestSeal = Adts.ms((profile.segmentFrames - (if (quiet) 58 else 0)).toLong())

    private fun now() = SystemClock.elapsedRealtime()

    private fun call(action: String) = checkNotNull(Integration.call(checkNotNull(Capture.screen.get()),
        JSONObject().put("action",action))).also { check(it.getBoolean("ok")) }

    fun prepare() {
        check(!request.exists())
        check(seconds in setOf(180L,900L,3600L,10800L) && period in setOf(10,30))
        Archive.configure(ctx,JSONObject().put("segmentSeconds",period).put("bitrateKbps",48)
            .put("quietCuts",quiet))
        check(Archive.profile(ctx) == profile)
        call("installEngine")
    }

    fun ready(): Boolean {
        val status = call("engine").getString("state")
        check(status != "error")
        return status == "ready"
    }

    fun prepareReview() {
        check(review && ReviewPack.supported(ctx))
        val request = JSONObject().put("action","installReview").put("consent",true)
        check(Integration.call(checkNotNull(Capture.screen.get()),request)?.getBoolean("ok") == true)
    }

    fun reviewReady(): Boolean {
        val status = call("engine")
        val state = status.getString("reviewState")
        check(state != "error" && state != "absent")
        reviewFallback = reviewFallback || status.optBoolean("reviewFallback")
        return state == "ready"
    }

    fun prepareCaptions() {
        check(captions)
        val request = JSONObject().put("action","installHebrew").put("consent",true)
        check(Integration.call(checkNotNull(Capture.screen.get()),request)?.getBoolean("ok") == true)
    }

    fun captionsReady(): Boolean {
        val status = call("engine")
        val state = status.getString("hebrewState")
        check(state != "error" && state != "absent")
        return state == "ready" && status.getBoolean("hebrewEnabled") && status.getBoolean("captionAvailable")
    }

    /** Exercise lifecycle only. Do not mix preview-language processing into the English fixture. */
    fun restoreMultilingual(id: String, visibleMs: Long, pss: Int) {
        check(captions && visibleMs >= 3200 && pss > 0 && Capture.id == id && !LiveCaptions.activeFor(id))
        val request = JSONObject().put("action","selectHebrew").put("enabled",false)
        check(Integration.call(checkNotNull(Capture.screen.get()),request)?.getBoolean("ok") == true)
        check(HebrewPack.activeDir(ctx) == null)
        captionCompletedAtMs = Capture.elapsedMs
        check(captionCompletedAtMs < earliestSeal)
        check(checkNotNull(Archive.read(Archive.dir(ctx,id))).getInt("segments") == 0)
        captionVisibleMs = visibleMs
        captionPssKiB = pss
        captionClosed = true
        Capture.changed()
    }

    fun signal() {
        backlog?.hold()
        check(request.createNewFile())
    }

    fun stop() {
        stopped = now()
        liveCompletions = latencies.size
    }

    fun close() {
        backlog?.close()
        if (request.exists()) request.delete()
        if (Integration.enabled(ctx)) call("removeEngine")
    }

    fun poll(id: String, locked: Boolean) {
        check(Integration.enabled(ctx))
        if (captions && (locked || captionClosed)) check(captionClosed && !LiveCaptions.activeFor(id))
        val time = now()
        peakNative = maxOf(peakNative,Debug.getNativeHeapAllocatedSize())
        if (previous > 0 && stopped == 0L) pollGap = maxOf(pollGap,time-previous)
        previous = time
        val last = through
        var audio = 0L
        database.rawQuery("SELECT pos,duration,done FROM segments WHERE s=? AND pos>=? ORDER BY pos",
            arrayOf(id,through.toString())).use { cursor ->
            while (cursor.moveToNext()) {
                val offset = cursor.getLong(0)
                val duration = cursor.getLong(1)
                val first = pending.getOrPut(offset) { time }
                when (cursor.getInt(2)) {
                    0 -> audio += duration
                    1 -> {
                        check(offset == through)
                        latencies.add(time-first)
                        through += duration
                        pending.remove(offset)
                        if (locked) lockedCompletions++
                    }
                    else -> error("Analysis failed")
                }
            }
        }
        if (locked && through > last) {
            database.rawQuery("SELECT count(*) FROM evidence WHERE s=? AND pos>=? AND pos<?",
                arrayOf(id,last.toString(),through.toString())).use {
                check(it.moveToFirst())
                lockedEvidence += it.getInt(0)
            }
        }
        peakPending = maxOf(peakPending,pending.size)
        peakPendingMs = maxOf(peakPendingMs,audio)
        backlog?.observe(id,locked,through,pending.size,audio)
    }

    fun drained(id: String, parts: List<Segment>, totalMs: Long): Boolean {
        poll(id,false)
        check(ready() && (!review || reviewReady()))
        if (latencies.size != parts.size || through != totalMs || pending.isNotEmpty()) return false
        drainMs = now()-stopped
        return true
    }

    fun status(target: JSONObject) {
        fun p(q: Double) = if (latencies.isEmpty()) -1L else latencies.sorted()[ceil(q*latencies.size).toInt()-1]
        backlog?.status(target)
        target.put("reviewRequested",review).put("reviewFallback",reviewFallback).put("quietCuts",quiet)
            .put("captionRequested",captions).put("captionVisibleMs",captionVisibleMs)
            .put("captionPssKiB",captionPssKiB).put("captionClosed",captionClosed)
            .put("captionCompletedAtMs",captionCompletedAtMs)
        target.put("windowSeconds",period).put("doneThroughMs",through).put("completedSegments",latencies.size)
            .put("completedLive",if (stopped == 0L) latencies.size else liveCompletions)
            .put("lockedCompletions",lockedCompletions).put("lockedEvidenceRows",lockedEvidence)
            .put("pending",pending.size).put("maxPending",peakPending).put("maxPendingMediaMs",peakPendingMs)
            .put("observedPollGapMaxMs",pollGap).put("peakNativeHeapBytes",peakNative)
            .put("completionP50Ms",p(0.5)).put("completionP95Ms",p(0.95)).put("drainMs",drainMs)
    }

    /**
     * Match 20 ms RMS envelopes in saved AAC against the generated PCM, independent of ASR.
     * Search around each expected 30 s repeat. This estimates fixture starts, not word boundaries.
     * Decode one saved segment at a time, after recording and draining have finished.
     */
    private fun anchors(parts: List<Segment>, target: JSONObject): LongArray {
        val bytes = ctx.assets.open("pace.pcm").use { it.readBytes() }
        val clip = ByteBuffer.wrap(bytes).order(ByteOrder.LITTLE_ENDIAN)
        val ref = DoubleArray(bytes.size/(480*2)) {
            var energy = 0.0
            repeat(480) {
                val value = clip.short/32768.0
                energy += value*value
            }
            sqrt(energy/480)
        }
        val waveform = DoubleArray((through/20+2).toInt())
        for (part in parts) {
            val data = pcm16k(part.file)
            val start = part.offsetMs*16
            try {
                for (i in data.indices) {
                    val bin = ((start+i)/320).toInt()
                    if (bin < waveform.size) waveform[bin] += data[i].toDouble()*data[i]
                }
            } finally { data.fill(0f) }
        }
        for (i in waveform.indices) waveform[i] = sqrt(waveform[i]/320)
        val referencePower = ref.sumOf { it*it }
        val size = (seconds/30).toInt()
        val anchors = LongArray(size)
        val correlations = IntArray(size)
        for (index in anchors.indices) {
            val expected = index*1500
            var best = 0.0
            for (offset in maxOf(0,expected-200)..minOf(waveform.size-ref.size,expected+300)) {
                var product = 0.0
                var power = 0.0
                for (i in ref.indices) {
                    val level = waveform[offset+i]
                    product += level*ref[i]
                    power += level*level
                }
                if (power < referencePower*0.0001) continue
                val similarity = product/sqrt(power*referencePower)
                if (similarity > best) {
                    anchors[index] = offset*20L
                    best = similarity
                }
            }
            correlations[index] = (best*1000).toInt()
        }
        val deltas = anchors.mapIndexed { i,at -> at-anchors.first()-i*30000L }
        target.put("signalPairs",size).put("signalPairsMatched",correlations.count { it >= 400 })
            .put("envelopeMinPermille",correlations.minOrNull()).put("envelopeMedianPermille",correlations.sorted()[size/2])
            .put("firstPairStartMs",anchors.first()).put("lastPairDriftMs",deltas.last())
            .put("maxPairDriftMs",deltas.maxOf { abs(it) })
        return anchors
    }

    fun measure(id: String, parts: List<Segment>, target: JSONObject) {
        val start = now()
        val metadata = checkNotNull(Archive.read(Archive.dir(ctx,id)))
        check(metadata.getBoolean("quietCuts") == quiet)
        check(!captions || captionClosed)
        val full = parts.dropLast(1)
        val limit = profile.segmentFrames.toLong()
        check(full.isNotEmpty() && full.all { it.frames in limit-58..limit })
        val early = full.count { it.frames < limit }
        check((early > 0) == quiet) { "No observed change in the selected recording policy" }
        target.put("earlySeals",early).put("minimumFullFrames",full.minOf { it.frames })
            .put("maximumFullFrames",full.maxOf { it.frames })
        val offsets = anchors(parts,target)
        if (target.getInt("signalPairsMatched") < offsets.size) return
        val split = ctx.assets.open("pace.split").bufferedReader().use { it.readText().trim().toLong() }
        val samples = ctx.assets.open("pace.pcm").use { it.readBytes().size/2 }
        val scores = PacedScores(offsets.size,30L*Adts.RATE,0,split,true,offsets,samples,
            parts.map { it.offsetMs until it.offsetMs+it.durationMs })
        database.rawQuery("SELECT payload FROM evidence WHERE s=? ORDER BY pos",arrayOf(id)).use { rows ->
            while (rows.moveToNext()) {
                val item = JSONObject(rows.getString(0))
                val begin = item.getLong("start_ms")
                val end = item.getLong("end_ms")
                check(!item.getBoolean("verified") && item.getString("sessionId") == id)
                if (captions) check(item.getString("model").startsWith("whisper-base-int8/"))
                check(begin >= 0 && end > begin && end <= through)
                val i = parts.binarySearchBy(begin) { it.offsetMs }
                val index = if (i >= 0) i else -i-2
                val part = parts[index]
                check(end <= part.offsetMs+part.durationMs)
                check(item.getLong("startedAt") == part.startedAt+begin-part.offsetMs)
                check(item.getLong("endAt") == part.startedAt+end-part.offsetMs)
                scores.add(item,index)
            }
        }
        target.put("scores",scores.summary()).put("postAnalysisMs",now()-start)
        backlog?.verifyReplay(id,parts,target)
    }
}
