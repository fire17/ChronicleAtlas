package org.chronicleatlas.app

import android.content.Context
import android.util.AtomicFile
import android.system.Os
import android.system.OsConstants
import org.json.JSONArray
import org.json.JSONObject
import java.io.File
import java.io.FileOutputStream
import java.util.UUID

// File data and its directory entry have separate durability requirements.
// Some Android filesystems do not support fsync on directories.
private fun File.syncDirectory() {
    runCatching {
        val fd = Os.open(path, OsConstants.O_RDONLY, 0)
        try { Os.fsync(fd) } finally { Os.close(fd) }
    }
}

internal object Archive {
    private val changes = SessionChanges()
    private const val DAY = 86_400_000L
    private val validId = Regex("[a-f0-9]{8}-[a-f0-9]{4}-[a-f0-9]{4}-[a-f0-9]{4}-[a-f0-9]{12}")
    private fun root(context: Context) = File(context.filesDir, "recordings")
    fun dir(context: Context, id: String): File {
        require(validId.matches(id))
        return File(root(context), id)
    }
    private const val STAGE = ".restore-"
    fun staging(context: Context, token: String): File {
        require(validId.matches(token))
        return File(root(context), STAGE + token)
    }

    // Called once per process before accepting imports. Temporary data never enters the library.
    fun clearInterruptedImports(context: Context): Boolean {
        var found = false
        root(context).listFiles().orEmpty().forEach { folder ->
            if (folder.name.startsWith(STAGE) && validId.matches(folder.name.removePrefix(STAGE))) {
                found = true
                folder.deleteRecursively()
            }
        }
        return found
    }

    fun duplicate(context: Context, sourceId: String): Boolean {
        if (dir(context, sourceId).exists() || File(root(context), ".$sourceId.deleting").exists()) return true
        return root(context).listFiles().orEmpty().any { folder ->
            validId.matches(folder.name) && File(folder, ".imported").isFile &&
                (read(folder)?.optString("sourceSessionId") == sourceId ||
                    runCatching { File(folder, ".imported").readText() == sourceId }.getOrDefault(false))
        }
    }

    fun publish(context: Context, token: String, id: String) {
        val destination = dir(context,id)
        ensureRestore(!destination.exists(), "duplicate")
        ensureRestore(staging(context,token).renameTo(destination), "storage")
        changes.mark(id)
    }

    fun syncAfterImport(context: Context) = root(context).syncDirectory()

    fun segments(context: Context, id: String): List<Segment> = Segment.read(dir(context, id))
    fun days(context: Context) = context.getSharedPreferences("archive", 0).getInt("days", 0)
    fun profile(context: Context): RecordingProfile {
        val prefs = context.getSharedPreferences("archive", 0)
        return RecordingProfile.restored(prefs.getInt("segmentSeconds", 30), prefs.getInt("bitrateKbps", 48),
            prefs.getBoolean("quietCuts",false))
    }

    fun setDays(context: Context, days: Int) = configure(context, JSONObject().put("retentionDays", days))

    @Synchronized
    fun configure(context: Context, request: JSONObject) {
        fun number(key: String, fallback: Int): Int {
            if (!request.has(key)) return fallback
            val value = request.get(key)
            require(value is Number && value.toDouble() == value.toInt().toDouble())
            return value.toInt()
        }
        require(request.has("retentionDays") || request.has("segmentSeconds") ||
            request.has("bitrateKbps") || request.has("quietCuts"))
        val retention = number("retentionDays", days(context))
        require(retention in setOf(0, 1, 7, 30, 90))
        val old = profile(context)
        val next = RecordingProfile(number("segmentSeconds", old.segmentSeconds),
            number("bitrateKbps", old.bitrateKbps),
            if (request.has("quietCuts")) request.get("quietCuts") as Boolean else old.quietCuts)
        check(context.getSharedPreferences("archive", 0).edit()
            .putInt("days", retention)
            .putInt("segmentSeconds", next.segmentSeconds)
            .putInt("bitrateKbps", next.bitrateKbps).putBoolean("quietCuts",next.quietCuts).commit())
    }

    private fun meta(folder: File) = AtomicFile(File(folder, "session.json"))

    // Expiry can remove thousands of files. Never hold the capture writer behind that work.
    private val metadata = Any()

    fun write(folder: File, json: JSONObject) = synchronized(metadata) {
        val atomic = meta(folder)
        val stream = atomic.startWrite()
        try {
            stream.write(json.toString().toByteArray())
            atomic.finishWrite(stream)
            if (validId.matches(folder.name)) changes.mark(folder.name)
            folder.syncDirectory()
        } catch (e: Exception) {
            atomic.failWrite(stream)
            throw e
        }
    }

    fun read(folder: File): JSONObject? = synchronized(metadata) {
        runCatching {
            JSONObject(meta(folder).readFully().toString(Charsets.UTF_8)).put("id", folder.name)
        }.getOrNull()
    }

    @Synchronized
    fun new(context: Context): JSONObject {
        val id = UUID.randomUUID().toString()
        val folder = dir(context, id)
        check(folder.mkdirs())
        root(context).syncDirectory()
        val settings = profile(context)
        val json = JSONObject().put("id", id).put("startedAt", System.currentTimeMillis())
            .put("segmentSeconds", settings.segmentSeconds).put("bitrateKbps", settings.bitrateKbps)
            .put("quietCuts",settings.quietCuts)
            .put("durationMs", 0L).put("segments", 0).put("retentionDays", days(context))
            .put("bytes", 0L).put("status", "recording").put("recovered", false)
            .put("sealedDigests", 0).put("routeChanges", 0).put("signalWarnings", 0)
        AudioBackup.scope(context)?.let { json.put("backupScope", it) }
        AnalysisGrant.active(context)?.let { AnalysisGrant.save(json,AnalysisDelivery.Pending(it,0)) }
        write(folder, json)
        Capture.id = id
        return json
    }

    private fun present(row: JSONObject): JSONObject {
        AnalysisGrant.save(row,null) // Internal delivery state must never cross the WebView bridge.
        if (row.getString("id") == Capture.id) row.put("status", Capture.status)
        if (row.optString("origin") != "timeline") {
            if (!row.has("segmentSeconds")) row.put("segmentSeconds", 30)
            if (!row.has("bitrateKbps")) row.put("bitrateKbps", 48)
            if (!row.has("quietCuts")) row.put("quietCuts",false)
        }
        return row
    }

    /** Reads only small metadata, even for multi-day sessions. */
    fun list(context: Context): JSONArray {
        val sessions = root(context).listFiles().orEmpty().asSequence()
            .filter { validId.matches(it.name) }
            .mapNotNull { read(it) }.sortedByDescending { it.optLong("startedAt") }
        return JSONArray().apply { for (row in sessions) put(present(row)) }
    }

    /** Legacy requests still return the complete list. Incremental polls touch only changed IDs. */
    fun catalog(context: Context, request: JSONObject): JSONObject {
        val plan = changes.plan(request.opt("since") as? String,request.opt("refresh") == true,
            Capture.id,Capture.status)
        val result = JSONObject().put("ok",true).put("revision",plan.revision)
        val ids = plan.ids ?: return result.put("sessions",list(context))
        if (ids.isEmpty()) return result.put("unchanged",true)
        val updated = JSONArray()
        val removed = JSONArray()
        for (id in ids) {
            val row = read(dir(context,id))
            if (row == null) removed.put(id) else updated.put(present(row))
        }
        return result.put("changes",updated).put("removed",removed)
    }

    /** Called on the ledger executor. Imported audio requires an explicit per-session request. */
    fun pendingAnalysis(context: Context, grant: String, legacySince: Long?): Sequence<Pair<String,Long>> =
        root(context).listFiles().orEmpty().asSequence().mapNotNull { folder ->
            val id = folder.name
            if (!validId.matches(id) || id == Capture.id || File(folder,".imported").exists()) return@mapNotNull null
            val row = read(folder) ?: return@mapNotNull null
            if (expired(row)) return@mapNotNull null
            val from = AnalysisGrant.pending(row,grant,legacySince) ?: return@mapNotNull null
            id to from
        }

    /** Never race deletion, recreate a removed folder or clear a newer pending interval. */
    @Synchronized
    fun delivered(context: Context, id: String, grant: String, from: Long) {
        // Cleanup is optional. Defer the extra metadata sync if a recording has started.
        if (Capture.id != null) return
        val folder = dir(context,id)
        val row = read(folder) ?: return
        if (AnalysisGrant.pending(row,grant,null) != from || AnalysisGrant.active(context) != grant) return
        AnalysisGrant.save(row,null)
        write(folder,row)
    }

    fun dropEmpty(context: Context, id: String) {
        check(dir(context,id).deleteRecursively())
        changes.mark(id)
    }

    // Hide the session before purging. If a crash interrupts the purge, the next startup retries.
    @Synchronized
    fun delete(context: Context, id: String) {
        val source = dir(context, id)
        check(id != Capture.id && source.isDirectory)
        val trash = File(root(context), ".$id.deleting")
        BackupGate.exclusive {
            check(source.renameTo(trash))
            changes.mark(id)
            BackupGate.cancel(id)
        }
        root(context).syncDirectory()
        finishDelete(context, id, trash)
    }

    private fun finishDelete(context: Context, id: String, trash: File) {
        runCatching { AudioBackup.forget(context, id) }
            .onFailure { Capture.error("Could not clear the backup index for a removed recording") }
        Integration.onDelete(context, id)
        check(trash.deleteRecursively())
    }

    fun expired(record: JSONObject, now: Long = System.currentTimeMillis()): Boolean {
        val retention = record.optInt("retentionDays")
        val start = if (record.optString("origin") == "timeline") record.optLong("importedAt")
            else record.optLong("startedAt")
        return retention in 1..90 && start > 0 && now >= start + retention * DAY
    }

    /** Run before starting capture in a new process, then periodically to enforce audio expiry. */
    @Synchronized
    fun maintain(context: Context) {
        root(context).listFiles().orEmpty().forEach { folder ->
            val id = folder.name
            if (id == Capture.id) return@forEach
            runCatching {
                if (id.startsWith(".") && id.endsWith(".deleting")) {
                    val old = id.removePrefix(".").removeSuffix(".deleting")
                    if (validId.matches(old)) finishDelete(context, old, folder)
                    return@runCatching
                }
                if (!validId.matches(id) || !folder.isDirectory) return@runCatching
                val record = read(folder) ?: JSONObject().put("id", id)
                // Even with damaged metadata an imported session must never enter the live pipeline.
                val imported = File(folder, ".imported")
                if (imported.isFile && record.optString("origin") != "timeline") {
                    val source = runCatching { imported.readText() }.getOrNull()
                    if (source != null && validId.matches(source)) record.put("sourceSessionId",source)
                    record.put("origin","timeline").put("importedAt",imported.lastModified())
                        .put("sourceType",if (File(folder,".from-folder").exists()) "folder" else "zip")
                        .put("recovered",false).put("needsInspection",true)
                    write(folder,record)
                }
                val restored = record.optString("origin") == "timeline"
                val started = record.optLong("startedAt")
                if (expired(record)) {
                    delete(context, id)
                    return@runCatching
                }
                if (record.optString("status") in setOf("completed", "interrupted")) return@runCatching
                // A crash can happen just before or just after a rename. Both cases are recoverable.
                if (!record.has("stopReason")) record.put("stopReason", "process_loss")
                record.put("status", "interrupted").put("recovered", !restored)
                val chunks = runCatching {
                    folder.listFiles().orEmpty().filter { it.extension == "part" }
                        .forEach { AudioIntegrity.recover(it) }
                    Segment.read(folder)
                }.getOrElse {
                    // Keep all existing source files. A full audit can identify the damaged region.
                    write(folder, record.put("needsInspection", true))
                    return@runCatching
                }
                if (chunks.isEmpty()) {
                    if (folder.listFiles().orEmpty().isNotEmpty()) {
                        write(folder, record.put("needsInspection", true))
                    }
                    return@runCatching
                }
                val tail = chunks.last()
                if (started <= 0) record.put("startedAt", chunks.first().startedAt)
                record.put("segments", chunks.size).put("durationMs", tail.offsetMs + tail.durationMs)
                    .put("bytes", chunks.sumOf { it.file.length() })
                    .put("endedAt", tail.startedAt + tail.durationMs)
                    .put("status", "interrupted").put("recovered", !restored)
                write(folder, record)
                if (restored) return@runCatching
                // Only a still-current, original recording permission can schedule recovered audio.
                runCatching { Integration.recover(context,record) }
            }.onFailure { Capture.error(context.getString(R.string.interrupted)) }
        }
    }
}

/** Single writer. Progress is measured in encoded frames rather than wall clock ticks. */
internal class Journal(private val context: Context, private val json: JSONObject) {
    val id: String = json.getString("id")
    val input = InputSignal()
    val profile = RecordingProfile.restored(json.optInt("segmentSeconds"), json.optInt("bitrateKbps"),
        json.opt("quietCuts") == true)
    private val folder = Archive.dir(context, id)
    private val digest = AudioIntegrity.digest()
    private var runGrant = AnalysisGrant.active(context)
    private val delivery = AnalysisDelivery(runGrant)
    private var stream: FileOutputStream? = null
    private lateinit var partial: File
    private var start = 0L
    private var wall = 0L
    var frames = 0L
        private set

    /** Never authorize buffered audio by a permission granted after this encoder started. */
    fun beginRun(): String? {
        check(stream == null)
        runGrant = AnalysisGrant.active(context)
        return runGrant
    }

    private fun permitted() = runGrant?.takeIf { it == AnalysisGrant.active(context) }

    fun append(frame: ByteArray, length: Int, epochMs: Long, quietBoundary: Boolean = false) {
        if (stream == null) {
            start = frames
            delivery.open(permitted())
            wall = epochMs
            val name = start.toString().padStart(16, '0') + "_$wall.part"
            partial = File(folder, name)
            check(partial.createNewFile())
            folder.syncDirectory()
            stream = FileOutputStream(partial)
        }
        stream!!.write(frame, 0, length)
        digest.update(frame, 0, length)
        frames++
        Capture.elapsedMs = Adts.ms(frames)
        if (frames - start >= profile.segmentFrames || (profile.quietCuts && quietBoundary)) seal()
        else if ((frames - start) % Adts.SYNC_FRAMES == 0L) {
            stream!!.fd.sync()
            Capture.savedMs = Adts.ms(frames)
            if (InputFactory.freeSpace(folder) < Capture.RESERVE_BYTES) throw LowStorage()
        }
    }

    fun seal() {
        val output = stream ?: return
        stream = null
        output.use { it.fd.sync() }
        val file = File(folder, partial.nameWithoutExtension + ".aac")
        check(partial.renameTo(file))
        Capture.savedMs = Adts.ms(frames)
        AudioIntegrity.remember(folder, start, digest.digest())
        json.put("sealedDigests", json.getInt("segments") + 1)
        json.put("bytes", json.getLong("bytes") + file.length())
            .put("segments", json.getInt("segments") + 1).put("durationMs", Capture.savedMs)
            .put("endedAt", wall + Adts.ms(frames) - Adts.ms(start))
        input.snapshot(checkpointOnly=true)?.let { json.put("inputSignal",it) }
        val grant = permitted()
        val ticket = delivery.seal(grant,start,frames)
        AnalysisGrant.save(json,delivery.pending(grant))
        Archive.write(folder, json)
        runCatching { AudioBackup.onSeal(context, json, file, start) }
            .onFailure { Capture.error("Audio saved. Retry folder backup in settings.") }
        if (ticket != null) runCatching {
            Integration.onSegment(context, Chunk(id,file,Adts.ms(start),Adts.ms(frames)-Adts.ms(start),wall), ticket)
        }.onFailure { Capture.error("Could not queue audio analysis") }
        Capture.changed()
    }

    fun finish() {
        seal()
        if (frames > 0L) {
            input.snapshot(checkpointOnly=false)?.let { json.put("inputSignal",it) }
            AnalysisGrant.save(json,delivery.pending(permitted(),frames))
            Archive.write(folder, json.put("status", "completed").put("stopReason", "completed"))
            runCatching { AudioBackup.onComplete(context,json) }
                .onFailure { Capture.error("Audio saved. Retry folder backup in settings.") }
        } else Archive.dropEmpty(context,id)
    }

    fun routeChanged() {
        json.put("routeChanges", json.optInt("routeChanges") + 1)
    }

    fun warning() {
        json.put("signalWarnings", json.optInt("signalWarnings") + 1)
    }

    fun abandon(reason: String) {
        // Never promote a torn frame on I/O failure. Recovery validates the valid prefix.
        runCatching { stream?.close() }
        stream = null
        runCatching {
            input.snapshot(checkpointOnly=true)?.let { json.put("inputSignal",it) }
            Archive.write(folder, json.put("stopReason", reason))
        }
    }
}

internal class LowStorage : Exception()
