package org.chronicleatlas.app

import android.app.Activity
import android.content.Context
import android.content.Intent
import android.net.Uri
import android.os.CancellationSignal
import android.os.SystemClock
import android.provider.DocumentsContract
import android.util.MalformedJsonException
import org.json.JSONObject
import java.io.EOFException
import java.io.InputStream
import java.util.UUID
import java.util.concurrent.Executors
import java.util.concurrent.atomic.AtomicBoolean
import java.util.zip.ZipException

/** One transient read grant. The source URI never enters preferences, the WebView or the log. */
internal object TimelineRestore {
    const val PICK = 1403
    private val worker = Executors.newSingleThreadExecutor()
    private val cancellation = Executors.newFixedThreadPool(2)
    private val initialized = AtomicBoolean()
    private val lock = Any()
    private var active: Job? = null
    private var view = View()

    private class Job(val folder: Boolean) {
        val token = UUID.randomUUID().toString()
        val signal = CancellationSignal()
        var uri: Uri? = null
        @Volatile var stream: InputStream? = null
        @Volatile var interrupted: String? = null

        fun check() {
            interrupted?.let { throw RestoreIssue(it) }
            ensureRestore(Capture.status == "idle","recording")
        }

        fun <T> read(ctx: Context, source: Uri, consume: (InputStream) -> T): T {
            check()
            val descriptor = ctx.contentResolver.openAssetFileDescriptor(source,"r",signal)
                ?: throw RestoreIssue("unavailable")
            return descriptor.use {
                it.createInputStream().use { input ->
                    stream = input
                    try { check(); consume(input) } finally { stream = null }
                }
            }
        }
    }

    private class PickedFolder(
        private val ctx: Context, private val task: Job, private val tree: Uri
    ) : RestoreFolder {
        override fun children(accept: (String,String) -> Unit) {
            val listing = DocumentsContract.buildChildDocumentsUriUsingTree(tree,
                DocumentsContract.getTreeDocumentId(tree))
            val fields = arrayOf(DocumentsContract.Document.COLUMN_DISPLAY_NAME,
                DocumentsContract.Document.COLUMN_DOCUMENT_ID,DocumentsContract.Document.COLUMN_MIME_TYPE)
            val cursor = ctx.contentResolver.query(listing,fields,null,null,null,task.signal)
                ?: throw RestoreIssue("unavailable")
            cursor.use {
                ensureRestore(!it.extras.getBoolean(DocumentsContract.EXTRA_LOADING,false) &&
                    !it.extras.containsKey(DocumentsContract.EXTRA_ERROR),"unavailable")
                while (it.moveToNext()) {
                    task.check()
                    ensureRestore(!it.isNull(0) && !it.isNull(1) &&
                        it.getString(2) != DocumentsContract.Document.MIME_TYPE_DIR)
                    accept(it.getString(0),it.getString(1))
                }
            }
        }

        override fun <T> read(document: String, consume: (InputStream) -> T): T =
            task.read(ctx,DocumentsContract.buildDocumentUriUsingTree(tree,document),consume)
    }

    private data class View(
        val state: String = "idle", val preview: RestorePreview? = null,
        val token: String? = null, val days: Int? = null, val segments: Int = 0,
        val written: Long = 0, val id: String? = null, val error: String? = null,
        val folder: Boolean = false
    ) {
        fun response(context: Context) = JSONObject().put("ok",true).put("state",state)
            .put("folderSupported",true).put("sourceType",if (folder) "folder" else "zip")
            .put("id",id).put("errorCode",error).apply {
                preview?.let {
                    put("previewId",token).put("retentionDays",days ?: Archive.days(context))
                    if (folder) put("hasEndReceipt",it.hasEndReceipt)
                        .put("partialReceiptRetries",it.partialReceiptRetries)
                    put("unreferencedAudio",it.unreferencedAudio).put("duplicateReceipts",it.duplicateReceipts)
                    put("startedAt",it.startedAt).put("endedAt",it.endedAt).put("durationMs",it.durationMs)
                    put("totalSegments",it.segments).put("totalBytes",it.bytes)
                    put("requiredBytes",it.requiredBytes).put("freeBytes",InputFactory.freeSpace(context.filesDir))
                    put("segments",segments).put("writtenBytes",written)
                }
            }
    }

    fun onStartup(context: Context) {
        if (initialized.compareAndSet(false,true)) worker.execute {
            // Run before this process's first restore, without delaying the microphone or WebView.
            if (Archive.clearInterruptedImports(context)) {
                synchronized(lock) { if (view.state == "idle") view = View("failed",error="interrupted") }
                notifyScreen(context)
            }
        }
    }

    fun status(context: Context) = synchronized(lock) { view }.response(context)

    fun notifyScreen(context: Context) {
        val snapshot = status(context)
        if (snapshot.getString("state") != "idle")
            Capture.screen.get()?.emit(snapshot.put("type","restore"))
    }

    private fun rejected(code: String) = JSONObject().put("ok",false)
        .put("errorCode",code).put("error","Could not restore recording")

    fun call(activity: MainActivity, request: JSONObject, permissionPending: Boolean): JSONObject {
        val ctx = activity.applicationContext
        when (request.getString("action")) {
            "restoreStatus" -> return status(ctx)
            "restoreTimeline", "restoreFolder" -> {
                if (request.opt("consent") != true) return rejected("consent")
                val task = Job(request.getString("action") == "restoreFolder")
                synchronized(lock) {
                    if (permissionPending || Capture.status != "idle") return rejected("recording")
                    if (view.state != "idle") return rejected("busy")
                    active = task
                    view = View("choosing",folder=task.folder)
                }
                activity.runOnUiThread {
                    if (synchronized(lock) { active !== task }) return@runOnUiThread
                    try {
                        check(!activity.isDestroyed && !activity.isFinishing)
                        val intent = if (task.folder) Intent(Intent.ACTION_OPEN_DOCUMENT_TREE)
                            .addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION or Intent.FLAG_GRANT_PREFIX_URI_PERMISSION)
                        else Intent(Intent.ACTION_OPEN_DOCUMENT).addCategory(Intent.CATEGORY_OPENABLE)
                            .setType("application/zip").putExtra(Intent.EXTRA_MIME_TYPES,
                                arrayOf("application/zip","application/x-zip-compressed","application/octet-stream"))
                            .addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION)
                        activity.startActivityForResult(intent,PICK)
                    } catch (_: Exception) { failed(ctx,task,"unavailable") }
                }
            }
            "confirmRestore" -> {
                val days = request.opt("retentionDays")
                if (request.opt("consent") != true || days !is Int || days !in setOf(0,1,7,30,90))
                    return rejected("consent")
                val available = InputFactory.freeSpace(ctx.filesDir)
                synchronized(lock) {
                    val task = active ?: return rejected("changed")
                    val plan = view.preview ?: return rejected("changed")
                    if (permissionPending || Capture.status != "idle") return rejected("recording")
                    if (view.state != "preview" || request.opt("previewId") != task.token)
                        return rejected("changed")
                    if (task.folder && !plan.hasEndReceipt && request.opt("acceptPartial") != true) return rejected("consent")
                    if (available < plan.requiredBytes) return rejected("storage")
                    view = view.copy(state="restoring",days=days)
                    worker.execute { run(ctx,task,plan,days) }
                }
            }
            "cancelRestore" -> if (!interrupt(ctx,"cancelled")) return rejected("changed")
            "dismissRestore" -> synchronized(lock) {
                if (view.state !in setOf("completed","cancelled","failed")) return rejected("busy")
                view = View()
            }
            else -> return rejected("unavailable")
        }
        notifyScreen(ctx)
        return status(ctx)
    }

    fun picked(context: Context, result: Int, data: Intent?) {
        val task = synchronized(lock) {
            val current = active
            if (current == null || view.state != "choosing") return
            current
        }
        val source = data?.data
        if (result != Activity.RESULT_OK) return failed(context,task,"cancelled")
        if (source == null || source.scheme != "content" ||
            (task.folder && !DocumentsContract.isTreeUri(source))) return failed(context,task,"unavailable")
        synchronized(lock) {
            if (active !== task) return
            task.uri = source
            view = View("checking",folder=task.folder)
            worker.execute { run(context,task,null,0) }
        }
        notifyScreen(context)
    }

    fun recordingStarted(context: Context) {
        interrupt(context,"recording")
    }

    private fun interrupt(context: Context, reason: String): Boolean {
        synchronized(lock) {
            val task = active ?: return false
            if (task.interrupted != null) return false
            task.interrupted = reason
            if (view.state == "preview" || view.state == "choosing") {
                active = null
                view = terminal(reason)
            } else {
                view = view.copy(state="cancelling")
                // Potentially remote ContentProviders can block close(). Never wait on the UI.
                cancellation.execute { runCatching { task.signal.cancel() } }
                cancellation.execute { runCatching { task.stream?.close() } }
            }
        }
        notifyScreen(context)
        return true
    }

    private fun terminal(code: String) = if (code == "cancelled") View("cancelled",folder=view.folder)
        else View("failed",error=code,folder=view.folder)

    private fun failed(context: Context, task: Job, code: String) {
        synchronized(lock) {
            if (active !== task) return
            view = terminal(task.interrupted ?: code)
            active = null
        }
        notifyScreen(context)
    }

    private fun run(ctx: Context, task: Job, plan: RestorePreview?, days: Int) {
        try {
            task.check()
            val source = checkNotNull(task.uri)
            val folder = if (task.folder) PickedFolder(ctx,task,source) else null
            if (plan != null) {
                save(ctx,task,plan,days) { emit ->
                    if (folder != null) FolderReader.extract(folder,plan,task::check,emit)
                    else task.read(ctx,source) { TimelineReader.extract(it,plan,task::check,emit) }
                }
            } else {
                val preview = if (folder != null) FolderReader.preview(folder,task::check)
                    else task.read(ctx,source) { TimelineReader.preview(it,task::check) }
                ensureRestore(!Archive.duplicate(ctx,preview.sourceSessionId),"duplicate")
                synchronized(lock) {
                    task.check()
                    view = View("preview",preview,task.token,folder=task.folder)
                }
                notifyScreen(ctx)
            }
        } catch (ex: Exception) {
            val code = when (ex) {
                is RestoreIssue -> ex.code
                is ZipException, is EOFException, is MalformedJsonException,
                is java.nio.charset.CharacterCodingException,
                is IllegalArgumentException, is IllegalStateException -> "format"
                else -> if (InputFactory.freeSpace(ctx.filesDir) < Capture.RESERVE_BYTES) "storage" else "unavailable"
            }
            failed(ctx,task,code)
        } finally { task.stream = null }
    }

    private fun save(ctx: Context, task: Job, plan: RestorePreview, days: Int,
                     extract: ((RestorePiece, ByteArray) -> Unit) -> Unit) {
        var last = SystemClock.elapsedRealtime()
        RestoreArchive.store(ctx,plan,task.token,days,task::check,extract,{ segments, written ->
            val now = SystemClock.elapsedRealtime()
            if (now-last >= 500L) {
                synchronized(lock) {
                    task.check()
                    view = view.copy(segments=segments,written=written)
                }
                last = now
                notifyScreen(ctx)
            }
        }) { id, publish ->
            synchronized(lock) {
                task.check()
                publish()
                active = null
                view = view.copy(state="completed",id=id,segments=plan.segments,written=plan.bytes)
            }
            Archive.syncAfterImport(ctx)
            Capture.changed()
            notifyScreen(ctx)
        }
    }
}
