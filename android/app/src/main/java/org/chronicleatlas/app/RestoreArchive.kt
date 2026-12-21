package org.chronicleatlas.app

import android.content.Context
import org.json.JSONObject
import java.io.DataOutputStream
import java.io.File
import java.io.IOException
import java.util.UUID

/**
 * Import transaction. No segment is exposed to recording, analysis or folder backup callbacks.
 * The local UUID is always new. The original session UUID is retained solely as provenance.
 */
internal object RestoreArchive {
    fun store(
        context: Context, preview: RestorePreview, token: String,
        days: Int, check: () -> Unit, extract: ((RestorePiece, ByteArray) -> Unit) -> Unit,
        progress: (Int, Long) -> Unit,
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
                extract { piece, bytes ->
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
            if (preview.sourceType == "folder")
                ensureRestore(File(stage,".from-folder").createNewFile(),"storage")
            val row = JSONObject().put("id",id).put("origin","timeline")
                .put("sourceType",preview.sourceType).put("unreferencedAudio",preview.unreferencedAudio)
                .put("duplicateReceipts",preview.duplicateReceipts)
                .put("sourceSessionId",preview.sourceSessionId).put("importedAt",System.currentTimeMillis())
                .put("retentionDays",days).put("startedAt",preview.startedAt).put("endedAt",preview.endedAt)
                .put("durationMs",preview.durationMs).put("segments",segments).put("bytes",written)
                .put("sealedDigests",segments).put("status","completed").put("recovered",false)
                .put("stopReason","completed")
            if (preview.sourceType == "folder") row.put("hasEndReceipt",preview.hasEndReceipt)
                .put("partialReceiptRetries",preview.partialReceiptRetries)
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
