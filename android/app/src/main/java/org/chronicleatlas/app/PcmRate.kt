package org.chronicleatlas.app

import java.nio.ByteBuffer
import java.nio.ByteOrder
import kotlin.math.PI
import kotlin.math.cos
import kotlin.math.roundToInt
import kotlin.math.sin

/**
 * Mono signed PCM16 to 24 kHz. A rational phase counter never restarts at read or file boundaries.
 * The symmetric FIR looks ahead 64 source samples. Finalization extends the endpoints and emits
 * precisely floor(accepted * 24000 / sourceRate) samples, without inserting an extra media delay.
 */
internal class PcmRate(private val sourceRate: Int) {
    companion object {
        private const val HALF = 64
        private const val RING = 4096
        private const val SHIFT = 20
        private const val SCALE = 1 shl SHIFT
        const val SCRATCH_BYTES = 2*(2*Adts.SAMPLES+HALF+1)

        fun outputSamples(count: Long, rate: Int): Long {
            require(count >= 0 && rate in 44_100..48_000)
            return count / rate * Adts.RATE + count % rate * Adts.RATE / rate
        }
    }

    init { require(sourceRate == 48_000 || sourceRate == 44_100) }
    private val phases = if (sourceRate == 48_000) 1 else 80
    private val stride = if (sourceRate == 48_000) 2 else 147
    private val ring = ShortArray(RING)
    private val kernel = Array(phases) { phase ->
        // A Blackman-windowed low-pass filter with a 10.8 kHz cutoff. Normalize each phase
        // independently, including quantization residual, to preserve constant input exactly.
        val fraction = phase.toDouble()/phases
        val band = 0.90*Adts.RATE/sourceRate
        val weights = DoubleArray(HALF*2) { i ->
            val x = i-HALF+1-fraction
            val window = 0.42+0.5*cos(PI*x/HALF)+0.08*cos(2*PI*x/HALF)
            val value = if (x == 0.0) band else sin(PI*band*x)/(PI*x)
            value*window
        }
        val sum = weights.sum()
        IntArray(weights.size) { (weights[it]*SCALE/sum).roundToInt() }.also {
            it[HALF-1] += SCALE-it.sum()
        }
    }
    private var inputCount = 0L
    private var emitted = 0L
    private var position = 0L
    private var draining = false

    fun requestBytes(targetBytes: Int): Int {
        require(targetBytes in 2..2*Adts.SAMPLES && targetBytes%2 == 0 && !draining)
        val last = (position+(targetBytes/2-1L)*stride)/phases
        val need = (last+HALF+1-inputCount).coerceAtLeast(0L)
        check(need <= SCRATCH_BYTES/2)
        return need.toInt()*2
    }

    fun offer(buffer: ByteBuffer, count: Int) {
        require(count in 0..SCRATCH_BYTES && count%2 == 0 && !draining)
        val keep = maxOf(0L,position/phases-HALF+1)
        check(inputCount+count/2-keep <= RING)
        buffer.order(ByteOrder.nativeOrder())
        for (i in 0 until count step 2) {
            ring[inputCount.toInt() and (RING-1)] = buffer.getShort(i)
            inputCount++
        }
    }

    fun read(buffer: ByteBuffer, length: Int, finish: Boolean = false): Int {
        require(length in 2..2*Adts.SAMPLES && length%2 == 0 && (!draining || finish))
        if (finish) draining = true
        val available = outputSamples(inputCount,sourceRate)
        buffer.order(ByteOrder.LITTLE_ENDIAN)
        var n = 0
        while (n < length && emitted < available) {
            val base = position/phases
            if (!finish && base+HALF >= inputCount) break
            val coeff = kernel[(position%phases).toInt()]
            val left = base-HALF+1
            var sum = 0L
            if (left >= 0 && base+HALF < inputCount) {
                val first = left.toInt()
                for (j in coeff.indices)
                    sum += ring[(first+j) and (RING-1)].toLong()*coeff[j]
            } else {
                for (j in coeff.indices) {
                    val source = (left+j).coerceIn(0L,inputCount-1)
                    sum += ring[source.toInt() and (RING-1)].toLong()*coeff[j]
                }
            }
            val value = ((sum+SCALE/2) shr SHIFT).coerceIn(-32768L,32767L)
            buffer.putShort(n,value.toShort())
            n += 2
            emitted++
            position += stride
        }
        return n
    }
}
