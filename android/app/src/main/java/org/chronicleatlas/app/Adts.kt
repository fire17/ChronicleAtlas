package org.chronicleatlas.app

import java.io.File

/** AAC-LC, 24 kHz, one channel, no optional ADTS CRC, one access unit per frame. */
internal object Adts {
    const val RATE = 24_000
    const val SAMPLES = 1_024
    const val HEADER = 7
    const val BITRATE = 48_000
    const val SEGMENT_FRAMES = 704 // 30.037 s, never reset an encoder at a file boundary
    const val SYNC_FRAMES = 47 // 2.005 s

    fun paddingSamples(samples: Long): Int = (SAMPLES - (samples % SAMPLES).toInt()) % SAMPLES
    /**
     * Empty EOS can end this stream while the last two PCM frames are still in the encoder.
     * Bound optional vendor metadata and never create a silent recording with no input.
     */
    fun flushFrames(submittedSamples: Long, delayHint: Int?): Int {
        if (submittedSamples <= 0) return 0
        val delay = (delayHint ?: 0).coerceIn(2*SAMPLES,8*SAMPLES)
        return (delay+SAMPLES-1)/SAMPLES
    }

    private const val FRAME_TICKS = SAMPLES * 1000L
    fun ms(frames: Long): Long =
        frames / RATE * FRAME_TICKS + frames % RATE * FRAME_TICKS / RATE

    /** The most recent frame whose published integer timestamp is no later than the target. */
    fun frameAt(ms: Long): Long =
        ms / FRAME_TICKS * RATE + ((ms % FRAME_TICKS + 1) * RATE - 1) / FRAME_TICKS

    data class Seek(val positionMs: Long, val firstFrame: Long, val skipSamples: Int)

    /** Decode prior access units for AAC overlap, but never play their PCM prefix. */
    fun seek(wantedMs: Long, totalFrames: Long): Seek {
        require(totalFrames > 0)
        val position = wantedMs.coerceIn(0L,ms(totalFrames)-1)
        val frame = frameAt(position)
        val first = maxOf(0L,frame-2)
        val phase = frame % RATE * FRAME_TICKS % RATE
        val within = maxOf(0L,(position-ms(frame))*RATE-phase) / 1000
        return Seek(position,first,((frame-first)*SAMPLES+within).toInt())
    }

    fun header(out: ByteArray, payload: Int) {
        require(payload in 1..(8191 - HEADER))
        val size = payload + HEADER
        out[0] = 0xff.toByte()
        out[1] = 0xf1.toByte()
        out[2] = 0x58 // AAC-LC, sampling frequency index 6
        out[3] = (0x40 or (size shr 11)).toByte()
        out[4] = (size shr 3).toByte()
        out[5] = ((size shl 5) or 0x1f).toByte()
        out[6] = 0xfc.toByte()
    }

    /** Length of exactly one valid frame, or zero when the next frame is torn. */
    fun size(data: ByteArray, i: Int, limit: Int = data.size): Int {
        if (i < 0 || i > limit - HEADER || limit > data.size) return 0
        if (data[i] != 0xff.toByte() || data[i+1] != 0xf1.toByte() ||
            data[i+2] != 0x58.toByte() || (data[i+3].toInt() and 0xfc) != 0x40 ||
            data[i+6] != 0xfc.toByte()) return 0
        val length = ((data[i+3].toInt() and 3) shl 11) or
            ((data[i+4].toInt() and 255) shl 3) or ((data[i+5].toInt() and 255) shr 5)
        return if (length > HEADER && length <= limit - i) length else 0
    }

    data class Scan(val frames: Long, val bytes: Int)

    fun scan(bytes: ByteArray): Scan {
        var cursor = 0
        var frames = 0L
        while (cursor < bytes.size) {
            val length = size(bytes, cursor)
            if (length == 0) break
            cursor += length
            frames++
        }
        return Scan(frames, cursor)
    }

    /** Only ever used for an individual bounded segment, never an entire recording. */
    fun inspect(file: File): Scan {
        require(file.length() <= 8191L * SEGMENT_FRAMES)
        return scan(file.readBytes())
    }
}

internal data class Segment(val file: File, val startFrame: Long, val frames: Long, val startedAt: Long) {
    val offsetMs get() = Adts.ms(startFrame)
    val durationMs get() = Adts.ms(startFrame + frames) - offsetMs

    fun audio(): ByteArray {
        require(frames in 1L..Adts.SEGMENT_FRAMES.toLong() && file.length() in frames*8..frames*8191)
        val bytes = file.readBytes()
        val scan = Adts.scan(bytes)
        check(scan.frames == frames && scan.bytes == bytes.size)
        return bytes
    }

    companion object {
        private val name = Regex("""([0-9]{16})_([0-9]{1,15})\.aac""")
        fun entries(dir: File): List<Segment> =
            dir.listFiles().orEmpty().mapNotNull { file ->
                val match = name.matchEntire(file.name) ?: return@mapNotNull null
                Segment(file, match.groupValues[1].toLong(), 0, match.groupValues[2].toLong())
            }.sortedBy { it.startFrame }

        fun read(dir: File): List<Segment> {
            val entries = entries(dir)
            return entries.mapIndexed { i, entry ->
                val frames = entries.getOrNull(i+1)?.let { it.startFrame - entry.startFrame }
                    ?: Adts.inspect(entry.file).frames
                check(frames in 1L..Adts.SEGMENT_FRAMES.toLong())
                entry.copy(frames = frames)
            }
        }
    }
}
