package org.chronicleatlas.app

import kotlin.math.roundToInt

/** All indices are relative to one sealed file, end exclusive, at 16 kHz. */
internal data class Utterance(val start:Int,val end:Int)
internal data class AlignedWord(val text:String,val start:Int,val end:Int)
internal data class Attribution(
    val tag:Int?,val reason:String,val options:Set<Int>,val overlap:Int
)

/** Decoder calls follow speech and long pauses. Never discard speech at a slot boundary. */
internal fun utterances(spans:List<Span>,size:Int):List<Utterance> {
    val result=mutableListOf<Utterance>()
    val limit=20*16000
    var start=-1
    var end=0
    fun finish() {
        if (start>=0 && end>start) result.add(Utterance(start,end))
        start=-1
    }
    for (s in spans) {
        require(s.first>=end && s.last in (s.first+1)..size)
        if (start>=0 && (s.first-end>16000 || s.last-start>limit)) finish()
        if (start<0) start=s.first
        end=s.last
        while (end-start>limit) {
            // Split long continuous speech without a tiny terminal fragment.
            val split=if (end-start<limit+32000) start+(end-start)/2 else start+limit
            result.add(Utterance(start,split))
            start=split
        }
    }
    finish()
    return result
}

/** Never reconstruct the transcript from independently decoded UTF-8 byte pieces.
 * At incomplete UTF-8 boundaries the fallback proves word grouping separately.
 * In either case a mismatch with the decoder's complete string withholds timing.
 */
internal fun alignWords(text:String,pieces:Array<String>,starts:FloatArray,durations:FloatArray,
                        segment:Utterance):List<AlignedWord>? {
    if (text.isBlank() || pieces.isEmpty() || pieces.size!=starts.size || durations.size!=pieces.size) return null
    val all=pieces.joinToString("")
    if (all.contains('\uFFFD')) return null
    if (!all.contains(text) || pieces.any { it.isEmpty() })
        return alignPartialWords(text,pieces,starts,durations,segment)
    val left=all.indexOf(text)
    val right=left+text.length
    if (left<0 || all.take(left).isNotBlank() || all.drop(right).isNotBlank()) return null
    val words=mutableListOf<AlignedWord>()
    var cursor=0
    var prev=segment.start
    var carry=""
    for (i in pieces.indices) {
        val item=pieces[i]
        val a=maxOf(left,cursor)
        cursor+=item.length
        val b=minOf(right,cursor)
        if (a>=b) continue
        val begin=starts[i]
        val duration=durations[i]
        if (!begin.isFinite() || !duration.isFinite() || begin !in 0f..21f || duration !in 0f..21f) return null
        val start=segment.start+(begin*16000f).roundToInt()
        val end=minOf(segment.end,segment.start+((begin+duration)*16000f).roundToInt())
        if (start<prev-2 || start>segment.end+640) return null
        prev=start
        val part=carry+all.substring(a,b)
        if (part.isBlank()) { carry=part; continue }
        carry=""
        val last=words.lastOrNull()
        if (last==null || part.first().isWhitespace()) {
            words.add(AlignedWord(part,minOf(segment.end,start),end))
        } else {
            words[words.lastIndex]=last.copy(text=last.text+part,end=maxOf(last.end,end))
        }
    }
    if (words.isEmpty()) return null
    if (carry.isNotEmpty()) words[words.lastIndex]=words.last().copy(text=words.last().text+carry)
    if (words.joinToString(""){ it.text }!=text) return null
    for ((i,w) in words.withIndex()) {
        if (w.end/16<=w.start/16 || i>0 && w.start/16<words[i-1].end/16) return null
    }
    return words
}

/** No interpolation through speech from an unknown or competing speaker. */
internal fun who(start:Int,end:Int,spans:List<Span>,identities:Map<Int,Int>):Attribution {
    val voices=linkedSetOf<Int>()
    var overlap=0
    var unknown=0
    var speech=0
    for (s in spans) {
        val shared=minOf(end,s.last)-maxOf(start,s.first)
        if (shared<=0) continue
        speech+=shared
        if (s.risk || s.labels.size>1) overlap+=shared
        val mapped=s.labels.mapNotNull { identities[it] }
        if (mapped.size!=s.labels.size || mapped.isEmpty()) unknown+=shared
        voices.addAll(mapped)
    }
    val reason=when {
        overlap>0 -> "overlap"
        voices.size>1 -> "boundary"
        unknown>0 || voices.isEmpty() || speech<1280 || speech*2<end-start -> "insufficient"
        else -> "hypothesis"
    }
    return Attribution(if (reason=="hypothesis") voices.single() else null,reason,voices,overlap)
}
