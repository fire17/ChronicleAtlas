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
    private var strictMatched = 0
    private var preambleMiss = 0
    private var timingMiss = 0
    private var ambiguous = 0

    init {
        // Continuous decode, including AAC lookahead. The preceding 45 ms must be quiet.
        var quiet = 0
        val candidates = mutableListOf<Pulse>()
        for (i in 0..decoded.size-420*SAMPLES_MS step BLOCK) {
            if (silent(decoded,i)) {
                quiet++
                continue
            }
            if (quiet >= 9) {
                val n = number(decoded,i)
                if (n in 1..EXPECTED) candidates.add(Pulse(n,i/SAMPLES_MS)) else rejected++
            }
            quiet = 0
        }
        // One damaged ID must not mask all later IDs. Keep a longest ordered subsequence
        // of independently decoded, parity-checked values. Never synthesize missing labels.
        val length = IntArray(candidates.size) { 1 }
        val previous = IntArray(candidates.size) { -1 }
        for (i in candidates.indices) for (j in 0 until i) {
            if (candidates[j].number < candidates[i].number && length[j]+1 > length[i]) {
                previous[i] = j
                length[i] = length[j]+1
            }
        }
        var last = length.indices.maxByOrNull { length[it] } ?: -1
        while (last >= 0) {
            pulses.add(candidates[last])
            last = previous[last]
        }
        pulses.reverse()
        reordered = candidates.size-pulses.size
    }

    private fun silent(data: ShortArray, at: Int): Boolean {
        var power = 0L
        for (j in at until at+BLOCK) {
            val v = data[j].toLong()
            power += v*v
        }
        return power < 500L*500*BLOCK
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
        fun valid(word: Int): Int = if (Integer.bitCount(word)%2 == 0 && (word and 255) in 1..EXPECTED)
            word and 255 else -1
        fun strict(): Int {
            if (low !in 27..48 || high !in 42..63 || high-low < 5) return -1
            var word = 0
            for (bit in 0..8) {
                when (rising(70+40*bit,20)) {
                    in 12..20 -> Unit
                    in 28..39 -> word = word or (1 shl bit)
                    else -> return -1
                }
            }
            return valid(word)
        }
        val initial = strict()
        if (initial >= 0) {
            strictMatched++
            return initial
        }
        // The virtual audio path occasionally advances or repeats a short block inside one
        // marker. Estimate its local duration from the ending gap and vote in smaller windows.
        val header = listOf(-4,0,4).any { adjust ->
            val a = rising(10+adjust,10)
            val b = rising(38+adjust,10)
            a in 19..30 && b in 29..40 && b-a >= 3
        }
        if (!header) {
            preambleMiss++
            return -1
        }
        var quiet = 0
        var span = 0
        for (ms in 330..495 step 5) {
            val i = start+ms*SAMPLES_MS
            if (i+BLOCK > data.size) break
            quiet = if (silent(data,i)) quiet+1 else 0
            if (quiet >= 6) {
                span = ms-25
                break
            }
        }
        if (span !in 365..465) {
            timingMiss++
            return -1
        }
        fun vote(center: Int): Int {
            var zeros = 0
            var ones = 0
            for (delta in -8..8 step 4) {
                val offset = center+delta-5
                if (offset < 0 || start+(offset+10)*SAMPLES_MS > data.size) return -1
                when (rising(offset,10)) {
                    in 6..10 -> zeros++
                    in 14..20 -> ones++
                }
            }
            return when {
                zeros >= 3 && zeros >= ones+2 -> 0
                ones >= 3 && ones >= zeros+2 -> 1
                else -> -1
            }
        }
        val alternatives = mutableSetOf<Int>()
        val skew = span-420
        // Model gradual clock stretch or one timing discontinuity at a symbol transition.
        // Reject conflicting IDs, even when one would better match an expected schedule.
        for (change in -1..9) {
            var word = 0
            var complete = true
            for (bit in 0..8) {
                val center = 80+40*bit
                val shift = if (change < 0) center*skew/420 else if (bit >= change) skew else 0
                val digit = vote(center+shift)
                if (digit < 0) {
                    complete = false
                    break
                }
                word = word or (digit shl bit)
            }
            if (complete && valid(word) >= 0) alternatives.add(valid(word))
        }
        if (alternatives.size != 1) ambiguous++
        return alternatives.singleOrNull() ?: -1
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
            .put("strictDecodedMarkers",strictMatched).put("badMarkerHeaders",preambleMiss)
            .put("badMarkerTimes",timingMiss).put("ambiguousOrDamagedMarkers",ambiguous)
        val first = median(pulses.take(14))
        val last = median(pulses.takeLast(14))
        output.put("firstOffsetMs",first).put("lastOffsetMs",last)
            .put("sourceTimeLostMs",first-last)
            .put("maximumMarkerGap",pulses.zipWithNext { a,b -> b.number-a.number-1 }.maxOrNull())
    }
}
