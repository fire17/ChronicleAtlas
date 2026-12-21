package org.chronicleatlas.speech.bench

import java.io.File
import java.nio.ByteBuffer
import java.nio.ByteOrder
import org.chronicleatlas.speech.*

private const val TOKEN = "synthetic-epoch"

private fun verified(update: EpochUpdate): EpochUpdate.Accepted =
    update as? EpochUpdate.Accepted ?: error("Experimental native review rejected")

/** Test oracle for a future per-epoch session linker. Never creates an identity. */
private class IdentityAudit(private val epoch: String) {
    private var previous: SealedFile? = null
    private var accepted = mapOf<Int, Int>()

    fun coherent(activity: FileActivity, fresh: Map<Int, Int>): Boolean {
        if (activity.epoch != epoch || previous?.let { !activity.file.continues(it) } == true)
            return false
        val eligible = activity.spans.mapNotNull { it.suggestedSlot }.toSet()
        if (fresh.any { (slot, voice) ->
                slot !in 0..7 || slot !in eligible || voice !in 0..31 ||
                    (slot in accepted && accepted[slot] != voice)
            }) return false
        val proposed = accepted + fresh
        if (proposed.values.distinct().size != proposed.size) return false
        accepted = proposed
        previous = activity.file
        return true
    }
}

private fun identityCheck() {
    val a = FileActivity("first", SealedFile(0, 3000, 1000), listOf(
        ActivitySpan(0, 1400, listOf(0), false), ActivitySpan(1400, 2800, listOf(1), false),
        ActivitySpan(2800, 3000, listOf(2), true)))
    val b = a.copy(file = SealedFile(3000, 3000, 4000))
    val audit = IdentityAudit(a.epoch)
    check(audit.coherent(a, mapOf(0 to 4)))
    check(!audit.coherent(b, mapOf(0 to 5))) // same slot switched IDs
    check(!audit.coherent(b, mapOf(1 to 4))) // a different slot reused the first ID
    check(!audit.coherent(b, mapOf(2 to 6))) // only risky activity
    check(!audit.coherent(b.copy(epoch = "second"), mapOf(1 to 5)))
    check(audit.coherent(b, mapOf(0 to 4, 1 to 5))) // invalid proposals were atomic
    check(!audit.coherent(b, emptyMap())) // duplicate reply
    check(IdentityAudit("second").coherent(b.copy(epoch = "second"), mapOf(1 to 4)))
    println("IDENTITY_OK drift_rejected=true reuse_rejected=true stale_reply_rejected=true")
}

private fun resetCheck(path: String) {
    val first = SealedFile(0, 2_000, 5_000)
    val continued = SealedFile(2_000, 2_000, 7_001)
    val afterPause = SealedFile(2_000, 2_000, 12_000)
    check(continued.continues(first) && !afterPause.continues(first))
    check(!continued.copy(offset = 2_004).continues(first))
    val quiet = FloatArray(32_000)
    EpochReviewer(path, TOKEN).use { worker ->
        check(verified(worker.submit(TOKEN, first, quiet)).pending == first)
        val prior = verified(worker.submit(TOKEN, afterPause, quiet))
        check(prior.pending == afterPause && prior.ready.single().file == first)
        val tail = verified(worker.flush(TOKEN)).ready.single()
        check(tail.file == afterPause && tail.epoch != prior.ready.single().epoch)
        check(tail.spans.isEmpty() && prior.ready.single().spans.isEmpty())
        check(verified(worker.flush(TOKEN)).ready.isEmpty())
        check(worker.flush("unrelated") is EpochUpdate.Rejected)
        check(worker.submit(TOKEN, first, quiet) is EpochUpdate.Rejected)
    }
    EpochReviewer(path, TOKEN).use { worker ->
        check(worker.submit(TOKEN, first, FloatArray(42)) is EpochUpdate.Rejected)
    }
}

private fun equivalent(files: List<FileActivity>, lengths: List<Int>, reference: WindowReview.Ready) {
    var position = 0
    for ((index, item) in files.withIndex()) {
        val end = position + lengths[index]
        val expected = reference.spans.mapNotNull { row ->
            val start = maxOf(position.toLong(), row.startMs*16)
            val stop = minOf(end.toLong(), row.endMs*16)
            val first = (start-position)/16
            val last = minOf(item.file.duration, (stop-position)/16)
            if (start >= stop || first >= last) null else row.copy(startMs = first, endMs = last)
        }
        check(item.spans == expected) { "Published file changed on final replay" }
        check(item.spans.isNotEmpty())
        position = end
    }
}

/** Generated speech only. Compare emitted timelines to one independent full replay. */
fun main(args: Array<String>) {
    check(args.size == 2)
    identityCheck()
    val path = args[0]
    resetCheck(path)
    val seed = FloatArray(12*16_000)
    ByteBuffer.wrap(File(args[1]).readBytes()).order(ByteOrder.LITTLE_ENDIAN).asFloatBuffer().get(seed)
    val packetCounts = listOf(234, 352, 704)
    val lengths = packetCounts.map { it*1024*2/3 }
    val replay = FloatArray(lengths.sum()) { seed[it % seed.size] }
    val released = mutableListOf<FileActivity>()
    val files = mutableListOf<SealedFile>()
    val begin = System.nanoTime()
    val peak = EpochReviewer(path, TOKEN).use { worker ->
        var packets = 0
        var samples = 0
        for ((index, n) in packetCounts.withIndex()) {
            val offset = packets*1024L*1000/24000
            packets += n
            val duration = packets*1024L*1000/24000-offset
            val file = SealedFile(offset, duration, 1_000_000L+offset)
            files.add(file)
            val pcm = replay.copyOfRange(samples, samples+lengths[index])
            samples += pcm.size
            val update = verified(worker.submit(TOKEN, file, pcm))
            pcm.fill(0f)
            check(update.pending == file)
            if (index == 0) check(update.ready.isEmpty())
            else check(update.ready.single().file == files[index-1])
            released.addAll(update.ready)
        }
        val tail = verified(worker.flush(TOKEN))
        check(tail.pending == null && tail.ready.single().file == files.last())
        released.addAll(tail.ready)
        check(released.map { it.file } == files && released.map { it.epoch }.distinct().size == 1)
        check(worker.peakScoreBytes in 1..((EpochReviewer.CAP_MS/10+10)*8*4))
        worker.peakScoreBytes
    }
    val elapsedMs = (System.nanoTime()-begin)/1_000_000
    val reference = reviewWindow(path, replay, 0) as WindowReview.Ready
    equivalent(released, lengths, reference)
    println("EPOCH_OK files=${released.size} samples=${replay.size} pending_max=1 " +
        "score_payload_peak_bytes=$peak grouped_ms=$elapsedMs changed_after_release=0 " +
        "wall_gap_reset=true owner_mismatch_rejected=true")
}
