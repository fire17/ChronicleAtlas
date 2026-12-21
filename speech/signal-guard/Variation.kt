package org.chronicleatlas.app

/** Research check for gain-varying noise with nearly fixed spectral shape. */
internal fun sufficientVariation(pcm: FloatArray): Boolean {
    if (!sufficientVoice(pcm)) return false
    val width = 320
    val power = DoubleArray(pcm.size/width)
    val correlation = DoubleArray(power.size)
    for (k in power.indices) {
        var sum = 0.0
        var energy = 0.0
        var lag = 0.0
        var prior = 0.0
        for (i in k*width until (k+1)*width) {
            val value = pcm[i].toDouble()
            sum += value
            energy += value*value
            lag += prior*value
            prior = value
        }
        val floor = sum*sum/width
        power[k] = maxOf(0.0, energy-floor)
        correlation[k] = (lag-floor) / maxOf(1e-12, power[k])
    }
    val threshold = power.sortedArray()[power.size*9/10]*.001
    var n = 0
    for (k in power.indices) if (power[k] >= threshold) {
        correlation[n++] = correlation[k]
    }
    if (n < 24) return false
    correlation.sort(0, n)
    return correlation[n*9/10] - correlation[n/10] >= .10
}
