package org.chronicleatlas.app

import java.nio.ByteBuffer

/**
 * One microphone producer, one preview consumer. No allocation or lock in offer.
 * A full ring invalidates the draft until the reader discards the backlog.
 * AAC encoding does not depend on any result of the preview.
 */
internal class CaptionRing {
    companion object {
        const val FRAMES=32
        const val BATCH=4
        const val BLOCK=1024
    }
    private val slots=Array(FRAMES) { ShortArray(BLOCK) }
    @Volatile private var write=0L
    @Volatile private var read=0L
    @Volatile private var dropped=false
    @Volatile private var closed=false

    /** Called by the consumer. An in-flight producer clears its own slot on return. */
    fun close() {
        closed=true
        for (slot in slots) slot.fill(0)
    }
    fun offer(pcm:ByteBuffer) {
        if (closed) return
        if (dropped || write-read>=FRAMES || pcm.limit()<BLOCK*2) {
            dropped=true
            return
        }
        val target=slots[(write%FRAMES).toInt()]
        for (i in 0 until BLOCK) target[i]=pcm.getShort(i*2)
        if (closed) target.fill(0) else write++
    }
    fun take(buffer:ShortArray):Int {
        require(buffer.size==BATCH*BLOCK)
        if (closed) return 0
        if (dropped) {
            read=write
            for (slot in slots) slot.fill(0)
            dropped=false
            return -1
        }
        if (write-read<BATCH) return 0
        for (i in 0 until BATCH) {
            val source=slots[((read+i)%FRAMES).toInt()]
            source.copyInto(buffer,i*BLOCK)
            source.fill(0)
        }
        read+=BATCH
        return 1
    }
}
