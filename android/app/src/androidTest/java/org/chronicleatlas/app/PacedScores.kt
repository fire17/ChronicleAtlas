package org.chronicleatlas.app

import org.json.JSONObject
import java.util.Locale
import kotlin.math.abs
import kotlin.math.ceil

/** Scores only the fixed English synthetic fixture. No transcripts or labels leave the test. */
internal class PacedScores(
    private val repetitions: Int,
    private val strideSamples: Long,
    private val leadSamples: Int,
    private val splitSamples: Long,
    private val fixedCadence: Boolean,
    private val recordedOriginsMs: LongArray? = null,
    private val fixtureSamples: Int = 0,
    private val windows: List<LongRange> = emptyList()
) {
    private val first = "we should meet in the park on saturday morning".split(' ')
    private val second = "i will bring some water for everyone".split(' ')
    private val reference = first + second
    private val firstWords = setOf("meet","park","saturday","morning")
    private val secondWords = setOf("bring","water","everyone")
    private val token = Regex("[a-z]+")
    private data class Heard(val text: String, val start: Long?, val timed: Boolean, val speaker: String)
    private val hypotheses = List(repetitions+1) { mutableListOf<Heard>() }
    private var rows = 0
    private var timedRows = 0
    private var unknown = 0
    private var merged = 0
    private var nonempty = 0
    private var timedTokens = 0
    private var heardTokens = 0
    private var reviewed = 0
    private var fallback = 0
    private val partTokens = mutableMapOf<Int,MutableList<String>>()

    private fun origin(slot: Int) =
        recordedOriginsMs?.get(slot) ?: ((slot*strideSamples+leadSamples)*1000/Adts.RATE)

    /** Entire recorded windows with no generated clip within a 200 ms guard on either side. */
    private fun silentParts(): JSONObject {
        val known = mutableSetOf<List<String>>()
        var silent = 0
        var affected = 0
        var copied = 0
        var tokens = 0
        val length = fixtureSamples*1000L/Adts.RATE
        if (fixtureSamples > 0) for ((i,range) in windows.withIndex()) {
            val words = partTokens[i].orEmpty()
            val active = (0 until repetitions).any { slot ->
                val start = origin(slot)
                start-200 <= range.last && start+length+200 > range.first
            }
            if (active) {
                known.addAll(words.windowed(3))
            } else {
                silent++
                if (words.isNotEmpty()) affected++
                tokens += words.size
                if (words.windowed(3).any { it in known }) copied++
            }
        }
        return JSONObject().put("silentWindows",silent).put("silentWindowsWithWords",affected)
            .put("silentWindowTokens",tokens).put("silentWindowsRepeatingPriorTrigram",copied)
    }

    /** Every timestamp names a real row or word opening. Never expand a row into guessed times. */
    fun add(item: JSONObject, partIndex: Int) {
        val begin = item.getLong("start_ms")
        val end = item.getLong("end_ms")
        val speaker = item.getString("speaker")
        val text = item.getString("text")
        // In fixed cadence the gap between fixtures is over 20 s. An onset can be a little early.
        val origins = recordedOriginsMs
        val slot = when {
            origins != null -> {
                val index = origins.binarySearch(begin+1500L)
                if (index >= 0) index else (-index-2).coerceAtLeast(0)
            }
            fixedCadence -> ((begin+500L)*Adts.RATE/(strideSamples*1000)).toInt()
            else -> partIndex
        }
        val result = hypotheses[slot.coerceAtMost(repetitions)]
        rows++
        if (item.optBoolean("acousticReview")) reviewed++
        if (item.optBoolean("reviewFallback")) fallback++
        if (speaker == "unknown") unknown++
        val recognized = mutableListOf<Heard>()
        fun append(phrase: String, start: Long, timed: Boolean) {
            token.findAll(phrase.lowercase(Locale.ROOT)).forEachIndexed { i, match ->
                recognized.add(Heard(match.value,start.takeIf { i == 0 },timed,speaker))
            }
        }
        val words = item.optJSONArray("words")
        if (words == null) {
            check(item.getString("timing") == "window")
            append(text,begin,false)
        } else {
            check(item.getString("timing") == "whisper-dtw-base-v1" && words.length() > 0)
            val original = StringBuilder()
            var previous = begin
            for (i in 0 until words.length()) {
                val word = words.getJSONObject(i)
                val left = word.getLong("start_ms")
                val right = word.getLong("end_ms")
                check(left >= previous && right > left && right <= end)
                if (i == 0) check(left == begin)
                check(word.getString("speaker") == speaker)
                val phrase = word.getString("text")
                append(phrase,left,true)
                original.append(phrase)
                previous = right
            }
            check(previous == end && text == original.toString())
            timedRows++
            timedTokens += recognized.size
        }
        if (recognized.isEmpty()) return
        nonempty++
        if (recognized.any { it.text in firstWords } && recognized.any { it.text in secondWords }) merged++
        result.addAll(recognized)
        partTokens.getOrPut(partIndex) { mutableListOf() }.addAll(recognized.map { it.text })
        heardTokens += recognized.size
    }

    /** Insertions count even in a silent trailing slot. Resolve equal-cost paths deterministically. */
    private class Edits {
        var inserted = 0
        var omitted = 0
        var substituted = 0
        var repeatedAdjacent = 0
        var beforeFirst = 0
        var afterLast = 0
        var betweenClips = 0
        var openingOmitted = 0
        var closingOmitted = 0
        var openingSubstituted = 0
        var closingSubstituted = 0
        var pairsWithErrors = 0
        fun summary(): JSONObject = JSONObject()
            .put("insertions",inserted).put("omissions",omitted).put("substitutions",substituted)
            .put("adjacentDuplicateInsertions",repeatedAdjacent).put("leadingInsertions",beforeFirst)
            .put("betweenClipInsertions",betweenClips).put("trailingInsertions",afterLast)
            .put("openingOmissions",openingOmitted).put("closingOmissions",closingOmitted)
            .put("openingSubstitutions",openingSubstituted).put("closingSubstitutions",closingSubstituted)
            .put("pairsWithErrors",pairsWithErrors)
    }

    private fun align(actual: List<Heard>, counts: Edits, matched: (Int,Heard) -> Unit): Int {
        val matrix = Array(actual.size+1) { i -> IntArray(reference.size+1) { j -> i+j } }
        for (i in actual.indices) for (j in reference.indices) {
            matrix[i+1][j+1] = minOf(matrix[i][j+1]+1,matrix[i+1][j]+1,
                matrix[i][j]+if (actual[i].text == reference[j]) 0 else 1)
        }
        var i = actual.size
        var j = reference.size
        while (i > 0 || j > 0) {
            val equal = i > 0 && j > 0 && actual[i-1].text == reference[j-1]
            val opening = j == 1 || j == first.size+1
            val closing = j == first.size || j == reference.size
            val cost = matrix[i][j]
            when {
                equal && cost == matrix[i-1][j-1] -> {
                    matched(j-1,actual[i-1])
                    i--
                    j--
                }
                i > 0 && cost == matrix[i-1][j]+1 -> {
                    counts.inserted++
                    when (j) {
                        0 -> counts.beforeFirst++
                        first.size -> counts.betweenClips++
                        reference.size -> counts.afterLast++
                    }
                    val word = actual[i-1].text
                    if (word == actual.getOrNull(i-2)?.text || word == actual.getOrNull(i)?.text)
                        counts.repeatedAdjacent++
                    i--
                }
                j > 0 && cost == matrix[i][j-1]+1 -> {
                    counts.omitted++
                    if (opening) counts.openingOmitted++
                    if (closing) counts.closingOmitted++
                    j--
                }
                else -> {
                    counts.substituted++
                    if (opening) counts.openingSubstituted++
                    if (closing) counts.closingSubstituted++
                    i--
                    j--
                }
            }
        }
        if (matrix.last().last() > 0) counts.pairsWithErrors++
        return matrix.last().last()
    }

    private fun percent(values: List<Long>, p: Double): Long {
        if (values.isEmpty()) return -1
        return values.sorted()[ceil(values.size*p).toInt()-1]
    }

    fun summary(cuts: FixtureCuts? = null, allowEmpty: Boolean = false,
                alignedCuts: FixtureCuts? = null): JSONObject {
        check(allowEmpty || nonempty > 0)
        var errors = hypotheses.last().size
        val edits = Edits().apply { inserted = errors; afterLast = errors }
        var early = 0
        var late = 0
        var openingLate = 0
        var openingEarly = 0
        var timedMatches = 0
        var matches = 0
        var assigned = 0
        var fromWord = 0
        val deltas = mutableListOf<Long>()
        // Reference voices are abstract A and B. A speaker tag can explain at most one voice.
        val labels = mutableMapOf<String,IntArray>()
        for (slot in 0 until repetitions) {
            val distance = align(hypotheses[slot],edits) { position, heard ->
                matches++
                val voice = if (position < first.size) 0 else 1
                if (heard.speaker != "unknown") {
                    assigned++
                    labels.getOrPut(heard.speaker) { IntArray(2) }[voice]++
                }
                if (heard.start != null) {
                    val base = origin(slot)
                    val onset = base+if (voice == 1) splitSamples*1000/Adts.RATE else 0L
                    val delta = heard.start-onset
                    if (position == 0 || position == first.size) {
                        deltas.add(abs(delta))
                        if (delta < -200L) openingEarly++
                        if (delta > 200L) openingLate++
                        if (heard.timed) fromWord++
                    }
                    if (heard.timed && fixtureSamples > 0) {
                        timedMatches++
                        val end = base+if (voice == 1) fixtureSamples*1000L/Adts.RATE
                            else splitSamples*1000L/Adts.RATE-1000L
                        if (delta < -200L) early++
                        if (heard.start > end+200L) late++
                    }
                }
            }
            errors += distance
            cuts?.add(slot,distance)
            alignedCuts?.add(slot,distance)
        }
        // Two empty slots also handle one-label and fully abstained runs.
        val counts = labels.values.toList()+listOf(IntArray(2),IntArray(2))
        val consistent = counts.indices.maxOf { i ->
            counts.indices.filter { it != i }.maxOf { j -> counts[i][0]+counts[j][1] }
        }
        check(edits.inserted+edits.omitted+edits.substituted == errors)
        check(matches+edits.omitted+edits.substituted == repetitions*reference.size)
        check(matches+edits.inserted+edits.substituted == heardTokens)
        return JSONObject().put("completeFixtures",repetitions).put("evidenceRows",rows)
            .put("unknownSpeakerRows",unknown).put("nonemptyRows",nonempty)
            .put("fixturesWithWords",hypotheses.take(repetitions).count { it.isNotEmpty() })
            .put("mergedKeywordRows",merged).put("referenceTokens",repetitions*reference.size)
            .put("tokenEdits",errors).put("heardTokens",heardTokens).put("matchedTokens",matches)
            .put("timedRows",timedRows).put("timedTokens",timedTokens)
            .put("matchedClipStarts",deltas.size).put("matchedWordClipStarts",fromWord)
            .put("clipStartDeltaP50Ms",percent(deltas,0.5)).put("clipStartDeltaP95Ms",percent(deltas,0.95))
            .put("assignedMatchedTokens",assigned).put("assignedLabelCount",labels.size)
            .put("unknownMatchedTokens",matches-assigned).put("inconsistentAssignedTokens",assigned-consistent)
            .put("consistentAssignedTokens",consistent)
            .put("reviewedRows",reviewed).put("fallbackRows",fallback)
            .put("edits",edits.summary()).put("silence",silentParts())
            .put("clipStartsEarly200Ms",openingEarly).put("clipStartsLate200Ms",openingLate)
            .put("timedMatchedTokens",timedMatches).put("tokenStartsBeforeClip200Ms",early)
            .put("tokenStartsAfterClip200Ms",late)
            .apply { if (cuts != null) put("cuts",cuts.summary(errors)) }
            .apply { if (alignedCuts != null) put("alignedCuts",alignedCuts.summary(errors)) }
    }
}
