package org.chronicleatlas.app

import org.json.JSONObject
import java.nio.ByteBuffer
import java.nio.ByteOrder

/**
 * Classify each generated pair independently of its transcript. Activity is measured in the
 * original fixture on either side of the exact AAC file cut in the PCM input clock. An active
 * block is a 20 ms block with RMS >= 184 PCM16 units (approximately -45 dBFS).
 */
internal class FixtureCuts(
    pcm: ByteArray, private val split: Long, private val stride: Long,
    private val lead: Int, private val window: Long, private val boundaries: LongArray? = null
) {
    private val reference = ByteBuffer.wrap(pcm).order(ByteOrder.LITTLE_ENDIAN)
    private val length = pcm.size/2
    private val block = Adts.RATE/50
    private var whole = 0
    private var wholeErrors = 0
    private var splitErrors = 0
    private var clipA = 0
    private var gap = 0
    private var clipB = 0
    private var both = 0
    private var one = 0
    private var neither = 0
    private var bothErrors = 0
    private var oneErrors = 0
    private var neitherErrors = 0
    private var adjacent = 0
    private var minimum = Int.MAX_VALUE
    private var maximum = 0
    val crossings get() = clipA+gap+clipB

    init {
        require(pcm.size%2 == 0 && length < window && stride >= lead+length)
        require(split > Adts.RATE && split < length)
        // Every fixture is shorter than the shortest full output window. At most one
        // boundary can fall inside it, including the shift for AAC lookahead.
        if (boundaries != null) {
            var previous = 0L
            for (value in boundaries) {
                require(value-previous >= length)
                previous = value
            }
        }
    }

    private fun active(first: Int): Boolean {
        var sum = 0L
        for (i in maxOf(0,first) until minOf(first+block,length)) {
            val sample = reference.getShort(i*2).toLong()
            sum += sample*sample
        }
        // Outside the generated clip is zero in the source.
        return sum >= 184L*184L*block
    }

    fun add(slot: Int, edits: Int) {
        val start = slot*stride+lead
        val cut = if (boundaries == null) window-start%window else {
            val found = boundaries.binarySearch(start)
            val index = if (found >= 0) found+1 else -found-1
            if (index < boundaries.size) boundaries[index]-start else length.toLong()
        }
        if (cut >= length) {
            whole++
            wholeErrors += edits
            return
        }
        splitErrors += edits
        when {
            cut < split-Adts.RATE -> clipA++
            cut < split -> gap++
            else -> clipB++
        }
        val edge = cut.toInt()
        minimum = minOf(minimum,edge)
        maximum = maxOf(maximum,edge)
        val left = (1..5).any { active(edge-it*block) }
        val right = (0 until 5).any { active(edge+it*block) }
        if (active(edge-block) && active(edge)) adjacent++
        when {
            left && right -> { both++; bothErrors += edits }
            left || right -> { one++; oneErrors += edits }
            else -> { neither++; neitherErrors += edits }
        }
    }

    fun summary(totalEdits: Int): JSONObject {
        check(both+one+neither == crossings && bothErrors+oneErrors+neitherErrors == splitErrors)
        check(totalEdits >= wholeErrors+splitErrors)
        return JSONObject().put("wholePairs",whole).put("wholeTokenEdits",wholeErrors)
            .put("splitPairs",crossings).put("splitTokenEdits",splitErrors)
            .put("outsidePairsTokenEdits",totalEdits-wholeErrors-splitErrors)
            .put("firstClipCuts",clipA).put("secondClipCuts",clipB).put("insertedGapCuts",gap)
            .put("earliestCutMs",if (crossings > 0) minimum*1000L/Adts.RATE else -1L)
            .put("latestCutMs",if (crossings > 0) maximum*1000L/Adts.RATE else -1L)
            .put("activeBoth20Ms",adjacent)
            .put("activeBoth100Ms",both).put("activeBoth100MsTokenEdits",bothErrors)
            .put("activeOne100Ms",one).put("activeOne100MsTokenEdits",oneErrors)
            .put("activeNeither100Ms",neither).put("activeNeither100MsTokenEdits",neitherErrors)
    }
}
