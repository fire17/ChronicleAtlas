package org.chronicleatlas.app

import java.io.DataInputStream
import java.io.DataOutputStream

internal data class ReviewSpan(val start:Int, val end:Int, val mask:Int, val risk:Boolean)

// Diagnostic grid only. There are no decoded words, participant names or raw utterances.
fun main() {
    val input = DataInputStream(System.`in`.buffered())
    val output = DataOutputStream(System.out.buffered())
    val files = input.readInt()
    require(files in 1..128)
    repeat(files) {
        val size = input.readInt()
        require(size in 1..500000)
        val identities = mutableMapOf<Int, Int>()
        val count = input.readInt()
        require(count in 0..32)
        repeat(count) { identities[input.readInt()] = input.readInt() }
        val n = input.readInt()
        require(n in 0..20000)
        var previous = 0
        val spans = List(n) {
            val a = input.readInt()
            val b = input.readInt()
            val number = input.readInt()
            require(previous <= a && a < b && b <= size && number in 0..64)
            previous = b
            Span(a,b,List(number) { input.readInt() }.toSet())
        }
        for (i in 0 until size/3200) {
            val start = i*3200
            val end = start+3200
            val direct = who(start,end,spans,identities)
            val wider = guardedAttribution(AlignedWord("",start,end),spans,identities)
            require(wider.tag == null || wider.tag == direct.tag)
            output.writeInt(direct.tag ?: -1)
            output.writeInt(wider.tag ?: -1)
            output.writeInt(direct.overlap)
        }
    }
    require(input.read() == -1)
    output.flush()
}
