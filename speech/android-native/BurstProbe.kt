package org.chronicleatlas.speech.bench

import org.chronicleatlas.speech.Frames
import org.chronicleatlas.speech.NativeDiarizer
import java.io.File
import java.nio.ByteBuffer
import java.nio.ByteOrder
import java.util.Locale
import kotlin.math.max

private data class Plan(
    val name: String,
    val center: Int,
    val right: Int,
    val cache: Int,
    val packetMs: Int = 80,
)

private fun runBurst(modelPath: String, plan: Plan, signal: FloatArray) {
    val clock = System.nanoTime()
    val native = NativeDiarizer(modelPath, plan.center, signal.size / 16, plan.right, plan.cache)
    val initMs = (System.nanoTime() - clock) / 1e6
    native.use {
        val productive = mutableListOf<Double>()
        val lag = mutableListOf<Double>()
        var released = 0
        var queue = 0.0
        var pushes = 0
        var firstInput = -1.0
        var firstDelivery = -1.0
        fun report(result: Frames, seen: Int, cost: Double) {
            check(result.firstFrame == released.toLong())
            val audioMs = seen / 16.0
            queue = max(audioMs, queue) + cost
            if (result.frameCount > 0 && firstInput < 0) {
                firstInput = audioMs
                firstDelivery = queue
            }
            repeat(result.frameCount) {
                released++
                lag += max(0.0, queue - released * 10.0)
            }
        }

        val processStart = android.os.Process.getElapsedCpuTime()
        val start = System.nanoTime()
        for (offset in signal.indices step plan.packetMs * 16) {
            val end = minOf(offset + plan.packetMs * 16, signal.size)
            val chunk = signal.copyOfRange(offset, end)
            val before = System.nanoTime()
            val result = native.push(chunk)
            val ms = (System.nanoTime() - before) / 1e6
            if (result.frameCount > 0) productive += ms
            pushes++
            report(result, end, ms)
        }
        val before = System.nanoTime()
        val tail = native.finish()
        val finishMs = (System.nanoTime() - before) / 1e6
        report(tail, signal.size, finishMs)
        val totalMs = (System.nanoTime() - start) / 1e6
        val cpuMs = android.os.Process.getElapsedCpuTime() - processStart
        check(productive.size >= 3 && kotlin.math.abs(released - signal.size / 160) <= 8)
        val others = productive.drop(1).sorted()
        lag.sort()
        val audioMs = signal.size / 16.0
        println(String.format(Locale.ROOT,
            "BURST_%s init_ms=%.1f calls=%d yields=%d frames=%d first_audio_ms=%.1f " +
            "first_push_ms=%.1f repeat_median_ms=%.1f max_push_ms=%.1f finish_ms=%.1f " +
            "wall_rtf=%.4f cpu_per_second=%.4f serial_first_ms=%.1f serial_p95_ms=%.1f",
            plan.name, initMs, pushes, productive.size, released, firstInput, productive.first(),
            (others[others.size / 2] + others[(others.size - 1) / 2]) / 2,
            productive.max(), finishMs, totalMs / audioMs, cpuMs / audioMs, firstDelivery,
            lag[(lag.size * .95).toInt()]))
    }
}

/** Back-to-back work with a simulated serial queue. No artificial pacing in this probe. */
fun main(args: Array<String>) {
    val source = FloatArray(12 * 16_000)
    ByteBuffer.wrap(File(args[1]).readBytes()).order(ByteOrder.LITTLE_ENDIAN)
        .asFloatBuffer().get(source)
    val signal = FloatArray(source.size * 3) { source[it % source.size] }
    val plans = listOf(
        Plan("reference", 100, 1, 264),
        Plan("half", 50, 1, 264),
        Plan("compact", 50, 1, 128),
        Plan("lookahead", 50, 4, 128),
        Plan("packet640", 50, 1, 128, 640),
    )
    for (plan in plans) runBurst(args[0], plan, signal)
    println("BURST_OK")
}
