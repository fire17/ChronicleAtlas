package org.chronicleatlas.speech

import java.io.Closeable
import java.io.File
import java.io.IOException
import java.util.UUID
import java.util.concurrent.CancellationException
import kotlin.math.abs

/** CI experiment only. All clocks are milliseconds except internal 16 kHz sample offsets. */
internal data class SealedFile(val offset: Long, val duration: Long, val wall: Long) {
    fun validate(samples: Int) {
        require(duration in 100L..30_039L && samples in 1_600..480_640)
        require(offset in 0L..Long.MAX_VALUE-duration && wall in 0L..Long.MAX_VALUE-duration)
        require(abs(samples/16-duration) <= 1L)
    }

    fun continues(previous: SealedFile): Boolean {
        val expectedWall = previous.wall + previous.duration
        return offset == previous.offset + previous.duration && abs(wall-expectedWall) <= 1L
    }
}

/** Half-open local milliseconds. A slot may be compared only inside this epoch. */
internal data class FileActivity(
    val epoch: String,
    val file: SealedFile,
    val spans: List<ActivitySpan>,
)

internal sealed class EpochUpdate {
    data class Accepted(val ready: List<FileActivity>, val pending: SealedFile?) : EpochUpdate()
    data class Rejected(val reason: WindowReview.Reason) : EpochUpdate()
}

/**
 * One worker per recording. Calling submit never waits for another submission.
 * Acknowledgement can contain zero, one or two completed files, in media order.
 * Flush at a pause or normal stop. Close immediately on consent withdrawal.
 * On rejection replay unresolved files independently in the caller's fallback.
 */
internal class EpochReviewer(
    private val modelPath: String,
    private val owner: String,
) : Closeable {
    companion object {
        const val CAP_MS = 95_000
        private const val GUARD = 1_120 * 16
    }

    private data class Pending(val file: SealedFile, val start: Int, val end: Int)
    private var engine: NativeDiarizer? = null
    private var modified = 0L
    private var epoch = ""
    private var closed = false
    private var seen = 0
    private var count = 0
    private val scores = mutableListOf<Frames>()
    private var pending: Pending? = null
    private var lastEnd = 0L
    var peakScoreBytes = 0
        private set

    private fun checkSource() {
        if (Thread.currentThread().isInterrupted) throw CancellationException()
        val file = File(modelPath)
        if (!file.isFile || file.length() != 107_012_128L ||
            (engine != null && modified != file.lastModified())) throw IOException()
    }

    private fun begin() {
        val old = engine
        if (old == null) {
            modified = File(modelPath).lastModified()
            engine = NativeDiarizer(modelPath, epochMs = CAP_MS)
        } else {
            old.nextEpoch(CAP_MS)
        }
        epoch = UUID.randomUUID().toString()
    }

    private fun append(block: Frames) {
        check(block.firstFrame == count.toLong() && block.speakerCount == 8)
        count += block.frameCount
        check(count <= CAP_MS/10 + 10)
        if (block.frameCount > 0) scores.add(block)
        peakScoreBytes = maxOf(peakScoreBytes, count*8*4)
    }

    private fun activity(finalized: Boolean): List<ActivitySpan> {
        // Rebuild only the two threshold timelines. There is no second model invocation.
        val builder = ActivityBuilder(0, if (finalized) seen/16 else count*10)
        for (block in scores) builder.append(block)
        return builder.finish().spans
    }

    private fun release(item: Pending, spans: List<ActivitySpan>): FileActivity {
        val rows = spans.mapNotNull { span ->
            val left = maxOf(0, span.startMs*16-item.start)/16
            val right = minOf(item.end.toLong(), span.endMs*16)-item.start
            val stop = minOf(item.file.duration, right/16)
            if (stop > left) span.copy(startMs = left, endMs = stop) else null
        }
        return FileActivity(epoch, item.file, rows)
    }

    private fun clear() {
        scores.forEach { it.probabilities.fill(0f) }
        scores.clear()
        count = 0
        seen = 0
        pending = null
        epoch = ""
    }

    private fun finish(ready: MutableList<FileActivity>, current: Pending? = null) {
        if (seen == 0) return
        append(checkNotNull(engine).finish())
        val spans = activity(true)
        pending?.let { ready.add(release(it, spans)) }
        current?.let { ready.add(release(it, spans)) }
        clear()
    }

    private fun guarded(token: String, operation: (MutableList<FileActivity>) -> Unit): EpochUpdate {
        val ready = mutableListOf<FileActivity>()
        var accepted = false
        return try {
            require(!closed && owner.isNotBlank() && token == owner)
            checkSource()
            operation(ready)
            checkSource()
            check(ready.size <= 2)
            EpochUpdate.Accepted(ready, pending?.file).also { accepted = true }
        } catch (failure: CancellationException) {
            throw failure
        } catch (_: IllegalArgumentException) {
            EpochUpdate.Rejected(WindowReview.Reason.INVALID_INPUT)
        } catch (_: IOException) {
            EpochUpdate.Rejected(WindowReview.Reason.MODEL_UNAVAILABLE)
        } catch (_: SecurityException) {
            EpochUpdate.Rejected(WindowReview.Reason.MODEL_UNAVAILABLE)
        } catch (_: LinkageError) {
            EpochUpdate.Rejected(WindowReview.Reason.LIBRARY_UNAVAILABLE)
        } catch (_: IllegalStateException) {
            EpochUpdate.Rejected(WindowReview.Reason.PROCESSING_FAILED)
        } finally {
            if (!accepted) close()
        }
    }

    /** The caller owns and clears pcm upon return. Use explicitBreak on a known route change. */
    @Synchronized
    fun submit(token: String, file: SealedFile, pcm: FloatArray, explicitBreak: Boolean = false,
               terminal: Boolean = false): EpochUpdate = guarded(token) { ready ->
        file.validate(pcm.size)
        require(file.offset >= lastEnd && pcm.all { it.isFinite() && it in -1f..1f })
        val previous = pending
        if (previous != null && (explicitBreak || !file.continues(previous.file) ||
                seen + pcm.size > CAP_MS*16)) finish(ready)
        if (seen == 0) begin()
        val current = Pending(file, seen, seen+pcm.size)
        val active = checkNotNull(engine)
        for (i in pcm.indices step 16_000) {
            if (Thread.currentThread().isInterrupted) throw CancellationException()
            val packet = pcm.copyOfRange(i, minOf(i+16_000, pcm.size))
            try {
                append(active.push(packet))
            } finally {
                packet.fill(0f)
            }
        }
        seen = current.end
        lastEnd = file.offset + file.duration
        val back = pending
        if (terminal || seen == CAP_MS*16 || (back != null && count*160 < back.end+GUARD)) {
            finish(ready, current)
        } else {
            if (back != null) ready.add(release(back, activity(false)))
            pending = current
        }
    }

    @Synchronized
    fun flush(token: String): EpochUpdate = guarded(token) { ready -> finish(ready) }

    @Synchronized
    override fun close() {
        closed = true
        clear()
        engine?.close()
        engine = null
    }
}
