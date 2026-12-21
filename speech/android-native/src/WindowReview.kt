package org.chronicleatlas.speech

import java.io.Closeable
import java.io.File
import java.io.IOException
import java.util.TreeMap
import java.util.UUID
import java.util.concurrent.CancellationException

/** Half-open media milliseconds. Slots are 0..7 in ONE anonymous epoch. */
data class ActivitySpan(
    val startMs: Long,
    val endMs: Long,
    val slots: List<Int>,
    val overlapRisk: Boolean,
) {
    val suggestedSlot: Int? get() = if (overlapRisk) null else slots.singleOrNull()
}

sealed class WindowReview {
    class Ready internal constructor(
        val epochId: String,
        val startMs: Long,
        val endMs: Long,
        val frameCount: Int,
        val spans: List<ActivitySpan>,
    ) : WindowReview() {
        val frameMs: Int get() = 10
        val verified: Boolean get() = false
    }

    enum class Reason { INVALID_INPUT, MODEL_UNAVAILABLE, LIBRARY_UNAVAILABLE, PROCESSING_FAILED }
    class Unavailable(val reason: Reason) : WindowReview()
}

/** Streaming thresholding with the timing convention from the pinned native release. */
private class Channel(private val high: Float, private val low: Float) {
    private var start: Int? = null
    private val ranges = mutableListOf<Pair<Int, Int>>()

    fun observe(atMs: Int, probability: Float) {
        val open = start
        if (open == null && probability > high) {
            start = maxOf(0, atMs - 229)
        } else if (open != null && probability < low) {
            append(open, atMs + 79)
            start = null
        }
    }

    private fun append(left: Int, right: Int) {
        val previous = ranges.lastOrNull()
        if (previous != null && left - previous.second < 296) {
            ranges[ranges.lastIndex] = previous.first to maxOf(previous.second, right)
        } else {
            ranges.add(left to right)
        }
    }

    fun finish(endMs: Int): List<Pair<Int, Int>> {
        start?.let { append(it, endMs) }
        return ranges.map { it.first to minOf(endMs, it.second) }
            .filter { it.second - it.first >= 511 }
    }
}

/** Keeps primary activity and marks possible overlap from a looser second segmentation. */
internal class ActivityBuilder(private val startMs: Long, private val durationMs: Int) {
    private val primary = Array(8) { Channel(.641f, .561f) }
    private val secondary = Array(8) { Channel(.441f, .361f) }
    private var count = 0
    private var ended = false

    fun append(frames: Frames) {
        check(!ended && frames.firstFrame == count.toLong() && frames.speakerCount == 8)
        check(frames.probabilities.size % 8 == 0)
        for (i in 0 until frames.frameCount) {
            for (slot in 0..7) {
                val p = frames.probabilities[i * 8 + slot]
                check(p.isFinite() && p in 0f..1f)
                primary[slot].observe(count * 10, p)
                secondary[slot].observe(count * 10, p)
            }
            count++
        }
    }

    fun finish(): WindowReview.Ready {
        check(!ended && kotlin.math.abs(count * 10 - durationMs) <= 100)
        ended = true
        val changes = TreeMap<Int, Int>()
        fun toggle(ms: Int, bit: Int) {
            changes[ms] = (changes[ms] ?: 0) xor bit
        }
        for (slot in 0..15) {
            val channel = if (slot < 8) primary[slot] else secondary[slot - 8]
            for ((left, right) in channel.finish(minOf(durationMs, count * 10))) {
                toggle(left, 1 shl slot)
                toggle(right, 1 shl slot)
            }
        }
        val spans = mutableListOf<ActivitySpan>()
        var state = 0
        var previous = 0
        for ((at, delta) in changes) {
            val strong = state and 255
            val risk = Integer.bitCount(strong) > 1 || Integer.bitCount(state ushr 8) > 1
            if (previous < at && (strong != 0 || risk)) {
                val slots = (0..7).filter { strong and (1 shl it) != 0 }
                val prior = spans.lastOrNull()
                if (prior != null && prior.endMs == startMs + previous &&
                    prior.slots == slots && prior.overlapRisk == risk) {
                    spans[spans.lastIndex] = prior.copy(endMs = startMs + at)
                } else {
                    spans += ActivitySpan(startMs + previous, startMs + at, slots, risk)
                }
            }
            state = state xor delta
            previous = at
        }
        check(state == 0)
        return WindowReview.Ready(UUID.randomUUID().toString(), startMs, startMs + durationMs, count, spans)
    }
}

/**
 * Analyze one bounded input off the recorder and UI threads. Never join slot numbers
 * across results. On unavailable status retain original audio and earlier hypotheses.
 */
fun reviewWindow(
    modelPath: String,
    pcm16k: FloatArray,
    mediaStartMs: Long,
    centerFrames: Int = 100,
): WindowReview {
    val token = UUID.randomUUID().toString()
    return SessionWindowReviewer(modelPath, token, centerFrames).use {
        it.reviewWindow(token, pcm16k, mediaStartMs)
    }
}

/**
 * A short-lived, serialized worker for independent windows from ONE recording.
 * Close at session end or immediately on withdrawal. No audio or labels are saved.
 */
class SessionWindowReviewer(
    private val modelPath: String,
    private val sessionToken: String,
    private val centerFrames: Int = 100,
) : Closeable {
    private var engine: NativeDiarizer? = null
    private var closed = false
    private var lastModified = 0L

    private fun start(epochMs: Int): NativeDiarizer {
        val file = File(modelPath)
        val active = engine
        if (active == null) {
            lastModified = file.lastModified()
            return NativeDiarizer(modelPath, centerFrames, epochMs).also { engine = it }
        }
        // The caller controls the private model path. Do not keep a deleted or
        // replaced model active across windows. A fresh handle verifies the hash.
        if (!file.isFile || file.length() != 107_012_128L || file.lastModified() != lastModified)
            throw IOException("Model unavailable")
        active.nextEpoch(epochMs)
        return active
    }

    @Synchronized
    fun reviewWindow(sessionToken: String, pcm16k: FloatArray, mediaStartMs: Long): WindowReview {
        if (closed || sessionToken.isBlank() || this.sessionToken != sessionToken) {
            close()
            return WindowReview.Unavailable(WindowReview.Reason.INVALID_INPUT)
        }
        val duration = pcm16k.size / 16
        if (pcm16k.size !in 1_600..9_600_000 || mediaStartMs < 0 ||
            mediaStartMs > Long.MAX_VALUE - duration || centerFrames !in 1..264 ||
            !pcm16k.all { it.isFinite() && it in -1f..1f }) {
            return WindowReview.Unavailable(WindowReview.Reason.INVALID_INPUT)
        }
        var success = false
        return try {
            if (Thread.currentThread().isInterrupted) throw CancellationException()
            val activity = ActivityBuilder(mediaStartMs, duration)
            val model = start((pcm16k.size + 15) / 16)
            for (i in pcm16k.indices step 16_000) {
                if (Thread.currentThread().isInterrupted) throw CancellationException()
                activity.append(model.push(pcm16k.copyOfRange(i, minOf(i + 16_000, pcm16k.size))))
            }
            activity.append(model.finish())
            if (Thread.currentThread().isInterrupted) throw CancellationException()
            activity.finish().also { success = true }
        } catch (_: IOException) {
            WindowReview.Unavailable(WindowReview.Reason.MODEL_UNAVAILABLE)
        } catch (_: SecurityException) {
            WindowReview.Unavailable(WindowReview.Reason.MODEL_UNAVAILABLE)
        } catch (_: IllegalArgumentException) {
            WindowReview.Unavailable(WindowReview.Reason.MODEL_UNAVAILABLE)
        } catch (_: LinkageError) {
            WindowReview.Unavailable(WindowReview.Reason.LIBRARY_UNAVAILABLE)
        } catch (cancelled: CancellationException) {
            throw cancelled
        } catch (_: IllegalStateException) {
            WindowReview.Unavailable(WindowReview.Reason.PROCESSING_FAILED)
        } finally {
            if (!success) {
                engine?.close()
                engine = null
            }
        }
    }

    @Synchronized
    override fun close() {
        closed = true
        engine?.close()
        engine = null
    }
}
