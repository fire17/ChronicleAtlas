package org.chronicleatlas.app

import java.util.ArrayDeque
import java.util.UUID

/**
 * Process-local change cursor, never a second source of truth. No metadata, media or transcript
 * content is cached. A stale caller can always obtain a fresh snapshot from Archive.
 */
internal class SessionChanges(private val capacity: Int = 128) {
    init { require(capacity > 0) }
    private val prefix = UUID.randomUUID().toString()+"/"
    private var sequence = 0L
    private var oldest = 0L
    private data class Change(val number: Long, val id: String)
    private val history = ArrayDeque<Change>()
    private var active: String? = null
    private var state = "idle"

    /** null ids require a full snapshot. Empty ids mean there is nothing to transfer. */
    data class Plan(val revision: String, val ids: Set<String>?)

    @Synchronized fun mark(id: String) {
        history.addLast(Change(++sequence,id))
        if (history.size > capacity) oldest = history.removeFirst().number
    }

    /** Take the watermark before reading disk. A racing write remains visible on the next poll. */
    @Synchronized fun plan(since: String?, refresh: Boolean, current: String?, status: String): Plan {
        if (active != current || state != status) {
            if (active != current) active?.let(::mark)
            current?.let(::mark)
            active = current
            state = status
        }
        if (refresh) {
            // A forced rescan can discover changes outside the normal writer. Invalidate all cursors.
            history.clear()
            oldest = ++sequence
        }
        val revision = prefix+sequence
        val previous = since?.takeIf { it.startsWith(prefix) && it.length <= prefix.length+19 }
            ?.substring(prefix.length)?.toLongOrNull()
        if (refresh || previous == null || previous !in oldest..sequence || prefix+previous != since)
            return Plan(revision,null)
        if (previous == sequence) return Plan(revision,emptySet())
        val ids = linkedSetOf<String>()
        for (item in history) if (item.number > previous) ids.add(item.id)
        return Plan(revision,ids)
    }
}
