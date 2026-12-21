package org.chronicleatlas.app

import kotlin.math.sqrt

/** Session-local only. Never use a centroid or a cluster number as a person's name. */
internal class VoiceIndex(val profiles: MutableList<FloatArray> = mutableListOf()) {
    fun assign(sample: FloatArray?, forbidden: Set<Int>): Int? {
        if (sample == null || sample.isEmpty()) return null
        val v = unit(sample) ?: return null
        val ranked = profiles.mapIndexed { i, p ->
            i to p.indices.sumOf { (p[it] * v[it]).toDouble() }
        }.sortedByDescending { it.second }
        val top = ranked.firstOrNull()
        if (top == null || top.second < .32) {
            if (profiles.size >= 32) return null
            profiles.add(v)
            return profiles.lastIndex
        }
        if (top.second < .55 || top.first in forbidden ||
            top.second - (ranked.getOrNull(1)?.second ?: -1.0) < .08) return null
        val prev = profiles[top.first]
        if (top.second > .67) {
            profiles[top.first] = unit(FloatArray(v.size) { prev[it] * .9f + v[it] * .1f }) ?: prev
        }
        return top.first
    }
    private fun unit(v: FloatArray): FloatArray? {
        val norm = sqrt(v.sumOf { it.toDouble() * it }).toFloat()
        if (norm < 1e-6 || !norm.isFinite()) return null
        return FloatArray(v.size) { v[it] / norm }
    }
}

internal data class Span(val first: Int, val last: Int, val labels: Set<Int>)
internal fun disjoint(turns: List<Span>): List<Span> {
    val cuts = turns.flatMap { listOf(it.first,it.last) }.distinct().sorted()
    val spans = mutableListOf<Span>()
    for ((a,b) in cuts.zipWithNext()) {
        val labels = turns.filter { it.first < b && it.last > a }.flatMap { it.labels }.toSet()
        if (labels.isEmpty()) continue
        val prev = spans.lastOrNull()
        if (prev != null && prev.labels == labels && a - prev.last < 4000) {
            spans[spans.lastIndex] = prev.copy(last = b)
        } else spans.add(Span(a,b,labels))
    }
    return spans
}
