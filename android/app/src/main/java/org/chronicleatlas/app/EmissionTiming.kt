package org.chronicleatlas.app

import kotlin.math.roundToInt

/**
 * Zipformer emits a time point per piece, not a word boundary. The first
 * emitted piece was typically 240–260 ms after an energy onset on FLEURS.
 * Use local 40 ms cells with a fixed delay estimate. Never stretch a word
 * across a long pause, fabricate a missing piece, or trim the decoder text.
 */
internal fun emissionWords(text:String,pieces:Array<String>,times:FloatArray,
                           window:Utterance):List<AlignedWord>? {
    if (text.isBlank() || pieces.isEmpty() || pieces.size!=times.size) return null
    val normalized=pieces.map { it.replace('▁',' ') }.toTypedArray()
    if (normalized.any { it.isEmpty() || '\uFFFD' in it }) return null
    val raw=normalized.joinToString("")
    if (raw.trim()!=text.trim() || !raw.contains(text)) return null
    val duration=(window.end-window.start)/16000f
    if (times.any { !it.isFinite() || it<0f || it>duration+0.45f }) return null
    val at=IntArray(times.size) { (times[it]*1000f).roundToInt()-240 }
    if (at.indices.any { i->i>0 && at[i]<=at[i-1] }) return null
    val starts=FloatArray(times.size)
    val lengths=FloatArray(times.size)
    for (i in at.indices) {
        val left=if (i==0) 100 else minOf(100,(at[i]-at[i-1])/2)
        val right=if (i==at.lastIndex) 100 else minOf(100,(at[i+1]-at[i])/2)
        val a=maxOf(0,at[i]-left)
        val b=maxOf(a,at[i]+right)
        starts[i]=a/1000f
        lengths[i]=(b-a)/1000f
    }
    return alignWords(text,normalized,starts,lengths,window)
}

/** Broader support can only veto an identity, never introduce one. */
internal fun guardedAttribution(word:AlignedWord,spans:List<Span>,identities:Map<Int,Int>):Attribution {
    val exact=who(word.start,word.end,spans,identities)
    if (exact.tag==null) return exact
    val wider=who(maxOf(0,word.start-3200),word.end+3200,spans,identities)
    if (wider.options.any { it!=exact.tag } || wider.overlap>0 ||
        spans.any { it.first<word.end+3200 && it.last>word.start-3200 &&
                    (it.labels.isEmpty() || it.labels.any { key->key !in identities }) })
        return Attribution(null,"boundary",wider.options,exact.overlap)
    return exact
}
