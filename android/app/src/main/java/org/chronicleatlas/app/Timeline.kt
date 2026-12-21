package org.chronicleatlas.app

import android.util.JsonWriter
import java.io.OutputStream
import java.util.zip.CRC32
import java.util.zip.CheckedOutputStream
import java.util.zip.ZipEntry
import java.util.zip.ZipOutputStream

/** Streaming exports avoid creation of a second app-private copy of the entire recording. */
internal object Timeline {
    private fun manifest(output: OutputStream, id: String, chunks: List<Segment>) {
        val tail = chunks.last()
        val writer = JsonWriter(output.writer(Charsets.UTF_8))
        writer.beginObject()
        writer.name("schema").value("chronicle.timeline.v1")
        writer.name("sessionId").value(id)
        writer.name("audio").value("recording.aac")
        writer.name("sampleRate").value(Adts.RATE.toLong())
        writer.name("samplesPerFrame").value(Adts.SAMPLES.toLong())
        writer.name("durationMs").value(tail.offsetMs + tail.durationMs)
        writer.name("bytes").value(chunks.sumOf { it.file.length() })
        writer.name("segments").beginArray()
        var bytes = 0L
        var frames = 0L
        for (chunk in chunks) {
            check(chunk.startFrame == frames && chunk.file.isFile)
            val length = chunk.file.length()
            check(length > 0)
            writer.beginObject()
            writer.name("startFrame").value(chunk.startFrame)
            writer.name("frames").value(chunk.frames)
            writer.name("offsetMs").value(chunk.offsetMs)
            writer.name("durationMs").value(chunk.durationMs)
            writer.name("startedAt").value(chunk.startedAt)
            writer.name("byteOffset").value(bytes)
            writer.name("bytes").value(length)
            writer.endObject()
            frames += chunk.frames
            bytes += length
        }
        writer.endArray()
        writer.endObject()
        writer.flush()
    }

    fun write(output: OutputStream, id: String, chunks: List<Segment>, archive: Boolean) {
        check(chunks.isNotEmpty())
        val block = ByteArray(64 * 1024)
        fun copy(consume: (ByteArray, Int) -> Unit) {
            for (chunk in chunks) chunk.file.inputStream().use { input ->
                while (true) {
                    val count = input.read(block)
                    if (count < 0) break
                    consume(block, count)
                }
            }
        }
        if (!archive) {
            copy { bytes, n -> output.write(bytes, 0, n) }
            return
        }
        // AAC is already compressed. STORED needs the length and CRC before the first byte.
        // Read twice with one bounded buffer, without changing the platform deflater midstream.
        val mediaCrc = CRC32()
        var audioBytes = 0L
        copy { bytes, n -> mediaCrc.update(bytes, 0, n); audioBytes += n }
        val media = ZipEntry("recording.aac").apply {
            method = ZipEntry.STORED
            size = audioBytes
            compressedSize = audioBytes
            setCrc(mediaCrc.value)
        }
        ZipOutputStream(output).use { zip ->
            val index = ZipEntry("timeline.json")
            val indexCrc = CRC32()
            zip.putNextEntry(index)
            manifest(CheckedOutputStream(zip, indexCrc), id, chunks)
            zip.closeEntry()
            check(index.crc == indexCrc.value)
            zip.putNextEntry(media)
            copy { bytes, n -> zip.write(bytes, 0, n) }
            zip.closeEntry() // validates the supplied CRC and size against the emitted data
        }
    }
}
