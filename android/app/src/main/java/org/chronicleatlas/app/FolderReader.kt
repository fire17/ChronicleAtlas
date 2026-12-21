package org.chronicleatlas.app

import android.util.JsonReader
import java.io.ByteArrayOutputStream
import java.io.InputStream
import java.io.StringReader
import java.nio.ByteBuffer
import java.util.UUID

/** The restore side has no write capability. Names can only resolve to listed, opaque document IDs. */
internal interface RestoreFolder {
    fun children(accept: (String, String) -> Unit)
    fun <T> read(document: String, consume: (InputStream) -> T): T
}

/**
 * Require a contiguous prefix from frame zero. Without a separately trusted final duration a valid
 * last receipt cannot establish that the original capture ended there.
 */
internal object FolderReader {
    private const val MAX_RECEIPTS = 32_768
    private const val MAX_DOCUMENTS = 65_536
    private const val MAX_LABEL_CHARS = 8 * 1024 * 1024
    private const val MAX_RECEIPT = 8192
    private val sha = Regex("[0-9a-f]{64}")
    private val receiptName = Regex("""[0-9]{16}_[0-9]{1,15}\.receipt(?: \([0-9]{1,6}\))?\.json""")
    private val keys = listOf("schema","sessionId","startFrame","frames","sampleRate","samplesPerFrame",
        "startedAt","offsetMs","durationMs","audio","bytes","sha256")

    private data class Receipt(
        val session: String, val piece: RestorePiece, val name: String, val sha256: String
    )

    private fun validName(name: String) = name.length in 1..255 && name != "." && name != ".." &&
        name.none { it.code < 32 || it == '/' || it == '\\' || it == ':' }

    private fun parse(bytes: ByteArray): Receipt {
        val json = Charsets.UTF_8.newDecoder().decode(ByteBuffer.wrap(bytes)).toString()
        val reader = JsonReader(StringReader(json))
        val required = keys.toMutableSet()
        val numbers = LongArray(keys.size)
        var id = ""
        var audio = ""
        var digest = ""
        reader.beginObject()
        while (reader.hasNext()) {
            val key = reader.nextName()
            ensureRestore(required.remove(key))
            when (key) {
                "schema" -> ensureRestore(TimelineReader.string(reader) == "chronicle.backup.segment.v1")
                "sessionId" -> id = TimelineReader.string(reader)
                "audio" -> audio = TimelineReader.string(reader)
                "sha256" -> digest = TimelineReader.string(reader)
                else -> numbers[keys.indexOf(key)] = TimelineReader.number(reader)
            }
        }
        reader.endObject()
        ensureRestore(required.isEmpty() && reader.peek() == android.util.JsonToken.END_DOCUMENT)
        ensureRestore(id.length == 36 && UUID.fromString(id).toString() == id && sha.matches(digest))
        ensureRestore(validName(audio) && audio.endsWith(".aac",ignoreCase=true))
        val start = numbers[2]
        val frames = numbers[3]
        val wall = numbers[6]
        val length = numbers[10]
        ensureRestore(numbers[4] == Adts.RATE.toLong() && numbers[5] == Adts.SAMPLES.toLong())
        ensureRestore(start in 0L..MAX_RECEIPTS.toLong()*Adts.SEGMENT_FRAMES &&
            frames in 1L..Adts.SEGMENT_FRAMES.toLong() && length in frames*8..frames*8191 &&
            wall in 1L..999_999_999_999_999L && numbers[7] == Adts.ms(start) &&
            numbers[8] == Adts.ms(start+frames)-numbers[7])
        return Receipt(id,RestorePiece(start,frames,wall,length.toInt()),audio,digest)
    }

    private fun receipt(input: InputStream): ByteArray {
        val out = ByteArrayOutputStream(512)
        val scratch = ByteArray(1024)
        while (true) {
            val n = input.read(scratch)
            if (n < 0) break
            ensureRestore(n > 0 && out.size()+n <= MAX_RECEIPT)
            out.write(scratch,0,n)
        }
        return out.toByteArray()
    }

    private fun checkedAudio(input: InputStream, item: Receipt, check: () -> Unit): ByteArray {
        val bytes = ByteArray(item.piece.bytes)
        var count = 0
        while (count < bytes.size) {
            check()
            val n = input.read(bytes,count,bytes.size-count)
            ensureRestore(n > 0)
            count += n
        }
        ensureRestore(input.read() == -1)
        val data = Adts.scan(bytes)
        ensureRestore(data.frames == item.piece.frames && data.bytes == bytes.size)
        val digest = AudioIntegrity.digest().digest(bytes)
        for (i in digest.indices) {
            val value = item.sha256[2*i].digitToInt(16)*16 + item.sha256[2*i+1].digitToInt(16)
            ensureRestore((digest[i].toInt() and 255) == value)
        }
        return bytes
    }

    fun preview(folder: RestoreFolder, check: () -> Unit = {}): RestorePreview =
        read(folder,null,check) { _,_ -> }

    fun extract(folder: RestoreFolder, expected: RestorePreview, check: () -> Unit,
                emit: (RestorePiece,ByteArray) -> Unit) {
        read(folder,expected,check,emit)
    }

    private fun read(folder: RestoreFolder, expected: RestorePreview?, check: () -> Unit,
                     emit: (RestorePiece,ByteArray) -> Unit): RestorePreview {
        val documents = sortedMapOf<String,String>()
        val identifiers = HashSet<String>()
        var chars = 0
        var total = 0
        folder.children { name, id ->
            check()
            ensureRestore(++total <= MAX_DOCUMENTS && validName(name) && id.length in 1..4096)
            chars += name.length + id.length
            ensureRestore(chars <= MAX_LABEL_CHARS && identifiers.add(id))
            ensureRestore(documents.put(name,id) == null)
        }
        val collected = ArrayList<Receipt>()
        val groups = linkedMapOf<String,MutableList<String>>()
        var receiptCount = 0
        var partialRetries = 0
        val markers = mutableListOf<ByteArray>()
        val fingerprint = AudioIntegrity.digest()
        var audioFiles = 0
        for ((name,id) in documents) {
            check()
            fingerprint.update(name.toByteArray(Charsets.UTF_8))
            fingerprint.update(0.toByte())
            if (name.endsWith(".aac",ignoreCase=true)) {
                audioFiles++
                continue
            }
            if (BackupEnd.filename.matches(name)) {
                ensureRestore(markers.size < 32)
                val bytes = folder.read(id,::receipt)
                fingerprint.update(AudioIntegrity.digest().digest(bytes))
                markers.add(bytes)
                continue
            }
            if (!name.endsWith(".json",ignoreCase=true)) continue
            ensureRestore(receiptName.matches(name) && ++receiptCount <= MAX_RECEIPTS)
            val group = groups.getOrPut(name.substringBefore(".receipt")) { mutableListOf() }
            ensureRestore(group.size < 128)
            group.add(id)
        }
        for ((base,ids) in groups) {
            // Keep only a single retry group in memory. A previous short write is harmless iff
            // its exact bytes are a prefix of a valid receipt at this same frame and wall time.
            val completeBytes = mutableListOf<ByteArray>()
            val rejected = mutableListOf<ByteArray>()
            for (id in ids) {
                check()
                val raw = folder.read(id,::receipt)
                fingerprint.update(AudioIntegrity.digest().digest(raw))
                val item = try { parse(raw) } catch (_: Exception) {
                    rejected.add(raw)
                    continue
                }
                ensureRestore(item.piece.start.toString().padStart(16,'0')+"_"+item.piece.wall == base)
                ensureRestore(documents.containsKey(item.name))
                completeBytes.add(raw)
                collected.add(item)
            }
            for (prefix in rejected) {
                ensureRestore(completeBytes.any { valid ->
                    prefix.size < valid.size && prefix.indices.all { prefix[it] == valid[it] }
                })
                partialRetries++
            }
        }
        ensureRestore(collected.isNotEmpty())
        collected.sortBy { it.piece.start }
        val session = collected.first().session
        val endReceipt = BackupEnd(session)
        val referenced = HashSet<String>()
        var previous: Receipt? = null
        var frames = 0L
        var bytes = 0L
        var count = 0
        var end = 0L
        for (item in collected) {
            check()
            val piece = item.piece
            ensureRestore(item.session == session)
            val prior = previous
            if (prior != null && prior.piece.start == piece.start) {
                ensureRestore(prior.piece == piece && prior.sha256 == item.sha256)
                referenced.add(item.name)
                continue
            }
            ensureRestore(piece.start == frames && referenced.add(item.name))
            endReceipt.append(piece,item.sha256)
            frames += piece.frames
            bytes += piece.bytes
            end = piece.wall+Adts.ms(frames)-Adts.ms(piece.start)
            count++
            previous = item
        }
        val expectedEnd = endReceipt.encode()
        var complete = false
        for (marker in markers) {
            // A provider can retain a short write followed by a suffixed retry. Never let a
            // conflicting full receipt or changed timeline be mistaken for a clean stop.
            if (marker.contentEquals(expectedEnd)) complete = true
            else ensureRestore(marker.size < expectedEnd.size && marker.indices.all { marker[it] == expectedEnd[it] })
        }
        val digest = fingerprint.digest().joinToString("") { "%02x".format(it.toInt() and 255) }
        val plan = RestorePreview(session,bytes,count,collected.first().piece.wall,end,Adts.ms(frames),
            digest,0,sourceType="folder",unreferencedAudio=audioFiles-referenced.size,
            duplicateReceipts=collected.size-count,hasEndReceipt=complete,
            partialReceiptRetries=partialRetries)
        if (expected == null) return plan
        ensureRestore(expected == plan,"changed")
        var next = 0L
        for (item in collected) {
            check()
            // Retries may reference different filenames. Validate every copy before accepting it.
            val data = folder.read(documents.getValue(item.name)) { checkedAudio(it,item,check) }
            if (item.piece.start == next) {
                emit(item.piece,data)
                next += item.piece.frames
            }
        }
        ensureRestore(next == frames)
        return plan
    }
}
