package org.chronicleatlas.app

import org.json.JSONObject
import java.io.DataInputStream
import java.io.File

/**
 * The clean-stop receipt binds an ordered set of checksums and time anchors. It is deliberately
 * independent of provider-renamed filenames. This checks internal consistency, not authorship.
 */
internal class BackupEnd(private val session: String) {
    companion object {
        const val NAME = "session.complete.txt"
        val filename = Regex("""session\.complete(?: \([0-9]{1,6}\))?\.txt""")
        private const val HEX = "0123456789abcdef"

        private fun hex(bytes: ByteArray): String = buildString(bytes.size*2) {
            for (b in bytes) {
                append(HEX[(b.toInt() shr 4) and 15])
                append(HEX[b.toInt() and 15])
            }
        }

        /** Once per completed session on the backup worker. Never read audio on the live writer. */
        fun fromArchive(folder: File, row: JSONObject, checkActive: () -> Unit): ByteArray {
            val entries = Segment.entries(folder)
            val expected = row.getInt("segments")
            val book = File(folder,"audio.sha256")
            val end = BackupEnd(row.getString("id"))
            val frames = Adts.frameAt(row.getLong("durationMs"))
            check(entries.size == expected && expected > 0 && book.length() == 40L*expected)
            DataInputStream(book.inputStream().buffered()).use { input ->
                val sha = ByteArray(32)
                for ((i,entry) in entries.withIndex()) {
                    if (i%64 == 0) checkActive()
                    check(input.readLong() == entry.startFrame)
                    input.readFully(sha)
                    val next = entries.getOrNull(i+1)?.startFrame ?: frames
                    val count = next-entry.startFrame
                    val length = entry.file.length()
                    check(count in 1L..Adts.SEGMENT_FRAMES.toLong() && length in count*8..count*8191)
                    end.append(RestorePiece(entry.startFrame,count,entry.startedAt,length.toInt()),hex(sha))
                }
                check(input.read() == -1)
            }
            check(row.getLong("bytes") == end.bytes && row.getLong("durationMs") == Adts.ms(end.frames))
            return end.encode()
        }
    }

    private val hash = AudioIntegrity.digest()
    private var count = 0
    private var frames = 0L
    private var bytes = 0L

    fun append(piece: RestorePiece, sha256: String) {
        check(piece.start == frames)
        val line = "${piece.start}\t${piece.frames}\t${piece.wall}\t${piece.bytes}\t$sha256\n"
        hash.update(line.toByteArray(Charsets.US_ASCII))
        count++
        frames += piece.frames
        bytes += piece.bytes
    }

    fun encode(): ByteArray {
        check(count > 0)
        return ("chronicle.backup.end.v1\n$session\n$count\n$frames\n" +
            "${Adts.ms(frames)}\n$bytes\n${hex(hash.digest())}\n").toByteArray(Charsets.US_ASCII)
    }
}
