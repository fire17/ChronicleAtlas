package org.chronicleatlas.app

import android.content.Context
import android.os.Process
import android.os.SystemClock
import org.json.JSONObject
import kotlin.math.abs

/**
 * Same warmed acoustic service, same input files, A/B/B/A. Decode once in the main process
 * for both policies, as required by the speech engine. Only the number of Binder calls varies.
 * Compare raw time spans, slot masks and overlap flags without exporting them.
 */
internal class ReviewGateStudy(
    private val ctx: Context,
    private val emit: (String,JSONObject) -> Unit
) {
    private fun clock() = SystemClock.elapsedRealtimeNanos()
    private fun ms(nanos: Long) = nanos/1_000_000.0

    fun measure(profile: String, id: String, parts: List<Segment>) {
        check(ReviewPack.available(ctx) && Integration.db(ctx).pending() == 0)
        val chunks = parts.map { Chunk(id,it.file,it.offsetMs,it.durationMs,it.startedAt) }
        val reference = arrayOfNulls<List<ReviewSpan>>(chunks.size)
        val needed = BooleanArray(chunks.size)
        val order = listOf(false,true,true,false)
        val times = LongArray(order.size)
        var baselineDrift = 0
        var candidateDrift = 0
        var voicedSpans = 0
        var comparisons = 0
        var quietSpans = 0
        var allZero = 0
        var short = 0
        var lowEnergy = 0
        AcousticClient(ctx).use { client ->
            fun review(c: Chunk) = checkNotNull(client.check(c) {
                ReviewPack.available(ctx) && c.file.isFile
            }) { "Optional reviewer unavailable during the paired test" }

            val start = clock()
            val warm = review(chunks.first())
            val pid = client.workerPid
            check(pid > 0 && pid != Process.myPid())
            emit("warm",JSONObject().put("profile",profile).put("elapsedMs",ms(clock()-start))
                .put("spans",warm.size).put("separateProcess",true))
            for ((pass,skip) in order.withIndex()) {
                val began = clock()
                var decode = 0L
                var eligibleCalls = 0L
                var excludedCalls = 0L
                var calls = 0
                var live = 0
                var checkpoint = began
                for ((i,chunk) in chunks.withIndex()) {
                    val reading = clock()
                    val samples = pcm16k(chunk.file)
                    val eligible = try {
                        // Exact existing Inference.infer condition, including strict comparison.
                        val keep = speechInputEligible(samples)
                        check(keep == (samples.size >= 3200 && samples.any { abs(it) > .001f }))
                        if (pass == 0 && !keep) {
                            when {
                                samples.size < 3200 -> short++
                                samples.all { it == 0f } -> allZero++
                                else -> lowEnergy++
                            }
                        }
                        keep
                    } finally { samples.fill(0f) }
                    decode += clock()-reading
                    if (pass == 0) needed[i] = eligible else check(needed[i] == eligible)
                    if (eligible) live++
                    if (skip && !eligible) continue
                    val invocation = clock()
                    val spans = review(chunk)
                    val duration = clock()-invocation
                    check(client.workerPid == pid)
                    calls++
                    if (eligible) eligibleCalls += duration else excludedCalls += duration
                    if (pass == 0) {
                        reference[i] = spans
                        if (eligible) voicedSpans += spans.size else quietSpans += spans.size
                    } else if (eligible) {
                        comparisons++
                        if (reference[i] != spans) {
                            if (skip) candidateDrift++ else baselineDrift++
                        }
                    }
                    if (clock()-checkpoint > 30_000_000_000L) {
                        checkpoint = clock()
                        emit("review-progress",JSONObject().put("profile",profile).put("pass",pass)
                            .put("windows",i+1).put("elapsedMs",ms(checkpoint-began)))
                    }
                }
                times[pass] = clock()-began
                check(calls == if (skip) live else parts.size)
                emit("review-pass",JSONObject().put("profile",profile).put("pass",pass)
                    .put("precheck",skip).put("calls",calls).put("eligibleWindows",live)
                    .put("elapsedMs",ms(times[pass])).put("decodeAndGateMs",ms(decode))
                    .put("eligibleServiceMs",ms(eligibleCalls)).put("excludedServiceMs",ms(excludedCalls)))
            }
        }
        val before = times[0]+times[3]
        val after = times[1]+times[2]
        val included = needed.count { it }
        check(included in 1 until chunks.size && voicedSpans > 0)
        check(short+allZero+lowEnergy+included == chunks.size && comparisons == 3*included)
        emit("review",JSONObject().put("profile",profile).put("segments",chunks.size)
            .put("eligible",included).put("allZero",allZero).put("sub200ms",short)
            .put("belowThreshold",lowEnergy).put("eligibleSpans",voicedSpans)
            .put("excludedSpans",quietSpans).put("comparisons",comparisons)
            .put("baselineDrift",baselineDrift).put("candidateDrift",candidateDrift)
            .put("meanBaselineMs",ms(before)/2).put("meanPrecheckMs",ms(after)/2)
            .put("elapsedRatio",before.toDouble()/after))
        check(candidateDrift == 0 && baselineDrift == 0) { "Reviewer spans changed across warm passes" }
        check(Integration.db(ctx).pending() == 0)
    }
}
