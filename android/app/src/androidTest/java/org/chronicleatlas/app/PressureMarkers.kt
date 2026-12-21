package org.chronicleatlas.app

import org.json.JSONObject

/** The synthetic source emits a rising chirp, 8 FSK bits and even parity every half second. */
internal class PressureMarkers(decoded: ShortArray) {
    companion object {
        const val EXPECTED = 232
        private const val SAMPLES_MS = Adts.RATE/1000
        private const val BLOCK = SAMPLES_MS*5
    }

    private data class Pulse(val number: Int, val ms: Int) {
        val offset get() = ms-number*500
    }
    private val pulses = mutableListOf<Pulse>()
    private var rejected = 0
    private var reordered = 0

    init {
        // Continuous decode, including AAC lookahead. The preceding 45 ms must be quiet.
        var quiet = 0
        for (i in 0..decoded.size-420*SAMPLES_MS step BLOCK) {
            var power = 0L
            for (j in i until i+BLOCK) {
                val v = decoded[j].toLong()
                power += v*v
            }
            if (power < 500L*500*BLOCK) {
                quiet++
                continue
            }
            if (quiet >= 9) {
                val n = number(decoded,i)
                when {
                    n !in 1..EXPECTED -> rejected++
                    n <= (pulses.lastOrNull()?.number ?: 0) -> reordered++
                    else -> pulses.add(Pulse(n,i/SAMPLES_MS))
                }
            }
            quiet = 0
        }
    }

    private fun number(data: ShortArray, start: Int): Int {
        fun rising(from: Int, length: Int): Int {
            val begin = start+from*SAMPLES_MS
            var negative = false
            var count = 0
            for (i in begin until begin+length*SAMPLES_MS) {
                if (data[i] < -700) negative = true
                if (negative && data[i] > 700) {
                    negative = false
                    count++
                }
            }
            return count
        }
        val low = rising(10,15)
        val high = rising(35,15)
        if (low !in 27..48 || high !in 42..63 || high-low < 5) return -1
        var payload = 0
        for (bit in 0..8) {
            when (rising(70+40*bit,20)) {
                in 12..20 -> Unit
                in 28..39 -> payload = payload or (1 shl bit)
                else -> return -1
            }
        }
        if (Integer.bitCount(payload)%2 != 0) return -1
        return payload and 255
    }

    private fun median(group: List<Pulse>): Int {
        check(group.size >= 4) { "Too few chirps to establish an offset" }
        return group.map { it.offset }.sorted()[group.size/2]
    }

    /** Estimate a step in source time from windows immediately before and after each stall. */
    fun describe(stall: JSONObject, atMs: Long) {
        val before = pulses.filter { it.ms.toLong() in atMs-5000..atMs-700 }
        val after = pulses.filter { it.ms.toLong() in atMs+2500..atMs+7000 }
        val step = median(before)-median(after)
        val missing = after.first().number-before.last().number-1-
            pulses.count { it.number > before.last().number && it.number < after.first().number }
        stall.put("markerStepMs",step).put("localMissingMarkers",missing)
    }

    fun summary(output: JSONObject) {
        output.put("expectedMarkers",EXPECTED).put("matchedMarkers",pulses.size)
            .put("rejectedMarkers",rejected).put("outOfOrderMarkers",reordered)
        val first = median(pulses.take(14))
        val last = median(pulses.takeLast(14))
        output.put("firstOffsetMs",first).put("lastOffsetMs",last)
            .put("sourceTimeLostMs",first-last)
            .put("maximumMarkerGap",pulses.zipWithNext { a,b -> b.number-a.number-1 }.maxOrNull())
    }
}
