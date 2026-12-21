package org.chronicleatlas.speech

import java.io.File
import java.nio.ByteBuffer
import java.nio.ByteOrder
import java.util.Locale
import kotlin.math.abs

private fun nanos() = System.nanoTime()
private fun ms(n: Long) = n / 1_000_000.0

/** AVD-only diagnostic. Run on an ephemeral test signal outside any app's data directory. */
fun main(args: Array<String>) {
    check(args.size == 2)
    val bytes = File(args[1]).readBytes()
    check(bytes.size == 12 * 16_000 * 4)
    val pcm = FloatArray(bytes.size / 4)
    ByteBuffer.wrap(bytes).order(ByteOrder.LITTLE_ENDIAN).asFloatBuffer().get(pcm)
    val opened = nanos()
    val model = NativeDiarizer(args[0], centerFrames = 100, epochMs = 12_000)
    val init = ms(nanos() - opened)
    var count = 0L
    var firstWall = -1.0
    var firstInput = -1
    var total = 0.0
    var maxPush = 0.0
    var peak = 0f
    var low = Float.POSITIVE_INFINITY
    var finish = 0.0
    var calls = 0
    fun accept(result: Frames) {
        check(result.firstFrame == count && result.speakerCount == 8)
        check(result.probabilities.size == result.frameCount * 8)
        for (value in result.probabilities) {
            check(value.isFinite() && value in 0f..1f)
            peak = maxOf(peak, value)
            low = minOf(low, value)
        }
        count += result.frameCount
    }
    model.use {
        check(runCatching { it.push(floatArrayOf(Float.NaN)) }.exceptionOrNull() is IllegalArgumentException)
        check(runCatching { it.push(floatArrayOf()) }.exceptionOrNull() is IllegalArgumentException)
        val start = nanos()
        for (offset in pcm.indices step 1_280) {
            val end = minOf(offset + 1_280, pcm.size)
            val samples = pcm.copyOfRange(offset, end)
            // Pace this consumer at 16 kHz so firstWall includes input buffering and compute.
            val due = start + end.toLong() * 62_500L
            val wait = due - nanos()
            if (wait > 0) Thread.sleep(wait / 1_000_000, (wait % 1_000_000).toInt())
            val before = nanos()
            val result = it.push(samples)
            val now = nanos()
            val duration = ms(now - before)
            if (result.frameCount > 0 && firstInput < 0) {
                firstInput = end / 16
                firstWall = ms(now - start)
            }
            accept(result)
            calls++
            total += duration
            maxPush = maxOf(maxPush, duration)
        }
        check(runCatching { it.push(floatArrayOf(0f)) }.exceptionOrNull() is IllegalArgumentException)
        check(firstInput in 8_000..8_320) { "First frame missing or delayed beyond expected buffer" }
        val before = nanos()
        val result = it.finish()
        finish = ms(nanos() - before)
        check(result.frameCount > 0)
        accept(result)
        check(runCatching { it.finish() }.exceptionOrNull() is IllegalStateException)
        check(runCatching { it.push(floatArrayOf(0f)) }.exceptionOrNull() is IllegalStateException)
    }
    model.close()
    check(abs(count - 1_200) <= 8 && peak > .2f && low < .1f) { "Unexpected activity timeline" }
    check(runCatching { model.finish() }.exceptionOrNull() is IllegalStateException)
    println(String.format(Locale.ROOT,
        "NATIVE_OK frames=%d calls=%d init_ms=%.2f push_total_ms=%.2f push_max_ms=%.2f " +
        "finish_ms=%.2f first_input_ms=%d first_wall_ms=%.2f inference_rtf=%.4f peak=%.4f",
        count, calls, init, total, maxPush, finish, firstInput, firstWall, (total + finish) / 12_000, peak))
}
