package org.chronicleatlas.app

/** A recording keeps its chosen encoding settings across pauses and later preference edits. */
internal data class RecordingProfile(
    val segmentSeconds: Int = 30,
    val bitrateKbps: Int = Adts.BITRATE / 1000,
    val quietCuts: Boolean = false
) {
    val segmentFrames = when (segmentSeconds) {
        10 -> 234
        15 -> 352
        30 -> Adts.SEGMENT_FRAMES
        else -> throw IllegalArgumentException("Unsupported segment length")
    }

    init {
        require(bitrateKbps == 32 || bitrateKbps == 48 || bitrateKbps == 64)
    }

    val bitsPerSecond get() = bitrateKbps * 1000

    companion object {
        /** Older sessions only recorded at 48 kbit/s with the original 704-frame rollover. */
        fun restored(seconds: Int?, bitrate: Int?, quietCuts: Boolean = false) = RecordingProfile(
            seconds?.takeIf { it in setOf(10, 15, 30) } ?: 30,
            bitrate?.takeIf { it in setOf(32, 48, 64) } ?: Adts.BITRATE / 1000,
            quietCuts
        )
    }
}
