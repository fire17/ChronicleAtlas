package org.chronicleatlas.app

/**
 * Sherpa JNI strips incomplete UTF-8 code points from individual byte-BPE tokens,
 * while the full decoded string can still be intact. A split code point can cross
 * a token boundary. It can never consume an ASCII space. Anchor timing only to
 * those surviving word boundaries, using the unmodified full text for display.
 */
internal fun alignPartialWords(text:String,pieces:Array<String>,starts:FloatArray,
                               durations:FloatArray,segment:Utterance):List<AlignedWord>? {
    if (pieces.isEmpty() || pieces.size>512 || pieces.size!=starts.size || starts.size!=durations.size ||
        text.length>8192 || text.isBlank() || '\uFFFD' in text ||
        text.any { it.isWhitespace() && it!=' ' } ||
        pieces.any { '\uFFFD' in it || it.trimStart(' ').any { c -> c.isWhitespace() } }) return null
    val blocks=Regex(" *[^ ]+").findAll(text).map { it.value }.toList()
    if (blocks.joinToString("")!=text) return null
    val cuts=mutableListOf(0)
    for (i in 1 until pieces.size) if (pieces[i].startsWith(' ')) cuts.add(i)
    if (blocks.size!=cuts.size) return null
    cuts.add(pieces.size)
    val out=mutableListOf<AlignedWord>()
    for ((i,word) in blocks.withIndex()) {
        val lo=cuts[i]
        val hi=cuts[i+1]
        val expected=if (i==0) word.trimStart(' ') else word
        // Track all exact fragment positions, including repeated characters.
        // At most one non-ASCII code point can straddle any single boundary.
        var positions=setOf(0)
        var initial=-1
        var end=-1
        var previous=-1
        for (j in lo until hi) {
            val part=if (j==0) pieces[j].trimStart(' ') else pieces[j]
            val next=mutableSetOf<Int>()
            for (pos in positions) {
                if (expected.startsWith(part,pos)) next.add(pos+part.length)
                if (j>lo && pos<expected.length && expected[pos].code>=128) {
                    val after=Character.offsetByCodePoints(expected,pos,1)
                    if (expected.startsWith(part,after)) next.add(after+part.length)
                }
            }
            if (next.isEmpty()) return null
            positions=next
            val seconds=starts[j]
            val duration=durations[j]
            if (seconds !in 0f..21f || duration !in 0f..21f) return null
            val a=segment.start+Math.round(seconds*16000)
            val b=segment.start+Math.round((seconds+duration)*16000)
            if (a<previous-2 || a>segment.end+640) return null
            previous=a
            if (initial<0) initial=a
            end=maxOf(end,minOf(b,segment.end))
        }
        if (expected.length !in positions || initial<0 || initial/16>=end/16 ||
            out.isNotEmpty() && out.last().end/16>initial/16) return null
        out.add(AlignedWord(word,initial,end))
    }
    return out
}
