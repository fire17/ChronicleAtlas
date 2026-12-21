package org.chronicleatlas.app

import org.junit.Assert.*
import org.junit.Test

class SpeechCutTest {
    private fun first(n:Int,peaks:(Int)->Int):Int {
        val cut=SpeechCut(n)
        return (1..n).first { cut.shouldSeal(it,peaks(it)) }
    }
    @Test fun hardLimitDuringSpeechAndUncertainNoise() {
        for (n in listOf(234,352,704)) {
            for (peak in listOf(200,2000,32768))
                assertEquals(n,first(n) { peak })
            assertEquals(n,first(n) { if(it%6==0) 19000 else 0 })
            assertEquals(n,first(n) { if(it>n-5) 0 else 700 })
        }
    }
    @Test fun quietGapNeverBeforeGuardBand() {
        for (n in listOf(234,352,704)) {
            assertEquals(n-58,first(n) { 0 })
            assertEquals(n-25,first(n) { if(it>n-31) 0 else 18000 })
            assertEquals(n-25,first(n) { if(it>n-31 || it<20) 120 else 9000 })
        }
    }
    @Test fun untrustedInputs() {
        assertThrows(IllegalArgumentException::class.java) { SpeechCut(0) }
        assertThrows(IllegalArgumentException::class.java) { SpeechCut(234).shouldSeal(2,0) }
        assertThrows(IllegalArgumentException::class.java) { SpeechCut(234).shouldSeal(1,32769) }
    }
}
