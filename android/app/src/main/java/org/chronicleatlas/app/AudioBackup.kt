package org.chronicleatlas.app

import android.app.Activity
import android.content.Context
import android.content.Intent
import android.net.Uri
import android.os.SystemClock
import android.provider.DocumentsContract
import androidx.work.ExistingWorkPolicy
import androidx.work.OneTimeWorkRequest
import androidx.work.WorkManager
import androidx.work.Worker
import androidx.work.WorkerParameters
import org.json.JSONObject
import java.io.File
import java.util.UUID
import java.util.concurrent.Executors
import java.util.concurrent.atomic.AtomicBoolean

internal data class BackupGrant(
    val generation: String, val tree: String, val current: String?, val includeExisting: Boolean
) {
    fun includes(row: JSONObject): Boolean = row.optString("origin") != "timeline" && (includeExisting ||
        (current != null && row.optString("id") == current) || generation == row.optString("backupScope"))
}

internal object AudioBackup {
    const val PICK = 1402
    private const val WORK = "audio-backup-v1"
    private const val RIGHTS = Intent.FLAG_GRANT_READ_URI_PERMISSION or Intent.FLAG_GRANT_WRITE_URI_PERMISSION
    private val io = Executors.newSingleThreadExecutor()
    private val scanner = Executors.newSingleThreadExecutor()
    private val scheduled = AtomicBoolean()
    @Volatile private var queue: BackupQueue? = null
    @Volatile private var requested: Boolean? = null
    @Volatile private var scanning: String? = null
    @Volatile private var lastScan: String? = null
    @Volatile private var lastEvent = 0L
    @Volatile private var disabling = false

    private fun prefs(ctx: Context) = ctx.getSharedPreferences("backup-v1",Context.MODE_PRIVATE)
    fun scope(ctx: Context): String? = prefs(ctx).getString("generation",null)
    private fun grant(ctx: Context): BackupGrant? {
        val config = prefs(ctx)
        val key = config.getString("generation",null) ?: return null
        return BackupGrant(key, config.getString("tree",null) ?: return null,
            config.getString("current",null), config.getBoolean("includeExisting",false))
    }
    @Synchronized
    private fun db(ctx: Context): BackupQueue = queue ?: BackupQueue(ctx).also { queue = it }
    private fun active(ctx: Context, cfg: BackupGrant) = !disabling && scope(ctx) == cfg.generation

    private fun changed(force: Boolean = true) {
        val now = SystemClock.elapsedRealtime()
        if (force || now - lastEvent >= 500) {
            lastEvent = now
            Capture.screen.get()?.emit(JSONObject().put("type","backup"))
        }
    }

    fun status(ctx: Context): JSONObject {
        val config = grant(ctx)
        if (config == null) return JSONObject().put("ok",true)
            .put("state",if (requested == null) "off" else "choosing")
        val counts = db(ctx).summary()
        val problem = prefs(ctx).getString("problem",null)
        val state = when {
            !DocumentTree(ctx,config.tree).allowed() -> "permission_lost"
            problem == "capture_space" -> "unavailable"
            problem != null -> problem
            scanning == config.generation || counts.getLong("pending") > 0L ||
                counts.getLong("pendingCompletions") > 0L -> "copying"
            else -> "ready"
        }
        if (state == "unavailable" && problem == "capture_space") counts.put("reason",problem)
        return counts.put("ok",true).put("state",state).put("includeExisting",config.includeExisting)
    }

    @Synchronized
    fun choose(activity: MainActivity, request: JSONObject) {
        require(request.opt("consent") == true && requested == null && scope(activity) == null && !disabling)
        requested = request.opt("includeExisting") == true
        activity.runOnUiThread {
            try {
                if (activity.isDestroyed || activity.isFinishing) throw IllegalStateException()
                activity.startActivityForResult(Intent(Intent.ACTION_OPEN_DOCUMENT_TREE)
                    .addFlags(RIGHTS or Intent.FLAG_GRANT_PERSISTABLE_URI_PERMISSION or
                        Intent.FLAG_GRANT_PREFIX_URI_PERMISSION), PICK)
            } catch (_: Exception) {
                requested = null
                Capture.error("Folder picker unavailable")
                changed()
            }
        }
    }

    fun picked(ctx: Context, resultCode: Int, data: Intent?) {
        val include = requested ?: return
        val uri = data?.data
        if (resultCode != Activity.RESULT_OK || uri == null || uri.scheme != "content" ||
            !DocumentsContract.isTreeUri(uri)) {
            requested = null
            changed()
            return
        }
        io.execute {
            var acquired = false
            try {
                BackupGate.exclusive {
                    check(scope(ctx) == null && requested != null)
                    ctx.contentResolver.takePersistableUriPermission(uri, RIGHTS)
                    acquired = true
                    check(DocumentTree(ctx,uri.toString()).allowed())
                    db(ctx).clear()
                    val key = UUID.randomUUID().toString()
                    val saved = prefs(ctx).edit().clear().putString("tree",uri.toString())
                        .putString("generation",key).putString("current",Capture.id)
                        .putBoolean("includeExisting",include).commit()
                    if (!saved) {
                        prefs(ctx).edit().clear().apply()
                        error("Backup preference write failed")
                    }
                }
                onStartup(ctx)
            } catch (_: Exception) {
                if (acquired && scope(ctx) == null) release(ctx, uri)
                Capture.error("Could not keep access to the selected folder")
            } finally {
                requested = null
                changed()
            }
        }
    }

    private fun release(ctx: Context, uri: Uri) {
        runCatching { ctx.contentResolver.releasePersistableUriPermission(uri, RIGHTS) }
    }

    fun disable(ctx: Context) {
        val old = grant(ctx) ?: return
        disabling = true
        try {
            runCatching { WorkManager.getInstance(ctx).cancelUniqueWork(WORK) }
            scheduled.set(false)
            BackupGate.exclusive {
                BackupGate.cancel()
                // Only local bookkeeping is cleared. No external document is ever deleted.
                val saved = prefs(ctx).edit().clear().putBoolean("purge",true).commit()
                lastScan = null
                check(saved)
            }
        } finally {
            // Drop platform access even when a full disk prevented local bookkeeping.
            release(ctx,Uri.parse(old.tree))
            purgeDetached(ctx)
            disabling = false
            changed()
        }
    }

    /** A large detached index should never block the WebView or delay release of the grant. */
    private fun purgeDetached(ctx: Context) {
        if (!prefs(ctx).getBoolean("purge",false)) return
        io.execute {
            // Picker results are serialized onto this same queue. A later grant clears the flag.
            if (scope(ctx) == null && prefs(ctx).getBoolean("purge",false)) {
                runCatching {
                    db(ctx).clear()
                    prefs(ctx).edit().remove("purge").apply()
                }
            }
        }
    }

    fun forget(ctx: Context, id: String) {
        if (scope(ctx) != null) {
            BackupGate.exclusive { db(ctx).remove(id) }
            changed()
        }
    }

    /** One indexed insertion on seal. No directory or session scan on the audio thread. */
    fun onSeal(ctx: Context, row: JSONObject, file: File, frame: Long) {
        val cfg = grant(ctx) ?: return
        if (!cfg.includes(row)) return
        val id = row.getString("id")
        val count = row.getInt("sealedDigests")
        val segment = BackupItem(id,frame,count - 1,file.name)
        val app = ctx.applicationContext
        io.execute {
            runCatching {
                BackupGate.exclusive {
                    if (active(app,cfg) && file.isFile)
                        db(app).insert(listOf(segment.copy(expectedBytes=file.length())),count)
                }
                if (active(app,cfg)) enqueue(app)
                changed(false)
            }.onFailure { issue(app,cfg,"unavailable") }
        }
    }

    private fun registerEnd(ctx: Context, cfg: BackupGrant, store: BackupQueue, row: JSONObject) {
        val id = row.getString("id")
        val count = row.optInt("segments")
        if (row.optString("status") != "completed" || count == 0 ||
            count != row.optInt("sealedDigests") || !cfg.includes(row) || !store.indexed(id,count)) return
        BackupGate.exclusive {
            if (active(ctx,cfg) && Archive.dir(ctx,id).isDirectory) store.complete(id,count)
        }
    }

    /** Queue only after a clean stop. Incomplete or recovered recordings remain explicit prefixes. */
    fun onComplete(ctx: Context, row: JSONObject) {
        val cfg = grant(ctx) ?: return
        if (!cfg.includes(row)) return
        val app = ctx.applicationContext
        io.execute {
            runCatching {
                registerEnd(app,cfg,db(app),row)
                if (active(app,cfg)) enqueue(app)
                changed(false)
            }.onFailure { issue(app,cfg,"unavailable") }
        }
    }

    @Synchronized
    fun onStartup(ctx: Context, force: Boolean = false) {
        val cfg = grant(ctx) ?: return purgeDetached(ctx)
        if (scanning == cfg.generation || (!force && lastScan == cfg.generation)) return
        scanning = cfg.generation
        scanner.execute {
            try {
                if (force) issue(ctx,cfg,null)
                var began = false
                if (!DocumentTree(ctx,cfg.tree).allowed()) throw SecurityException()
                val store = db(ctx)
                val archive = Archive.list(ctx)
                for (i in 0 until archive.length()) {
                    if (!active(ctx,cfg)) break
                    val row = archive.getJSONObject(i)
                    if (!cfg.includes(row)) continue
                    val id = row.getString("id")
                    if (id != Capture.id && Archive.expired(row)) continue
                    if (row.optString("status") in setOf("completed","interrupted") &&
                        store.indexed(id,row.optInt("segments"))) {
                        registerEnd(ctx,cfg,store,row)
                        continue
                    }
                    val folder = Archive.dir(ctx,id)
                    val entries = Segment.entries(folder)
                    val snapshot = Archive.read(folder) ?: continue
                    val trusted = snapshot.optInt("sealedDigests",0)
                    val complete = snapshot.optString("status") in setOf("completed","interrupted")
                    // A concurrent rename can precede its digest commit. Live rows get enqueued on seal.
                    val count = if (complete) entries.size else minOf(entries.size,trusted)
                    for (base in 0 until count step 128) {
                        if (!active(ctx,cfg) || !folder.isDirectory) break
                        val items = (base until minOf(count,base+128)).map { index ->
                            val e = entries[index]
                            BackupItem(id,e.startFrame,index,e.file.name,expectedBytes=e.file.length())
                        }
                        BackupGate.exclusive {
                            if (active(ctx,cfg) && folder.isDirectory) store.insert(items,trusted)
                        }
                        if (!began && active(ctx,cfg)) {
                            enqueue(ctx,replace=force)
                            began = true
                        }
                        changed(false)
                    }
                    registerEnd(ctx,cfg,store,snapshot)
                }
                if (active(ctx,cfg)) {
                    lastScan = cfg.generation
                    enqueue(ctx,replace=force && !began)
                }
            } catch (ex: Exception) {
                issue(ctx,cfg,if(ex is SecurityException) "permission_lost" else "unavailable")
            } finally {
                if (scanning == cfg.generation) scanning = null
                changed()
            }
        }
    }

    private fun issue(ctx: Context, cfg: BackupGrant, problem: String?) {
        BackupGate.exclusive {
            if (active(ctx,cfg)) prefs(ctx).edit().putString("problem",problem).apply()
        }
        changed()
    }
    private fun enqueue(ctx: Context, replace: Boolean = false) {
        if (scope(ctx) == null || disabling || (!replace && !scheduled.compareAndSet(false,true))) return
        scheduled.set(true)
        val policy = if (replace) ExistingWorkPolicy.REPLACE else ExistingWorkPolicy.APPEND_OR_REPLACE
        WorkManager.getInstance(ctx).enqueueUniqueWork(WORK,policy,
            OneTimeWorkRequest.Builder(AudioBackupWorker::class.java).build())
    }

    fun drain(ctx: Context, stopped: () -> Boolean): Boolean {
        scheduled.set(false)
        val cfg = grant(ctx) ?: return true
        val deadline = SystemClock.elapsedRealtime() + 150_000
        val store = db(ctx)
        val target = DocumentTree(ctx,cfg.tree)
        val transfer = BackupTransfer(ctx,store,target) { active(ctx,cfg) && !stopped() }
        return try {
            while (!stopped() && active(ctx,cfg) && SystemClock.elapsedRealtime() < deadline) {
                val item = store.next(Capture.id) ?: store.nextCompletion() ?: break
                try { transfer.copy(item) } catch (_: ObsoleteCopy) {
                    if (!Archive.dir(ctx,item.session).isDirectory && active(ctx,cfg)) forget(ctx,item.session)
                    continue
                }
                changed(false)
            }
            if (!stopped() && active(ctx,cfg)) {
                issue(ctx,cfg,null)
                if (store.next() != null || store.nextCompletion() != null) enqueue(ctx)
            }
            true
        } catch (ex: Exception) {
            if (ex is SecurityException) {
                issue(ctx,cfg,"permission_lost")
                true
            } else {
                issue(ctx,cfg,if (ex is BackupStoragePressure) "capture_space" else "unavailable")
                false
            }
        }
    }
}

class AudioBackupWorker(ctx: Context, params: WorkerParameters) : Worker(ctx,params) {
    override fun onStopped() {
        super.onStopped()
        BackupGate.cancelStopped()
    }
    override fun doWork(): Result = if (AudioBackup.drain(applicationContext) { isStopped })
        Result.success() else Result.retry()
}
