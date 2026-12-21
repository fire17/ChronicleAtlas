package org.chronicleatlas.app

import java.io.DataInputStream
import java.nio.ByteBuffer
import java.util.zip.CRC32

internal data class ReviewSpan(val start:Int, val end:Int, val mask:Int, val risk:Boolean)

private fun checkSelection() {
    val group = listOf(Span(0,128000,setOf(0)),Span(150000,214000,setOf(0)))
    check(evidenceRanges(group, Enrollment.LEADING) == group.take(1))
    val result = evidenceRanges(group, Enrollment.INTERIOR)
    check(result == listOf(Span(16000,112000,setOf(0)),Span(166000,198000,setOf(0))))
    val one = listOf(Span(12,128015,setOf(1)))
    for (method in listOf(Enrollment.INTERIOR,Enrollment.CENTER)) {
        check(evidenceRanges(one,method) == listOf(Span(13,128013,setOf(1))))
    }
    val odd = listOf(Span(0,64001,setOf(0)),Span(64002,128003,setOf(0)))
    check(evidenceRanges(odd,Enrollment.INTERIOR) == listOf(odd.first(),Span(64003,128002,setOf(0))))
}

fun main() {
    checkSelection()
    val input = DataInputStream(System.`in`.buffered())
    val output = System.out.bufferedWriter()
    val method = Enrollment.entries[input.readInt()]
    val files = input.readInt()
    require(files in 1..128)
    val index = VoiceIndex()
    repeat(files) { file ->
        val length = input.readInt()
        require(length in 1..500000)
        val pcm = FloatArray(length) { input.readFloat() }
        val n = input.readInt()
        require(n in 0..20000)
        val spans = List(n) {
            val a = input.readInt()
            val b = input.readInt()
            val count = input.readInt()
            require(a in 0 until b && b <= length && count in 1..64)
            Span(a,b,List(count) { input.readInt() }.toSet())
        }
        val groups = spans.filter { it.labels.size == 1 }.groupBy { it.labels.first() }
            .entries.sortedByDescending { it.value.sumOf { s -> s.last - s.first } }
        val used = mutableSetOf<Int>()
        var seen = 0
        for ((key, group) in groups) {
            val capacity = minOf(128000, group.sumOf { it.last - it.first })
            if (capacity < 16000) continue
            val start = System.nanoTime()
            val intervals = evidenceRanges(group, method)
            val selectionNs = System.nanoTime() - start
            require(key == input.readInt())
            require(intervals.size == input.readInt())
            val sample = FloatArray(capacity)
            var written = 0
            for (part in intervals) {
                require(part.first == input.readInt() && part.last == input.readInt())
                pcm.copyInto(sample,written,part.first,part.last)
                written += part.last - part.first
            }
            require(written == capacity)
            val serialized = ByteBuffer.allocate(sample.size*4)
            serialized.asFloatBuffer().put(sample)
            require(CRC32().apply { update(serialized.array()) }.value.toInt() == input.readInt())
            val vector = FloatArray(256) { input.readFloat() }
            require(vector.all { it.isFinite() })
            val before = index.profiles.size
            val tick = System.nanoTime()
            val eligible = sufficientVoice(sample)
            val label = if (eligible) index.assign(vector,used) else null
            val cost = System.nanoTime() - tick + selectionNs
            if (label != null) used.add(label)
            output.write("$file $key ${label ?: -1} ${if (before < index.profiles.size) 1 else 0} ${if (eligible) 1 else 0} $cost\n")
            vector.fill(0f)
            sample.fill(0f)
            seen++
        }
        require(seen == input.readInt())
        pcm.fill(0f)
    }
    require(input.read() == -1)
    output.flush()
}
