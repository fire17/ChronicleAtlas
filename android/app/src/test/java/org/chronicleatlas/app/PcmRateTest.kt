package org.chronicleatlas.app

import org.junit.Assert.*
import org.junit.Test
import java.nio.ByteBuffer
import java.nio.ByteOrder
import kotlin.math.PI
import kotlin.math.abs
import kotlin.math.roundToInt
import kotlin.math.sin
import kotlin.math.sqrt
import kotlin.random.Random

class PcmRateTest {
    private val rates = listOf(48_000,44_100)

    private fun convert(rate: Int, source: ShortArray, fragmented: Boolean): ShortArray {
        val random = Random(241)
        val stream = PcmRate(rate)
        val input = ByteBuffer.allocateDirect(PcmRate.SCRATCH_BYTES).order(ByteOrder.nativeOrder())
        val output = ByteBuffer.allocateDirect(Adts.SAMPLES*2).order(ByteOrder.LITTLE_ENDIAN)
        val samples = ShortArray((source.size.toLong()*Adts.RATE/rate).toInt())
        var seen = 0
        var emitted = 0
        fun consume(wanted: Int, final: Boolean): Int {
            val count = stream.read(output,wanted*2,finish=final)
            assertTrue(count in 0..wanted*2 && count%2 == 0)
            for (i in 0 until count step 2) samples[emitted++] = output.getShort(i)
            return count
        }
        while (seen < source.size) {
            val wanted = if (fragmented) random.nextInt(1,Adts.SAMPLES+1) else Adts.SAMPLES
            val requested = stream.requestBytes(wanted*2)
            val n = minOf(requested/2,source.size-seen,
                if (fragmented) random.nextInt(1,401) else Int.MAX_VALUE)
            for (i in 0 until n) input.putShort(i*2,source[seen++])
            stream.offer(input,n*2)
            val made = consume(wanted,false)
            assertTrue(n > 0 || made > 0)
        }
        while (consume(7,true) > 0) { /* drain in tiny pieces */ }
        assertEquals(samples.size,emitted)
        assertEquals(0,consume(1,true))
        return samples
    }

    @Test fun continuousClockAcrossFragmentsAndYears() {
        for (rate in rates) {
            val random = Random(rate)
            val source = ShortArray(rate*3+279) { random.nextInt(-32768,32768).toShort() }
            assertArrayEquals(convert(rate,source,false),convert(rate,source,true))
            for (days in listOf(1L,31L,365L,3650L)) {
                val whole = rate*86_400L*days
                for (extra in 0..2048) {
                    assertEquals(86_400L*days*Adts.RATE+extra.toLong()*Adts.RATE/rate,
                        PcmRate.outputSamples(whole+extra,rate))
                }
            }
        }
    }

    @Test fun endpointsAndFullScaleConstantsPreserveGainAndLength() {
        for (rate in rates) for (count in listOf(0,1,2,3,64,145,1023,1024,2049,10023)) {
            for (level in listOf(0,1987,32767,-32768)) {
                val result = convert(rate,ShortArray(count) { level.toShort() },true)
                assertTrue(result.all { it.toInt() == level })
            }
        }
    }

    @Test fun impulseHasNoAdditionalGroupDelay() {
        for (rate in rates) {
            val input = ShortArray(rate/2)
            input[rate/5] = 30_000
            val output = convert(rate,input,true)
            val peak = output.indices.maxBy { abs(output[it].toInt()) }
            assertEquals(Adts.RATE/5,peak)
        }
    }

    @Test fun preservesSpeechBandAndRejectsAliasing() {
        for (rate in rates) {
            val level = 16_000
            for (frequency in listOf(120,997,3400,7500,9400,13_100,15_710,20_300)) {
                val signal = ShortArray(rate/2) {
                    (level*sin(2*PI*frequency*it/rate)).roundToInt().toShort()
                }
                val result = convert(rate,signal,true)
                val range = 128 until result.size-128
                val rms = sqrt(range.sumOf { result[it].toDouble()*result[it] }/range.count())
                if (frequency < 10_000) {
                    var worst = 0.0
                    for (i in range) {
                        val ideal = level*sin(2*PI*frequency*i/Adts.RATE)
                        worst = maxOf(worst,abs(result[i]-ideal))
                    }
                    assertTrue("$rate $frequency Hz peak error $worst",worst < 10)
                } else {
                    assertTrue("$rate $frequency Hz leaked RMS $rms",rms < 4)
                }
            }
        }
    }
}
