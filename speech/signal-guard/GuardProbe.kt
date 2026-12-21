package org.chronicleatlas.app

import java.io.DataInputStream

/** CI only. Length-prefixed public fixtures on stdin, boolean and elapsed time on stdout. */
fun main(args: Array<String>) {
    require(args.size <= 1)
    val test = when (args.singleOrNull()) {
        "--variation" -> ::sufficientVariation
        "--relative" -> ::sufficientRelativeChange
        null -> ::sufficientVoice
        else -> error("Invalid voice check")
    }
    check(!sufficientVoice(FloatArray(15_999)))
    check(!sufficientVoice(FloatArray(128_001)))
    check(!sufficientVoice(FloatArray(16_000)))
    check(!sufficientVoice(FloatArray(16_000) { .01f }))
    check(!sufficientVoice(FloatArray(16_001) { if (it == 16_000) Float.NaN else .01f }))
    val data = DataInputStream(System.`in`.buffered())
    val output = System.out.bufferedWriter()
    while (true) {
        val size = data.readInt()
        if (size == 0) break
        require(size in 1..128_000)
        val pcm = FloatArray(size) { data.readFloat() }
        val start = System.nanoTime()
        val allowed = test(pcm)
        val elapsed = System.nanoTime()-start
        pcm.fill(0f)
        output.write("${if (allowed) 1 else 0} $elapsed\n")
    }
    output.flush()
}
