package org.chronicleatlas.app

/** Pure candidate selectors. All preserve the sample budget and the ordering of source intervals. */
internal enum class Enrollment { LEADING, CENTER, INTERIOR }

internal fun evidenceRanges(group: List<Span>, method: Enrollment): List<Span> {
    if (group.isEmpty()) return emptyList()
    val ranked = group.sortedByDescending { it.last - it.first }
    val total = ranked.sumOf { it.last - it.first }
    val budget = minOf(128000, total)
    if (budget == total) return ranked
    if (method != Enrollment.INTERIOR) {
        var remaining = budget
        val kept = mutableListOf<Span>()
        for (span in ranked) {
            val n = minOf(remaining, span.last - span.first)
            val shift = if (method == Enrollment.CENTER) (span.last - span.first - n) / 2 else 0
            val start = span.first + shift
            kept.add(span.copy(first = start, last = start + n))
            remaining -= n
            if (remaining == 0) break
        }
        return kept
    }
    // Select the budget samples furthest from either edge of their own turn.
    // Equal distances favor a longer interval, then the earlier interval.
    fun retained(trim: Int) = ranked.sumOf { maxOf(0, it.last - it.first - 2 * trim) }
    var lo = 0
    var hi = (ranked.first().last - ranked.first().first + 1) / 2
    while (lo + 1 < hi) {
        val middle = (lo + hi) / 2
        if (retained(middle) >= budget) lo = middle else hi = middle
    }
    var trimExtra = retained(lo) - budget
    val result = mutableListOf<Span>()
    for (span in ranked.asReversed()) {
        val n = span.last - span.first - 2 * lo
        if (n <= 0) continue
        val remove = minOf(2, trimExtra, n)
        trimExtra -= remove
        if (n == remove) continue
        val a = span.first + lo + remove / 2
        result.add(span.copy(first = a, last = a + n - remove))
    }
    check(trimExtra == 0)
    return result.asReversed()
}
