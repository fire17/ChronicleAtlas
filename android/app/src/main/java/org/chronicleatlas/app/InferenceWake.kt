package org.chronicleatlas.app

/**
 * Coalesces requests, never the underlying SQLite rows. A request belongs to the current
 * generation until disabling analysis invalidates it. No disk I/O happens under this monitor.
 */
internal class InferenceWake {
    private var dirty = false
    private var posted = false
    private var workers = 0
    private var generation = 0L

    private fun arm(): Boolean {
        if (!dirty || posted || workers > 0) return false
        posted = true
        return true
    }

    @Synchronized fun request(): Boolean {
        dirty = true
        return arm()
    }

    @Synchronized fun take(): Long? {
        check(posted)
        if (!dirty || workers > 0) return null
        dirty = false
        return generation
    }

    @Synchronized fun <T> commit(ticket: Long, enqueue: () -> T): T? =
        if (ticket == generation) enqueue() else null

    @Synchronized fun release(ticket: Long?, retry: Boolean): Boolean {
        check(posted)
        posted = false
        if (retry && ticket == generation) dirty = true
        return arm()
    }

    @Synchronized fun enter() { workers++ }

    @Synchronized fun leave(): Boolean {
        check(workers > 0)
        workers--
        return arm()
    }

    @Synchronized fun disable() {
        generation++
        dirty = false
    }
}

/** A successful empty acoustic result can mean silence. Keep any baseline speech unverified. */
internal class AcousticDecision(requested: Boolean, spans: List<ReviewSpan>?) {
    val review = spans?.takeIf { requested && it.isNotEmpty() }
    val fallback = requested && review == null
    private val failed = requested && spans == null
    fun warn(hasEvidence: Boolean) = failed || (fallback && hasEvidence)
}
