package org.chronicleatlas.app

import android.util.JsonReader
import android.util.JsonToken
import java.io.IOException
import java.io.InputStream
import java.nio.ByteBuffer
import java.nio.ByteOrder
import java.util.UUID
import java.util.zip.CRC32
import java.util.zip.ZipEntry
import java.util.zip.ZipInputStream

internal class RestoreIssue(val code: String) : IOException()
internal fun ensureRestore(value: Boolean, code: String = "format") {
    if (!value) throw RestoreIssue(code)
}

internal data class RestorePreview(
    val sourceSessionId: String, val bytes: Long, val segments: Int,
    val startedAt: Long, val endedAt: Long, val durationMs: Long,
    val manifestDigest: String, val audioCrc: Long, val sourceType: String = "zip",
    val unreferencedAudio: Int = 0, val duplicateReceipts: Int = 0, val hasEndReceipt: Boolean = false,
    val partialReceiptRetries: Int = 0
) {
    // Estimate file allocation, directory entries, checksums and metadata, plus the capture reserve.
    val requiredBytes get() = bytes + segments * 8192L + 65_536 + Capture.RESERVE_BYTES
}
internal data class RestorePiece(val start: Long, val frames: Long, val wall: Long, val bytes: Int)

/**
 * The supported ZIP contains the v1 manifest followed by STORED AAC. Names inside the source
 * never become local paths. Only a validated frame number and wall-clock value name an output.
 */
internal object TimelineReader {
    private const val MAX_MANIFEST = 32L * 1024 * 1024
    private const val MAX_SEGMENTS = 200_000
    private val keys = listOf("startFrame","frames","offsetMs","durationMs","startedAt","byteOffset","bytes")

    fun preview(input: InputStream, check: () -> Unit = {}): RestorePreview =
        read(input,null,check) { _,_ -> }

    fun extract(input: InputStream, preview: RestorePreview, check: () -> Unit,
                emit: (RestorePiece,ByteArray) -> Unit) {
        read(input,preview,check,emit)
    }

    private fun read(input: InputStream, expected: RestorePreview?, check: () -> Unit,
                     emit: (RestorePiece,ByteArray) -> Unit): RestorePreview {
        val raw = ArchiveStream(input,MAX_MANIFEST+262_144,check)
        ZipInputStream(raw).use { zip ->
            val index = zip.nextEntry ?: throw RestoreIssue("format")
            ensureRestore(index.name == "timeline.json" && index.size <= MAX_MANIFEST &&
                (index.method == ZipEntry.STORED || index.method == ZipEntry.DEFLATED))
            val manifest = ManifestStream(zip)
            val parts = if (expected == null) null else ArrayList<RestorePiece>()
            val summary = parse(manifest,parts)
            zip.closeEntry()
            ensureRestore(index.size == manifest.count && index.crc == manifest.crc.value)
            val media = zip.nextEntry ?: throw RestoreIssue("format")
            ensureRestore(media.name == "recording.aac" && media.method == ZipEntry.STORED &&
                media.size == summary.bytes && media.compressedSize == summary.bytes && media.crc >= 0)
            val plan = summary.copy(audioCrc=media.crc)
            if (expected == null) return plan
            ensureRestore(expected == plan,"changed")
            raw.maxBytes += summary.bytes
            val crc = CRC32()
            for (piece in checkNotNull(parts)) {
                check()
                val bytes = ByteArray(piece.bytes)
                var cursor = 0
                while (cursor < bytes.size) {
                    val n = zip.read(bytes,cursor,bytes.size-cursor)
                    ensureRestore(n > 0)
                    cursor += n
                }
                val scan = Adts.scan(bytes)
                ensureRestore(scan.frames == piece.frames && scan.bytes == piece.bytes)
                crc.update(bytes)
                emit(piece,bytes)
            }
            ensureRestore(crc.value == media.crc && zip.read() == -1)
            zip.closeEntry()
            ensureRestore(zip.nextEntry == null)
            raw.verifyDirectory(index,media)
            return plan
        }
    }

    fun number(reader: JsonReader): Long {
        ensureRestore(reader.peek() == JsonToken.NUMBER)
        val value = reader.nextString()
        ensureRestore(value.length in 1..18 && value.all { it in '0'..'9' })
        return value.toLong()
    }

    fun string(reader: JsonReader): String {
        ensureRestore(reader.peek() == JsonToken.STRING)
        return reader.nextString()
    }

    private fun parse(stream: ManifestStream, parts: MutableList<RestorePiece>?): RestorePreview {
        val reader = JsonReader(stream.reader(Charsets.UTF_8))
        val required = mutableSetOf("schema","audio","sessionId","sampleRate","samplesPerFrame",
            "durationMs","bytes","segments")
        var id = ""
        var size = 0L
        var duration = 0L
        var start = 0L
        var end = 0L
        var total = 0L
        var count = 0
        var frames = 0L
        reader.beginObject()
        while (reader.hasNext()) {
            val key = reader.nextName()
            ensureRestore(required.remove(key))
            when (key) {
                "schema" -> ensureRestore(string(reader) == "chronicle.timeline.v1")
                "audio" -> ensureRestore(string(reader) == "recording.aac")
                "sampleRate" -> ensureRestore(number(reader) == Adts.RATE.toLong())
                "samplesPerFrame" -> ensureRestore(number(reader) == Adts.SAMPLES.toLong())
                "sessionId" -> {
                    id = string(reader)
                    ensureRestore(id.length == 36 && UUID.fromString(id).toString() == id)
                }
                "bytes" -> size = number(reader)
                "durationMs" -> duration = number(reader)
                "segments" -> {
                    reader.beginArray()
                    val values = LongArray(keys.size)
                    while (reader.hasNext()) {
                        ensureRestore(++count <= MAX_SEGMENTS)
                        values.fill(-1)
                        reader.beginObject()
                        while (reader.hasNext()) {
                            val i = keys.indexOf(reader.nextName())
                            ensureRestore(i >= 0 && values[i] < 0)
                            values[i] = number(reader)
                        }
                        reader.endObject()
                        val n = values[1]
                        val wall = values[4]
                        val length = values[6]
                        ensureRestore(values[0] == frames && values[5] == total &&
                            n in 1L..Adts.SEGMENT_FRAMES.toLong() && length in n*8..n*8191 &&
                            wall in 1L..999_999_999_999_999L && values[2] == Adts.ms(frames) &&
                            values[3] == Adts.ms(frames+n)-values[2])
                        if (count == 1) start = wall
                        end = wall+values[3]
                        parts?.add(RestorePiece(frames,n,wall,length.toInt()))
                        frames += n
                        total += length
                    }
                    reader.endArray()
                }
            }
        }
        reader.endObject()
        ensureRestore(reader.peek() == JsonToken.END_DOCUMENT && required.isEmpty() &&
            count > 0 && total == size && duration == Adts.ms(frames))
        val digest = stream.digest.digest().joinToString("") { "%02x".format(it.toInt() and 255) }
        return RestorePreview(id,size,count,start,end,duration,digest,0)
    }

    /** A malformed field must not force JsonReader to allocate a manifest-sized string. */
    private class ManifestStream(private val source: InputStream) : InputStream() {
        var count = 0L
        val digest = AudioIntegrity.digest()
        val crc = CRC32()
        private var token = 0
        private var quoted = false
        private val one = ByteArray(1)
        override fun read(): Int = if (read(one,0,1) < 0) -1 else one[0].toInt() and 255
        override fun read(b: ByteArray, off: Int, len: Int): Int {
            val n = source.read(b,off,len)
            if (n <= 0) return n
            count += n
            ensureRestore(count <= MAX_MANIFEST)
            digest.update(b,off,n)
            crc.update(b,off,n)
            for (i in off until off+n) {
                val value = b[i].toInt()
                // Version 1 contains only fixed ASCII names, a UUID and decimal integers.
                ensureRestore((value in 32..126 || value == 9 || value == 10 || value == 13) && value != 92)
                if (value == 34) quoted = !quoted
                token = if (!quoted && (value <= 32 || value == 34 || value == 44 || value == 58 ||
                        value == 91 || value == 93 || value == 123 || value == 125)) 0 else token+1
                ensureRestore(token <= 128)
            }
            return n
        }
    }
}

/** ZipInputStream alone accepts missing directory trailers. Keep a bounded rolling window to
 * require a complete two-entry central directory, even for a non-seekable content provider. */
private class ArchiveStream(
    private val source: InputStream, var maxBytes: Long, private val check: () -> Unit
) : InputStream() {
    private val tail = ByteArray(65_536)
    private val one = ByteArray(1)
    private var count = 0L
    private var cursor = 0
    override fun read(): Int = if (read(one,0,1) < 0) -1 else one[0].toInt() and 255
    override fun read(b: ByteArray, off: Int, len: Int): Int {
        check()
        val n = source.read(b,off,len)
        if (n <= 0) return n
        count += n
        ensureRestore(count <= maxBytes)
        val kept = minOf(n,tail.size)
        val first = minOf(kept,tail.size-cursor)
        val from = off+n-kept
        System.arraycopy(b,from,tail,cursor,first)
        if (first < kept) System.arraycopy(b,from+first,tail,0,kept-first)
        cursor = (cursor+kept) % tail.size
        return n
    }

    fun verifyDirectory(index: ZipEntry, media: ZipEntry) {
        val scratch = ByteArray(8192)
        val before = count
        while (read(scratch) > 0) ensureRestore(count-before <= tail.size)
        val size = minOf(count,tail.size.toLong()).toInt()
        val bytes = if (size < tail.size) tail.copyOf(size)
            else tail.copyOfRange(cursor,tail.size) + tail.copyOfRange(0,cursor)
        val data = ByteBuffer.wrap(bytes).order(ByteOrder.LITTLE_ENDIAN)
        fun short(at: Int) = data.getShort(at).toInt() and 65535
        fun word(at: Int) = data.getInt(at).toLong() and 0xffffffffL
        val eocd = size-22
        ensureRestore(eocd >= 92 && word(eocd) == 0x06054b50L && word(eocd+4) == 0L &&
            short(eocd+8) == 2 && short(eocd+10) == 2 && short(eocd+20) == 0)
        val zip64 = word(eocd-20) == 0x07064b50L
        val end = if (zip64) eocd-76 else eocd
        if (zip64) ensureRestore(word(end) == 0x06064b50L && data.getLong(end+4) == 44L &&
            data.getLong(end+24) == 2L && data.getLong(end+32) == 2L &&
            data.getLong(eocd-12) == count-size+end)
        val length = if (zip64) data.getLong(end+40) else word(eocd+12)
        val offset = if (zip64) data.getLong(end+48) else word(eocd+16)
        ensureRestore(length in 92L..end.toLong() && offset == count-size+end-length)
        var p = end-length.toInt()
        for (entry in listOf(index,media)) {
            ensureRestore(p+46 <= end && word(p) == 0x02014b50L &&
                short(p+10) == entry.method && word(p+16) == entry.crc)
            val name = short(p+28)
            val next = p+46+name+short(p+30)+short(p+32)
            ensureRestore(next <= end && name == entry.name.length &&
                String(bytes,p+46,name,Charsets.US_ASCII) == entry.name)
            var compressed = word(p+20)
            var length64 = word(p+24)
            val local = word(p+42)
            ensureRestore(if (entry === index) local == 0L
                else local in 43L..offset-entry.size-43L)
            if (compressed == 0xffffffffL || length64 == 0xffffffffL) {
                // Python's zipfile can emit ZIP64 before the 4 GiB limit.
                val extraEnd = p+46+name+short(p+30)
                var x = p+46+name
                var resolved = false
                while (x < extraEnd) {
                    ensureRestore(x+4 <= extraEnd)
                    val endField = x+4+short(x+2)
                    ensureRestore(endField <= extraEnd)
                    if (short(x) == 1) {
                        ensureRestore(!resolved)
                        var at = x+4
                        if (length64 == 0xffffffffL) {
                            ensureRestore(at+8 <= endField)
                            length64 = data.getLong(at)
                            at += 8
                        }
                        if (compressed == 0xffffffffL) {
                            ensureRestore(at+8 <= endField)
                            compressed = data.getLong(at)
                        }
                        resolved = true
                    }
                    x = endField
                }
                ensureRestore(resolved)
            }
            ensureRestore(compressed == entry.compressedSize && length64 == entry.size)
            p = next
        }
        ensureRestore(p == end)
    }
}
