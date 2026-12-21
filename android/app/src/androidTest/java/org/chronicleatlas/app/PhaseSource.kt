package org.chronicleatlas.app

import android.content.Context
import android.media.MediaCodec
import android.media.MediaFormat
import android.os.SystemClock
import org.json.JSONArray
import org.json.JSONObject
import java.nio.ByteBuffer
import java.nio.ByteOrder
import kotlin.math.abs
import kotlin.math.sqrt

/**
 * A single PCM stream, a single production encoder pass and a single continuous reference decode.
 * Every variant receives exactly the same AAC bytes. Each cell starts on an AAC frame boundary.
 */
internal class PhaseSource(ctx: Context) : AudioInput {
    companion object {
        const val FRAMES = 1008
        const val SAMPLES = FRAMES*Adts.SAMPLES
        const val BLOCK = Adts.RATE/50
        const val FLOOR = 184
    }
    data class Cell(val name: String, val lead: Int)
    val bytes = ctx.assets.open("pace.pcm").use { it.readBytes() }
    val split = ctx.assets.open("pace.split").bufferedReader().use { it.readText().trim().toInt() }
    val length = bytes.size/2
    private val pcm = ShortArray(length).also {
        ByteBuffer.wrap(bytes).order(ByteOrder.LITTLE_ENDIAN).asShortBuffer().get(it)
    }
    private val anchor = 704*Adts.SAMPLES
    private val firstEnd = split-Adts.RATE

    // Pick a high-energy point shared by 3 x 234 and 1 x 704 frames. Include an extra
    // frame in the search margin for AAC delay. Actual alignment is measured after capture.
    private fun active(start: Int, end: Int): Int {
        val margin = 5*BLOCK
        return (start+margin+3*Adts.SAMPLES..end-margin step BLOCK/2).maxBy { at ->
            (0..3).minOf { n ->
                val i = at-n*Adts.SAMPLES
                minOf(rms(pcm,i-BLOCK),rms(pcm,i))
            }
        }
    }
    val cells = listOf(
        Cell("lead-250",Adts.RATE/4),
        Cell("lead-1500",3*Adts.RATE/2),
        Cell("lead-8000",8*Adts.RATE),
        Cell("before",anchor+Adts.RATE/3),
        Cell("first",anchor-active(0,firstEnd)),
        Cell("gap",anchor-(split-Adts.RATE/2)),
        Cell("second",anchor-active(split,length)),
        Cell("after",anchor-length-Adts.RATE/3)
    )
    val totalFrames = cells.size*FRAMES
    val total = totalFrames*Adts.SAMPLES
    val peaks = IntArray(totalFrames)
    @Volatile var position = 0
    private val zero = ByteArray(Adts.SAMPLES*2)
    private lateinit var decoded: ShortArray
    var delay = 0
        private set
    private lateinit var fit: List<Int>

    init {
        check(bytes.size%2 == 0 && firstEnd > Adts.RATE && length-split > Adts.RATE)
        check(cells.all { it.lead > 0 && it.lead+length+Adts.RATE/2 < SAMPLES })
        for ((index,cell) in cells.withIndex()) {
            for (i in pcm.indices) {
                val frame = index*FRAMES+(cell.lead+i)/Adts.SAMPLES
                peaks[frame] = maxOf(peaks[frame],abs(pcm[i].toInt()))
            }
        }
    }

    override fun start() {}
    override fun stop() {}
    override fun release() {}
    override fun read(buffer: ByteBuffer, length: Int): Int {
        if (position >= total) return 0
        check(length == zero.size && position%Adts.SAMPLES == 0)
        val offset = position%SAMPLES-cells[position/SAMPLES].lead
        buffer.put(zero)
        val left = maxOf(offset,0)
        val right = minOf(offset+Adts.SAMPLES,this.length)
        if (right > left) {
            buffer.position(2*(left-offset))
            buffer.put(bytes,left*2,(right-left)*2)
        }
        position += Adts.SAMPLES
        return length
    }

    fun origin(index: Int) = SAMPLES*index+cells[index].lead+delay

    /** Estimate delay once by normalized sample correlation, then validate every other copy. */
    fun locate(parts: List<Segment>): JSONObject {
        val count = parts.sumOf { it.frames }.toInt()
        check(count in totalFrames..totalFrames+4)
        decoded = decodeProbe(packets(parts),count)
        check(decoded.size >= total)
        val peak = (0..firstEnd-BLOCK step BLOCK).maxBy { rms(pcm,it) }
        val start = (peak-Adts.RATE/4).coerceIn(0,firstEnd-Adts.RATE/2)
        fun similarity(index: Int, shift: Int): Double {
            val base = SAMPLES*index+cells[index].lead+shift
            var cross = 0L
            var ref = 0L
            var signal = 0L
            for (i in start until start+Adts.RATE/2 step 8) {
                val a = pcm[i].toLong()
                val b = decoded[base+i].toLong()
                cross += a*b
                ref += a*a
                signal += b*b
            }
            return if (signal > 0 && ref > 0) cross/sqrt(signal.toDouble()*ref) else 0.0
        }
        delay = (-2*Adts.SAMPLES..4*Adts.SAMPLES).maxBy { similarity(0,it) }
        fit = cells.indices.map { (similarity(it,delay)*1000).toInt() }
        check(fit.all { it >= 600 }) { "Could not align the decoded synthetic waveform" }
        return JSONObject().put("aacDelaySamples",delay).put("similarityPermille",JSONArray(fit))
            .put("inputFrames",totalFrames).put("encoderTailFrames",count-totalFrames)
            .put("cellFrames",FRAMES).put("cellCount",cells.size)
    }

    fun reference(frame: Long, length: Int): ShortArray {
        val start = frame.toInt()*Adts.SAMPLES
        return decoded.copyOfRange(start,start+length)
    }

    private fun rms(data: ShortArray, offset: Int): Int {
        var sum = 0L
        for (i in maxOf(0,offset) until minOf(data.size,offset+BLOCK)) {
            val value = data[i].toLong()
            sum += value*value
        }
        return sqrt(sum.toDouble()/BLOCK).toInt()
    }

    // [immediately before, immediately after, loudest preceding block, loudest following block].
    // A 100 ms flank contains five adjacent 20 ms blocks. Outside the reference clip is zero.
    private fun levels(data: ShortArray, edge: Int) = listOf(
        rms(data,edge-BLOCK),rms(data,edge),
        (1..5).maxOf { rms(data,edge-it*BLOCK) },(0 until 5).maxOf { rms(data,edge+it*BLOCK) }
    )

    fun cut(index: Int, frame: Long): JSONObject {
        val edge = frame.toInt()*Adts.SAMPLES
        val pos = edge-origin(index)
        val section = when {
            pos < 0 -> "before"
            pos < firstEnd -> "first"
            pos < split -> "gap"
            pos < length -> "second"
            else -> "after"
        }
        val decodedLevels = levels(decoded,edge)
        return JSONObject().put("frame",frame-index*FRAMES).put("relativeSamples",pos).put("region",section)
            .put("submitted",JSONArray(levels(pcm,pos+delay))).put("aligned",JSONArray(levels(pcm,pos)))
            .put("decoded",JSONArray(decodedLevels))
            .put("active20",decodedLevels[0] >= FLOOR && decodedLevels[1] >= FLOOR)
            .put("active100",decodedLevels[2] >= FLOOR && decodedLevels[3] >= FLOOR)
    }
}

internal fun packets(parts: List<Segment>): Sequence<ByteArray> = sequence {
    for (part in parts) {
        val bytes = part.audio()
        var cursor = 0
        while (cursor < bytes.size) {
            val length = Adts.size(bytes,cursor)
            check(length > 0)
            yield(bytes.copyOfRange(cursor,cursor+length))
            cursor += length
        }
    }
}


/** Shared AAC-LC path for the continuous reference and the independent startup probes. */
internal fun decodeProbe(data: Sequence<ByteArray>, count: Int): ShortArray {
    val decoded = ShortArray(count*Adts.SAMPLES)
    val codec = MediaCodec.createDecoderByType(MediaFormat.MIMETYPE_AUDIO_AAC)
    var written = 0
    try {
        val format = MediaFormat.createAudioFormat(MediaFormat.MIMETYPE_AUDIO_AAC,Adts.RATE,1)
        format.setByteBuffer("csd-0",ByteBuffer.wrap(byteArrayOf(0x13,0x08)))
        codec.configure(format,null,null,0)
        codec.start()
        val info = MediaCodec.BufferInfo()
        val frames = data.iterator()
        val expires = SystemClock.elapsedRealtime()+180000
        var sent = 0L
        var ending = false
        while (true) {
            check(SystemClock.elapsedRealtime() < expires)
            if (!ending) {
                val slot = codec.dequeueInputBuffer(2000)
                if (slot >= 0) {
                    ending = !frames.hasNext()
                    val size = if (ending) 0 else {
                        val packet = frames.next()
                        checkNotNull(codec.getInputBuffer(slot)).apply {
                            clear()
                            put(packet,Adts.HEADER,packet.size-Adts.HEADER)
                        }
                        packet.size-Adts.HEADER
                    }
                    codec.queueInputBuffer(slot,0,size,sent++*Adts.SAMPLES*1_000_000L/Adts.RATE,
                        if (ending) MediaCodec.BUFFER_FLAG_END_OF_STREAM else 0)
                }
            }
            val output = codec.dequeueOutputBuffer(info,2000)
            if (output >= 0) {
                try {
                    if (info.size > 0) {
                        val buffer = checkNotNull(codec.getOutputBuffer(output)).order(ByteOrder.LITTLE_ENDIAN)
                        buffer.position(info.offset)
                        buffer.asShortBuffer().get(decoded,written,info.size/2)
                        written += info.size/2
                    }
                } finally {
                    codec.releaseOutputBuffer(output,false)
                }
                if (info.flags and MediaCodec.BUFFER_FLAG_END_OF_STREAM != 0) break
            }
        }
    } finally {
        runCatching { codec.stop() }
        codec.release()
    }
    check(written > 0)
    return if (written == decoded.size) decoded else decoded.copyOf(written)
}
