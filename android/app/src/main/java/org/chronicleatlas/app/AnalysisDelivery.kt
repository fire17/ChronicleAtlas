package org.chronicleatlas.app

import java.util.concurrent.atomic.AtomicLong

/**
 * Earliest unacknowledged audio position in one uninterrupted permission interval.
 * The recorder snapshots it into metadata already being written. SQLite acknowledges only
 * after commit. Delivery callbacks run on the serial ledger executor, never the mic thread.
 */
internal class AnalysisDelivery(initial: String?) {
    data class Pending(val grant: String, val frame: Long)
    class Receipt(val grant: String, private val cursor: AtomicLong,
                  private val start: Long, private val end: Long) {
        fun committed() { cursor.compareAndSet(start,end) }
    }
    private var scope = initial
    private var cursor = AtomicLong(0)
    private var opened: String? = null

    fun open(grant: String?) { opened = grant }

    fun seal(grant: String?, start: Long, end: Long): Receipt? {
        require(start >= 0 && end > start)
        val permitted = grant != null && grant == opened
        if (grant != scope || !permitted) {
            scope = grant
            // A permission change during a segment authorizes only subsequent whole segments.
            cursor = AtomicLong(if (permitted) start else end)
        }
        opened = null
        return if (grant != null && permitted) Receipt(grant,cursor,start,end) else null
    }

    fun pending(current: String?, finishedAt: Long? = null): Pending? {
        if (current == null || current != scope) return null
        val frame = cursor.get()
        return if (finishedAt != null && frame >= finishedAt) null else Pending(current,frame)
    }
}
