package org.chronicleatlas.app

import org.junit.Assert.*
import org.junit.Test

class EmissionTimingTest {
    private val pieces=arrayOf("▁של","ום","▁מ","עולם")
    private val times=floatArrayOf(.3f,.45f,1.9f,2.1f)
    private val window=Utterance(16000,56000)
    @Test fun preserveDecoderTextWithANaturalGap() {
        val words=checkNotNull(emissionWords("שלום מעולם",pieces,times,window))
        assertEquals(listOf("שלום"," מעולם"),words.map { it.text })
        assertEquals(window.start,words[0].start)
        assertTrue(words[1].start-words[0].end>16000)
        assertTrue(words[1].end<=window.end)
    }
    @Test fun withheldOnMismatchOrInvalidClock() {
        assertNull(emissionWords("שלום עולם",pieces,times,window))
        for (v in listOf(0f,.3f,.4f,Float.NaN,3.1f))
            assertNull(emissionWords("שלום מעולם",pieces,floatArrayOf(.3f,.45f,v,2.1f),window))
        assertNull(emissionWords("שלום מעולם",pieces,floatArrayOf(.3f,.45f,1.9f,2.96f),window))
    }
    @Test fun marginVetoNeverCreatesAnAssignment() {
        val w=AlignedWord("שלום",5400,8200)
        val span=Span(3000,8900,setOf(1))
        val mapping=mapOf(1 to 0,2 to 1)
        assertEquals(0,guardedAttribution(w,listOf(span),mapping).tag)
        for (next in listOf(Span(9000,12000,setOf(2)),Span(9000,12000,setOf(3)),Span(9000,12000,setOf(1),true))) {
            val tagged=guardedAttribution(w,listOf(span,next),mapping)
            assertNull(tagged.tag)
            assertEquals("boundary",tagged.reason)
            assertNull(guardedAttribution(w,listOf(next),mapping).tag)
        }
    }
}
