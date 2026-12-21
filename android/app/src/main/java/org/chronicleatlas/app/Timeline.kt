package org.chronicleatlas.app

import android.util.JsonWriter
import java.io.OutputStream
import java.util.zip.Deflater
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
        fun audio(stream: OutputStream) {
            for (chunk in chunks) chunk.file.inputStream().use { it.copyTo(stream, 64 * 1024) }
        }
        if (!archive) {
            audio(output)
            return
        }
        ZipOutputStream(output).use { zip ->
            zip.putNextEntry(ZipEntry("timeline.json"))
            manifest(zip, id, chunks)
            zip.closeEntry()
            zip.setLevel(Deflater.NO_COMPRESSION)
            zip.putNextEntry(ZipEntry("recording.aac"))
            audio(zip)
            zip.closeEntry()
        }
    }
}
