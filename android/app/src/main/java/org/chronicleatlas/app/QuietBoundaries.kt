package org.chronicleatlas.app

/**
 * Associate each submitted input peak with the same ordinal AAC packet without keeping PCM.
 * A codec can hold several inputs before it returns any packets. A missing or overwritten
 * peak is treated as loud. The ordinary maximum remains in force even on unusual codecs.
 * Six adjacent quiet inputs leave a margin for AAC overlap and encoder delay.
 */
internal class QuietBoundaries(private val limit: Int) {
    private val peaks = IntArray(64)
    private var submitted = 0L
    private var emitted = 0L
    private var count = 0
    private var detector = SpeechCut(limit)

    fun submit(peak: Int) {
        require(peak in 0..32768)
        peaks[(submitted%peaks.size).toInt()] = peak
        submitted++
    }

    fun output(): Boolean {
        val depth = submitted-emitted
        val peak = if (depth in 1L..peaks.size.toLong()) peaks[(emitted%peaks.size).toInt()] else 32768
        emitted++
        if (!detector.shouldSeal(++count,peak)) return false
        detector = SpeechCut(limit)
        count = 0
        return true
    }
}
