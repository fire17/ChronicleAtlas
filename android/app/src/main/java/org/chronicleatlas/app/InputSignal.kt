package org.chronicleatlas.app

import org.json.JSONArray
import org.json.JSONObject

/** Aggregate microphone observations. No sample values, voice features or transcripts. */
internal class InputSignal {
    private var total = 0L
    private var zero = 0L
    private var consecutive = 0L
    private var longest = 0L
    private var observed = 0L
    private var silenced = 0L
    private var runs = 0
    private val rates = mutableSetOf<Int>()
    private var converted = 0L
    private var padded = 0L
    private var flushed = 0L

    fun partialPadding(samples: Int) { padded += samples }
    fun encoderFlush() { flushed += Adts.SAMPLES }

    /** Count only accepted input, excluding encoder padding and unrecorded pause intervals. */
    fun submit(count: Int, allZero: Boolean, policySilenced: Boolean?, newRun: Boolean,
               sourceRate: Int = Adts.RATE) {
        if (sourceRate != Adts.RATE) converted += count
        if (newRun) {
            rates.add(sourceRate)
            consecutive = 0
            runs++
        }
        total += count
        if (allZero) {
            zero += count
            consecutive += count
            longest = maxOf(longest,consecutive)
        } else consecutive = 0
        if (policySilenced != null) observed += count
        if (policySilenced == true) silenced += count
    }

    fun snapshot(checkpointOnly: Boolean): JSONObject? {
        if (total == 0L) return null
        return JSONObject().put("sampleRate",Adts.RATE).put("inputSamples",total)
            .put("inputDurationMs",total/(Adts.RATE/1000))
            .put("partialPaddingSamples",padded).put("encoderFlushSamples",flushed)
            .put("sourceRatesHz",JSONArray(rates.sorted())).put("convertedSamples",converted)
            .put("zeroPacketSamples",zero).put("longestZeroSamples",longest)
            .put("policyObservedSamples",observed).put("policySilencedSamples",silenced)
            .put("runs",runs).put("checkpointOnly",checkpointOnly)
    }
}
