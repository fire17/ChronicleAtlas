package org.chronicleatlas.app

import android.annotation.SuppressLint
import android.content.Context
import android.media.AudioRecord
import android.media.AudioTimestamp
import android.os.SystemClock
import org.json.JSONArray
import org.json.JSONObject
import java.io.File
import java.nio.ByteBuffer

/** Disposable runner only. Delay the debug storage check immediately following fd.sync(). */
internal class PressureSession(private val ctx: Context, val trial: String) {
    private val request = File(ctx.cacheDir,"atlas-voice-request")
    private val pauses = intArrayOf(300,800,1300,2300,3500)
    private val readings = mutableListOf<JSONObject>()
    private var record: AudioRecord? = null
    private var rate = 0
    private var readFrames = 0L
    private var capacity = 0
    private var openings = 0
    private val stamp = AudioTimestamp()
    private var timestampCount = 0
    @Volatile private var active: String? = null

    fun prepare() {
        check(!request.exists() && InputFactory.synthetic == null)
        check(InputFactory.checkpoint == null && InputFactory.hardware == null)
        check(trial in setOf("control","blocked","buffered"))
        InputFactory.hardware = ::open
        InputFactory.checkpoint = ::checkpoint
    }

    @SuppressLint("MissingPermission") // Service verified RECORD_AUDIO before opening its reader.
    private fun open(requested: Int): AudioInput {
        val builder = HardwareInput.configure(requested)
        if (trial == "buffered") builder.setBufferSizeInBytes(5*requested*2)
        val input = builder.build()
        val normal = HardwareInput(input)
        return object : AudioInput by normal {
            override fun start() {
                normal.start()
                record = input
                rate = input.sampleRate
                capacity = input.bufferSizeInFrames
                openings++
            }
            override fun read(buffer: ByteBuffer, length: Int): Int {
                val n = normal.read(buffer,length)
                if (n > 0) readFrames += n/2
                return n
            }
        }
    }

    fun signal(id: String) {
        active = id
        check(request.createNewFile())
    }

    private fun sample(row: JSONObject, label: String) {
        val source = checkNotNull(record)
        val result = runCatching { source.getTimestamp(stamp,AudioTimestamp.TIMEBASE_MONOTONIC) }.getOrNull()
        if (result == AudioRecord.SUCCESS) {
            timestampCount++
            val age = (System.nanoTime()-stamp.nanoTime)/1_000_000L
            row.put(label+"FrameLagMs",(stamp.framePosition-readFrames)*1000L/rate)
                .put(label+"TimestampAgeMs",age)
        }
    }

    private fun checkpoint(folder: File) {
        if (folder.name != active || Capture.status != "recording") return
        val prior = readings.lastOrNull()
        if (prior != null && !prior.has("nextAcceptedMs")) {
            prior.put("nextAcceptedMs",readFrames*1000L/rate)
            sample(prior,"next")
        }
        val i = readings.size
        if (i >= pauses.size || Capture.savedMs < 14000L+i*20000L) return
        val delay = if (trial == "control") 0 else pauses[i]
        val row = JSONObject().put("requestedMs",delay).put("savedMs",Capture.savedMs)
            .put("acceptedMs",readFrames*1000L/rate)
        sample(row,"before")
        val start = SystemClock.elapsedRealtime()
        if (delay > 0) Thread.sleep(delay.toLong())
        row.put("elapsedMs",SystemClock.elapsedRealtime()-start)
        sample(row,"after")
        readings.add(row)
    }

    fun measure(parts: List<Segment>, result: JSONObject) {
        check(openings == 1 && readings.size == pauses.size && rate > 0 && capacity > 0)
        val count = parts.sumOf { it.frames }.toInt()
        check(count in 1..3200)
        val decoded = decodeProbe(packets(parts),count)
        val markers = try { PressureMarkers(decoded) } finally { decoded.fill(0) }
        result.put("pressureTrial",trial).put("sourceHz",rate).put("bufferFrames",capacity)
            .put("acceptedMs",readFrames*1000L/rate).put("bufferMs",capacity*1000L/rate)
            .put("timestamps",timestampCount)
        markers.summary(result)
        for (row in readings) markers.describe(row,row.getLong("acceptedMs"))
        result.put("stalls",JSONArray(readings))
    }

    fun verify(result: JSONObject) {
        check(result.getInt("frameGaps") == 0 && readings.all { it.has("nextAcceptedMs") })
        check(readings.all { it.getLong("elapsedMs") >= it.getLong("requestedMs")-5 })
        val drift = kotlin.math.abs(result.getLong("driftMs"))
        val loss = kotlin.math.abs(result.getInt("sourceTimeLostMs"))
        val matched = result.getInt("matchedMarkers")
        // The current short-queue case is intentionally overloaded. Report loss separately.
        if (trial == "blocked") {
            check(drift < 12_000L && loss < 12_000 && matched >= PressureMarkers.EXPECTED*8/10)
        } else {
            check(drift < 1_500L && loss < 500 && matched >= PressureMarkers.EXPECTED*95/100)
        }
    }

    fun close() {
        active = null
        InputFactory.checkpoint = null
        InputFactory.hardware = null
        record = null
        request.delete()
    }
}
