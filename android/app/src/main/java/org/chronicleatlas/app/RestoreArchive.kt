package org.chronicleatlas.app

import android.content.Context
import org.json.JSONObject
import java.io.DataOutputStream
import java.io.File
import java.io.IOException
import java.io.InputStream
import java.util.UUID

/**
 * Import transaction. No segment is exposed to recording, analysis or folder backup callbacks.
 * The local UUID is always new. The original session UUID is retained solely as provenance.
 */
internal object RestoreArchive {
    fun store(
        context: Context, input: InputStream, preview: RestorePreview, token: String,
        days: Int, check: () -> Unit, progress: (Int, Long) -> Unit,
        publish: (String, () -> Unit) -> Unit
    ) {
        check()
        ensureRestore(days in setOf(0,1,7,30,90),"consent")
        ensureRestore(!Archive.duplicate(context,preview.sourceSessionId),"duplicate")
        ensureRestore(InputFactory.freeSpace(context.filesDir) >= preview.requiredBytes,"storage")
        val stage = Archive.staging(context,token)
        val id = UUID.randomUUID().toString()
        ensureRestore(!stage.exists() && stage.mkdirs(),"storage")
        try {
            val hash = AudioIntegrity.digest()
            var segments = 0
            var written = 0L
            File(stage,"audio.sha256").outputStream().use { file ->
                val index = DataOutputStream(file.buffered())
                TimelineReader.extract(input,preview,check) { piece, bytes ->
                    check()
                    ensureRestore(InputFactory.freeSpace(stage) >= Capture.RESERVE_BYTES + bytes.size + 8192L,"storage")
                    val name = piece.start.toString().padStart(16,'0') + "_" + piece.wall + ".aac"
                    val target = File(stage,name)
                    ensureRestore(target.createNewFile(),"storage")
                    try {
                        target.outputStream().use { it.write(bytes); it.fd.sync() }
                        index.writeLong(piece.start)
                        index.write(hash.digest(bytes))
                    } catch (_: IOException) {
                        throw RestoreIssue("storage")
                    }
                    written += bytes.size
                    progress(++segments,written)
                }
                index.flush()
                file.fd.sync()
            }
            check()
            ensureRestore(written == preview.bytes && segments == preview.segments)
            File(stage,".imported").outputStream().use {
                it.write(preview.sourceSessionId.toByteArray(Charsets.US_ASCII))
                it.fd.sync()
            }
            val row = JSONObject().put("id",id).put("origin","timeline")
                .put("sourceSessionId",preview.sourceSessionId).put("importedAt",System.currentTimeMillis())
                .put("retentionDays",days).put("startedAt",preview.startedAt).put("endedAt",preview.endedAt)
                .put("durationMs",preview.durationMs).put("segments",segments).put("bytes",written)
                .put("sealedDigests",segments).put("status","completed").put("recovered",false)
                .put("stopReason","completed")
            Archive.write(stage,row)
            ensureRestore(Archive.read(stage)?.optString("sourceSessionId") == preview.sourceSessionId,"storage")
            ensureRestore(!Archive.duplicate(context,preview.sourceSessionId),"duplicate")
            check()
            publish(id) { Archive.publish(context,token,id) }
        } finally {
            // An atomic rename on success leaves this exact staging path absent.
            if (stage.exists()) stage.deleteRecursively()
        }
    }
}
