package org.chronicleatlas.speech

import java.io.File
import java.nio.ByteBuffer
import java.nio.ByteOrder
import java.util.Locale
import kotlin.math.abs

private fun nanos() = System.nanoTime()
private fun ms(n: Long) = n / 1_000_000.0

private fun boundsChecks(path: String) {
    val high = FloatArray(240 * 8)
    for (i in 20..119) high[8 * i] = .95f
    for (i in 65..119) high[8 * i + 1] = .55f
    val builder = ActivityBuilder(90_000, 2_400)
    builder.append(Frames(0, 8, high))
    val result = builder.finish()
    check(result.spans == listOf(ActivitySpan(90_000, 90_421, listOf(0), false),
        ActivitySpan(90_421, 91_279, listOf(0), true)))
    check(result.spans.first().suggestedSlot == 0 && result.spans.last().suggestedSlot == null)
    check(!result.verified && result.frameMs == 10)
    check((reviewWindow(path, FloatArray(10), 0) as WindowReview.Unavailable).reason ==
        WindowReview.Reason.INVALID_INPUT)
    check((reviewWindow("$path.absent", FloatArray(1_600), 0) as WindowReview.Unavailable).reason ==
        WindowReview.Reason.MODEL_UNAVAILABLE)
}

private fun sessionChecks(path: String, pcm: FloatArray, offset: Long): WindowReview.Ready {
    val started = nanos()
    val worker = SessionWindowReviewer(path, "synthetic")
    worker.use {
        val clean = worker.reviewWindow("synthetic", pcm, offset) as WindowReview.Ready
        val fresh = ms(nanos() - started)
        val quiet = worker.reviewWindow("synthetic", FloatArray(32_000), 0) as WindowReview.Ready
        check(quiet.spans.isEmpty() && quiet.endMs == 2_000L)
        val before = nanos()
        val repeat = worker.reviewWindow("synthetic", pcm, offset) as WindowReview.Ready
        val reused = ms(nanos() - before)
        check(setOf(clean.epochId, quiet.epochId, repeat.epochId).size == 3)
        check(clean.frameCount == repeat.frameCount && clean.spans == repeat.spans)
        check(worker.reviewWindow("other-session", pcm, offset) is WindowReview.Unavailable)
        check(worker.reviewWindow("synthetic", pcm, offset) is WindowReview.Unavailable)
        println(String.format(Locale.ROOT,
            "REUSE_OK open_and_review_ms=%.2f reset_and_review_ms=%.2f silence_spans=%d",
            fresh, reused, quiet.spans.size))
        return clean
    }
}

/** AVD-only diagnostic. Run on an ephemeral test signal outside any app's data directory. */
fun main(args: Array<String>) {
    check(args.size == 3)
    boundsChecks(args[0])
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
    var reset = 0.0
    var calls = 0
    val startMs = 9_007_199_255L
    val activity = ActivityBuilder(startMs, 12_000)
    val values = ByteBuffer.allocate(1_208 * 8 * 4).order(ByteOrder.LITTLE_ENDIAN)
    fun accept(result: Frames) {
        check(result.firstFrame == count && result.speakerCount == 8)
        check(result.probabilities.size == result.frameCount * 8)
        for (value in result.probabilities) {
            check(value.isFinite() && value in 0f..1f)
            values.putFloat(value)
            peak = maxOf(peak, value)
            low = minOf(low, value)
        }
        activity.append(result)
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
        val resetStart = nanos()
        it.nextEpoch(1_000)
        reset = ms(nanos() - resetStart)
        val empty = it.finish()
        check(empty.firstFrame == 0L && empty.frameCount == 0)
    }
    model.close()
    check(abs(count - 1_200) <= 8 && peak > .2f && low < .1f) { "Unexpected activity timeline" }
    check(runCatching { model.finish() }.exceptionOrNull() is IllegalStateException)
    val first = activity.finish()
    val second = sessionChecks(args[0], pcm, startMs)
    check(first.epochId != second.epochId)
    check(first.spans.isNotEmpty() && second.spans.isNotEmpty())
    check(second.endMs == startMs + 12_000 && second.startMs == startMs)
    check(second.spans.all { span ->
        span.startMs >= startMs && span.startMs < span.endMs && span.endMs <= second.endMs
    })
    // Synthetic fixture only. Results stay on the runner until its numerical check.
    File(args[2], "scores.f32").writeBytes(values.array().copyOf(values.position()))
    File(args[2], "bounds.tsv").printWriter().use { output ->
        for (span in second.spans) {
            val mask = span.slots.fold(0) { state, slot -> state or (1 shl slot) }
            output.println("${span.startMs - startMs}\t${span.endMs - startMs}\t$mask\t${if (span.overlapRisk) 1 else 0}")
        }
    }
    println(String.format(Locale.ROOT,
        "NATIVE_OK frames=%d calls=%d init_ms=%.2f push_total_ms=%.2f push_max_ms=%.2f " +
        "finish_ms=%.2f reset_ms=%.3f first_input_ms=%d first_wall_ms=%.2f inference_rtf=%.4f peak=%.4f",
        count, calls, init, total, maxPush, finish, reset, firstInput, firstWall, (total + finish) / 12_000, peak))
}
