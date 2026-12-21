package org.chronicleatlas.app

import java.nio.ByteBuffer
import java.nio.ByteOrder
import org.junit.Assert.*
import org.junit.Test

class CaptionRingTest {
    private val ring=CaptionRing()
    private val block=ByteBuffer.allocateDirect(2048).order(ByteOrder.LITTLE_ENDIAN)
    private val target=ShortArray(4096)

    private fun offer(n:Int) {
        block.clear()
        repeat(1024) { block.putShort((n+it).toShort()) }
        ring.offer(block)
        assertEquals(2048,block.position())
        assertEquals(2048,block.limit())
        assertEquals(n.toShort(),block.getShort(0))
    }
    @Test fun overflowYieldsADiscontinuityThenNewAudio() {
        repeat(256) { offer(it) }
        assertEquals(-1,ring.take(target))
        assertEquals(0,ring.take(target))
        repeat(3) { offer(700+it) }
        assertEquals(0,ring.take(target))
        offer(703)
        assertEquals(1,ring.take(target))
        assertEquals(700.toShort(),target.first())
        assertEquals(1726.toShort(),target.last())
    }
    @Test fun closingDropsQueuedAndLaterPackets() {
        repeat(12) { offer(it+200) }
        ring.close()
        assertEquals(0,ring.take(target))
        repeat(80) { offer(it+300) }
        ring.close()
        assertEquals(0,ring.take(target))
        assertTrue(target.all { it.toInt()==0 })
    }

    @Test fun mutationsOfMicStorageNeverChangePendingBatches() {
        repeat(120) { cycle ->
            repeat(32) { offer(cycle*32+it) }
            block.clear()
            repeat(1024) { block.putShort(0) }
            repeat(8) { batch ->
                assertEquals(1,ring.take(target))
                assertTrue(target.indices.all { i -> target[i].toInt()==cycle*32+batch*4+i/1024+i%1024 })
            }
            assertEquals(0,ring.take(target))
        }
    }
}
