package org.chronicleatlas.app

/**
 * CI-only ablation. A changing volume envelope alone should not turn stationary
 * filtered noise into an enrollment sample. Compare the high-frequency share
 * of each active frame to the other active frames in the same observation.
 */
internal fun sufficientRelativeChange(pcm: FloatArray): Boolean {
    if (!sufficientVoice(pcm)) return false
    val width = 320
    val power = DoubleArray(pcm.size/width)
    val ratio = DoubleArray(power.size)
    for (k in power.indices) {
        var sum = 0.0
        var energy = 0.0
        var difference = 0.0
        var prior = pcm[k*width].toDouble()
        for (i in k*width until (k+1)*width) {
            val value = pcm[i].toDouble()
            sum += value
            energy += value*value
            val delta = value-prior
            difference += delta*delta
            prior = value
        }
        power[k] = maxOf(0.0, energy-sum*sum/width)
        ratio[k] = difference / maxOf(1e-12, power[k])
    }
    val threshold = power.sortedArray()[power.size*9/10]*.001
    var n = 0
    for (k in power.indices) if (power[k] >= threshold) {
        ratio[n++] = ratio[k]
    }
    if (n < 24) return false
    ratio.sort(0, n)
    return ratio[n*9/10] >= 1.8*ratio[n/10]
}
