package org.chronicleatlas.app

import android.content.Context
import org.json.JSONObject
import java.io.DataInputStream
import java.io.DataOutputStream
import java.io.File
import java.io.FileOutputStream
import java.security.MessageDigest

/**
 * A checksum detects accidental changes relative to the app's own index. It does not authenticate
 * voices, prove completeness before encoding, or establish who created an archive.
 */
internal object AudioIntegrity {
    private const val INDEX = "audio.sha256"
    private const val HASH_BYTES = 32
    private const val RECORD_BYTES = 8 + HASH_BYTES

    fun digest(): MessageDigest = MessageDigest.getInstance("SHA-256")

    fun remember(folder: File, startFrame: Long, hash: ByteArray) {
        require(hash.size == HASH_BYTES)
        FileOutputStream(File(folder, INDEX), true).use { file ->
            val out = DataOutputStream(file)
            out.writeLong(startFrame)
            out.write(hash)
            out.flush()
            file.fd.sync()
        }
    }

    /** Never destroy the source tail. A torn stream gets a separate playable prefix. */
    fun recover(partial: File) {
        val folder = checkNotNull(partial.parentFile)
        val base = partial.nameWithoutExtension
        val target = File(folder, "$base.aac")
        val scan = Adts.inspect(partial)
        if (scan.frames > 0 && scan.bytes.toLong() == partial.length() && !target.exists()) {
            check(partial.renameTo(target))
            return
        }
        if (scan.frames > 0 && !target.exists()) {
            val temp = File(folder, "$base.recovering")
            FileOutputStream(temp).use {
                it.write(partial.readBytes(), 0, scan.bytes)
                it.fd.sync()
            }
            check(temp.renameTo(target))
        }
        val fragment = File(folder, "$base.fragment")
        check(!fragment.exists() && partial.renameTo(fragment))
    }

    fun audit(ctx: Context, id: String): JSONObject {
        val folder = Archive.dir(ctx, id)
        check(folder.isDirectory && Capture.id != id)
        val stored = checkNotNull(Archive.read(folder))
        val entries = Segment.entries(folder)
        val files = checkNotNull(folder.listFiles())
        val fragments = files.count { it.extension == "fragment" || it.extension == "part" }
        var corrupt = files.count { it.extension == "aac" } - entries.size
        var gaps = 0
        var checked = 0
        var totalBytes = 0L
        var frameTotal = 0L
        var expectedFrame = 0L
        val digest = digest()
        val book = File(folder, INDEX)
        val required = stored.optInt("sealedDigests", 0)
        val records = book.length() / RECORD_BYTES
        val index = if (book.isFile) DataInputStream(book.inputStream().buffered()) else null
        try {
            entries.forEachIndexed { i, segment ->
                if (segment.startFrame != expectedFrame) gaps++
                val size = segment.file.length()
                totalBytes += size
                val bytes = if (size in 1L..(8191L * Adts.SEGMENT_FRAMES)) segment.file.readBytes()
                    else byteArrayOf()
                val scan = Adts.scan(bytes)
                var failed = scan.frames !in 1L..Adts.SEGMENT_FRAMES.toLong() || scan.bytes.toLong() != size
                if (index != null && i.toLong() < records) {
                    val expectedOffset = index.readLong()
                    val expectedHash = ByteArray(HASH_BYTES)
                    index.readFully(expectedHash)
                    if (expectedOffset != segment.startFrame || !digest.digest(bytes).contentEquals(expectedHash))
                        failed = true
                    checked++
                } else if (i < required) failed = true
                if (failed) corrupt++
                expectedFrame = segment.startFrame + scan.frames
                frameTotal += scan.frames
            }
        } finally { index?.close() }
        val totalMs = Adts.ms(frameTotal)
        val mismatch = totalMs != stored.optLong("durationMs") || totalBytes != stored.optLong("bytes") ||
            entries.size != stored.optInt("segments") || records > entries.size || required > records ||
            (book.length() % RECORD_BYTES != 0L && !stored.optBoolean("recovered"))
        val state = when {
            entries.isEmpty() || mismatch || gaps > 0 || corrupt > 0 -> "damaged"
            fragments > 0 || book.length() % RECORD_BYTES != 0L -> "partial"
            checked == entries.size -> "verified"
            else -> "structure_only"
        }
        check(folder.isDirectory)
        return JSONObject().put("state", state).put("segments", entries.size)
            .put("checkedDigests", checked).put("bytes", totalBytes).put("durationMs", totalMs)
            .put("gaps", gaps).put("corruptSegments", corrupt).put("metadataMismatch", mismatch)
            .put("preservedFragments", fragments).put("routeChanges", stored.optInt("routeChanges"))
            .put("signalWarnings", stored.optInt("signalWarnings"))
            .apply { stored.optJSONObject("inputSignal")?.let { put("inputSignal",it) } }
            .put("stopReason", stored.optString("stopReason",
                if (stored.optBoolean("recovered")) "process_loss" else "completed"))
    }
}
