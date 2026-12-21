package org.chronicleatlas.app

import java.io.DataInputStream
import java.nio.ByteBuffer
import java.util.zip.CRC32
import kotlin.math.abs

// Type-only dependency for reviewSpans. This trial never calls optional native review.
internal data class ReviewSpan(val start:Int, val end:Int, val mask:Int, val risk:Boolean)

private fun waveformCrc(samples: FloatArray): Int {
    val bytes = ByteBuffer.allocate(samples.size*4)
    bytes.asFloatBuffer().put(samples)
    return CRC32().apply { update(bytes.array()) }.value.toInt()
}

/** One process per session. Only ephemeral, runner-local, public test inputs use this CLI. */
fun main() {
    val input = DataInputStream(System.`in`.buffered())
    val output = System.out.bufferedWriter()
    val index = VoiceIndex()
    val files = input.readInt()
    require(files in 1..64)
    repeat(files) { file ->
        val length = input.readInt()
        require(length in 1..500000)
        val pcm = FloatArray(length) { input.readFloat() }
        val n = input.readInt()
        require(n in 0..10000)
        val turns = List(n) {
            val a = input.readInt()
            val b = input.readInt()
            val key = input.readInt()
            require(a in 0 until b && b <= pcm.size && key >= 0)
            Span(a,b,setOf(key))
        }
        if (length < 3200 || pcm.none { abs(it) > .001f }) require(n == 0)
        val labels = mutableSetOf<Int>()
        val spans = disjoint(turns)
        require(spans.size == input.readInt())
        for (span in spans) {
            require(span.first == input.readInt() && span.last == input.readInt())
            require(span.labels.size == input.readInt())
            for (key in span.labels.sorted()) require(key == input.readInt())
        }
        val groups = spans.filter { !it.risk && it.labels.size == 1 }
            .groupBy { it.labels.first() }.entries.sortedByDescending { it.value.sumOf { s -> s.last-s.first } }
        var tested = 0
        for ((key, group) in groups) {
            val sample = FloatArray(minOf(8*16000, group.sumOf { it.last-it.first }))
            if (sample.size < 16000) continue
            var at = 0
            for (region in group.sortedByDescending { it.last-it.first }) {
                val count = minOf(sample.size-at, region.last-region.first)
                pcm.copyInto(sample, at, region.first, region.first+count)
                at += count
                if (at == sample.size) break
            }
            require(input.readInt() == key && input.readInt() == waveformCrc(sample))
            val dimensions = input.readInt()
            require(dimensions == 256)
            val embedding = FloatArray(dimensions) { input.readFloat() }
            require(embedding.all { it.isFinite() })
            val before = index.profiles.size
            val start = System.nanoTime()
            val allowed = sufficientVoice(sample)
            val id = if (allowed) index.assign(embedding, labels) else null
            val elapsed = System.nanoTime()-start
            if (id != null) labels.add(id)
            val born = index.profiles.size > before
            output.write("$file $key ${id ?: -1} ${if (born) 1 else 0} ${if (allowed) 1 else 0} $elapsed\n")
            sample.fill(0f)
            embedding.fill(0f)
            tested++
        }
        require(tested == input.readInt())
        pcm.fill(0f)
    }
    require(input.read() == -1)
    output.flush()
}
