package org.chronicleatlas.app

/**
 * Optional recording policy. Given the peak of each successive 1024-sample PCM frame at
 * 24 kHz, prefer a quarter second of low energy near the planned checkpoint.
 * The current checkpoint length is always the hard maximum. No lookahead,
 * samples, voice inference, files or allocations on the frame path.
 */
internal class SpeechCut(private val maxFrames:Int) {
    init { require(maxFrames in 10..1000) }
    private val earliest=maxOf(maxFrames-58,maxFrames*3/4)
    private var quiet=0
    private var floor=32768.0
    private var reference=0.0
    private var frame=0
    fun shouldSeal(segmentFrames:Int,peak:Int):Boolean {
        require(segmentFrames==frame+1 && peak in 0..32768)
        frame=segmentFrames
        if (frame>=maxFrames) return true
        val p=peak.toDouble()
        // Fast decay toward quieter background, slow rise. A single click
        // cannot increase the reference faster than one quarter of its value.
        floor=if (p<floor) .4*floor+.6*p else minOf(p,floor*1.025+1)
        reference=if (p>reference) .75*reference+.25*p else .992*reference
        val nearFloor=minOf(floor*2.5+8,reference*.12)
        val threshold=maxOf(48.0,minOf(720.0,nearFloor))
        quiet=if (p<=threshold) quiet+1 else 0
        return frame>=earliest && quiet>=6
    }
}
