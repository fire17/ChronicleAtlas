package org.chronicleatlas.app

/**
 * Experimental veto before embedding clean, isolated 16 kHz mono regions.
 * A pass gives no evidence of identity. A veto must keep the transcript.
 */
internal fun sufficientVoice(pcm: FloatArray): Boolean {
    if (pcm.size !in 16_000..128_000) return false
    val size = 320 // 20 ms
    val count = pcm.size / size
    val power = DoubleArray(count)
    var structured = 0
    for (frame in 0 until count) {
        var sum = 0.0
        var squared = 0.0
        var lag = 0.0
        var previous = 0.0
        val start = frame * size
        for (i in start until start+size) {
            val sample = pcm[i].toDouble()
            if (!sample.isFinite()) return false
            sum += sample
            squared += sample*sample
            lag += previous*sample
            previous = sample
        }
        val dc = sum*sum/size
        val energy = maxOf(0.0, squared-dc)
        power[frame] = energy/size
        if (energy > 1e-12*size && lag-dc > .5*energy) structured++
    }
    // A last incomplete frame cannot provide positive support.
    for (i in count*size until pcm.size) if (!pcm[i].isFinite()) return false
    if (structured < maxOf(8, count/8)) return false
    power.sort()
    val upper = power[count*9/10]
    if (upper <= 1e-12 || upper < 2*power[count/10]) return false
    val floor = upper*.001
    val active = power.count { it >= floor }
    return active >= 24 && active*5 >= 2*count
}
