package org.chronicleatlas.app

import android.content.Context
import android.net.Uri
import android.os.CancellationSignal
import android.provider.DocumentsContract
import org.json.JSONObject
import java.io.Closeable
import java.io.File
import java.io.FileNotFoundException
import java.io.RandomAccessFile
import java.util.concurrent.Executors
import java.util.concurrent.atomic.AtomicBoolean
import java.util.concurrent.atomic.AtomicReference
import java.util.concurrent.locks.ReentrantLock
import kotlin.concurrent.withLock

/** Capabilities intentionally omit deletion, renaming and overwriting existing files. */
internal interface BackupTarget {
    val root: String
    fun allowed(): Boolean
    fun directory(parent: String, name: String, lease: BackupLease): String
    fun create(parent: String, name: String, type: String, lease: BackupLease): String
    fun displayName(doc: String, lease: BackupLease): String
    fun writeNew(doc: String, bytes: ByteArray, lease: BackupLease)
    fun matches(doc: String, bytes: ByteArray, lease: BackupLease): Boolean
}

internal class DocumentTree(ctx: Context, override val root: String) : BackupTarget {
    private val resolver = ctx.contentResolver
    private val tree = Uri.parse(root)
    private fun scoped(text: String): Uri {
        val uri = Uri.parse(text)
        require(uri.scheme == "content" && uri.authority == tree.authority)
        val treeId = DocumentsContract.getTreeDocumentId(tree)
        if (DocumentsContract.isTreeUri(uri)) require(DocumentsContract.getTreeDocumentId(uri) == treeId)
        val documentId = if (uri == tree) treeId else DocumentsContract.getDocumentId(uri)
        return DocumentsContract.buildDocumentUriUsingTree(tree,documentId)
    }
    override fun allowed() = resolver.persistedUriPermissions.any {
        it.uri == tree && it.isReadPermission && it.isWritePermission
    }
    override fun directory(parent: String, name: String, lease: BackupLease) =
        create(parent, name, DocumentsContract.Document.MIME_TYPE_DIR, lease)
    override fun create(parent: String, name: String, type: String, lease: BackupLease): String {
        lease.checkActive()
        val uri = checkNotNull(DocumentsContract.createDocument(resolver, scoped(parent), type, name))
        return scoped(uri.toString()).toString()
    }
    override fun displayName(doc: String, lease: BackupLease): String = checkNotNull(resolver.query(scoped(doc),
        arrayOf(DocumentsContract.Document.COLUMN_DISPLAY_NAME),null,null,null,lease.signal)).use {
        check(it.moveToFirst())
        it.getString(0)
    }
    override fun writeNew(doc: String, bytes: ByteArray, lease: BackupLease) {
        lease.checkActive()
        checkNotNull(resolver.openAssetFileDescriptor(scoped(doc),"w",lease.signal)).use { descriptor ->
            lease.useStream(descriptor.createOutputStream()) { output ->
                for (offset in bytes.indices step 32_768) {
                    if (!allowed()) throw SecurityException()
                    lease.checkActive()
                    output.write(bytes,offset,minOf(32_768,bytes.size-offset))
                }
            }
        }
    }
    override fun matches(doc: String, bytes: ByteArray, lease: BackupLease): Boolean {
        try {
            lease.checkActive()
            return checkNotNull(resolver.openAssetFileDescriptor(scoped(doc),"r",lease.signal)).use { descriptor ->
                lease.useStream(descriptor.createInputStream()) { input ->
                    val scratch = ByteArray(32 * 1024)
                    val digest = AudioIntegrity.digest()
                    var size = 0
                    while (true) {
                        lease.checkActive()
                        val n = input.read(scratch)
                        if (n < 0) break
                        if (n == 0 || size + n > bytes.size) return@useStream false
                        digest.update(scratch, 0, n)
                        size += n
                    }
                    size == bytes.size && digest.digest().contentEquals(AudioIntegrity.digest().digest(bytes))
                }
            }
        } catch (_: FileNotFoundException) { return false }
    }
}

internal class ObsoleteCopy : Exception()
internal class BackupStoragePressure : Exception()

/** A lease covers one provider operation. The caller checks it again before publishing results. */
internal class BackupLease(val session: String, private val active: () -> Boolean) {
    companion object {
        private val cancelTasks = Executors.newFixedThreadPool(2)
    }
    val signal = CancellationSignal()
    private val cancelled = AtomicBoolean()
    private val stream = AtomicReference<Closeable?>()
    fun valid() = !cancelled.get() && active()
    fun checkActive() {
        if (!valid()) throw ObsoleteCopy()
    }
    fun <T : Closeable, R> useStream(opened: T, operation: (T) -> R): R {
        stream.set(opened)
        try {
            return opened.use { checkActive(); operation(it) }
        } finally {
            stream.compareAndSet(opened,null)
        }
    }
    fun cancel() {
        if (cancelled.compareAndSet(false,true)) {
            // Provider cancellation itself may block. Keep it off the UI, writer and archive locks.
            cancelTasks.execute { runCatching { stream.get()?.close() } }
            cancelTasks.execute { runCatching { signal.cancel() } }
        }
    }
}

/** The gate protects only local state, never a provider lookup, stream or readback. */
internal object BackupGate {
    private val gate = ReentrantLock(true)
    private val leases = mutableSetOf<BackupLease>()
    fun <T> exclusive(action: () -> T) = gate.withLock(action)

    fun cancel(session: String? = null) = exclusive {
        leases.filter { session == null || it.session == session }.forEach { it.cancel() }
    }
    fun cancelStopped() = exclusive {
        leases.filterNot { it.valid() }.forEach { it.cancel() }
    }
    fun <T> external(session: String, active: () -> Boolean, action: (BackupLease) -> T): T {
        val lease = exclusive {
            if (!active()) throw ObsoleteCopy()
            BackupLease(session,active).also { leases.add(it) }
        }
        try {
            lease.checkActive()
            return action(lease).also { lease.checkActive() }
        } catch (error: Exception) {
            lease.checkActive()
            throw error
        } finally {
            exclusive { leases.remove(lease) }
        }
    }
}

internal class BackupTransfer(
    private val context: Context,
    private val queue: BackupQueue,
    private val destination: BackupTarget,
    private val active: () -> Boolean
) {
    private fun valid(item: BackupItem) = active() && Archive.dir(context,item.session).isDirectory

    private fun <T> guarded(item: BackupItem, action: () -> T): T = BackupGate.exclusive {
        if (!valid(item)) throw ObsoleteCopy()
        action()
    }

    private fun <T> provider(item: BackupItem, action: (BackupLease) -> T): T =
        BackupGate.external(item.session,{ valid(item) }) { lease ->
            if (!destination.allowed()) throw SecurityException()
            lease.checkActive()
            action(lease)
        }

    private fun dir(item: BackupItem, key: String, parent: String, name: String): String {
        queue.folder(key)?.let { return it }
        val uri = provider(item) { destination.directory(parent,name,it) }
        return guarded(item) { queue.folder(key) ?: uri.also { queue.folder(key,it) } }
    }

    private fun protectCapture(payload: Long) {
        // Providers can write on the capture volume or stage a second local copy before upload.
        // Keep the recorder reserve plus eight MiB and two bounded payloads while capture is live.
        val needed = Capture.RESERVE_BYTES + 8L * 1024 * 1024 + 2L * payload
        if (Capture.id != null && InputFactory.freeSpace(context.filesDir) < needed)
            throw BackupStoragePressure()
    }

    private fun publish(item: BackupItem, parent: String, old: String?, name: String,
                        type: String, bytes: ByteArray, audio: Boolean): String {
        // Existing documents are read-only. A failed partial copy never authorizes overwriting it.
        if (old != null && provider(item) { destination.matches(old,bytes,it) }) return old
        protectCapture(bytes.size.toLong())
        val doc = provider(item) { destination.create(parent,name,type,it) }
        guarded(item) { queue.attach(item,audio,doc) }
        provider(item) {
            protectCapture(bytes.size.toLong())
            destination.writeNew(doc,bytes,it)
        }
        check(provider(item) { destination.matches(doc,bytes,it) })
        return doc
    }

    fun copy(item: BackupItem) {
        val folder = Archive.dir(context, item.session)
        if (!active() || !folder.isDirectory) throw ObsoleteCopy()
        if (!destination.allowed()) throw SecurityException()
        // A persisted worker may start before the first UI maintenance pass after a reboot.
        val metadata = Archive.read(folder)
        if (metadata == null || metadata.optString("origin") == "timeline" ||
            metadata.optInt("sealedDigests",0) <= item.ordinal ||
            item.session != Capture.id && Archive.expired(metadata)) {
            guarded(item) { queue.finish(item,null) }
            return
        }
        if (item.completionCount != null) {
            val count = item.completionCount
            val destinationFolder = queue.folder(item.session)
            if (metadata.optString("status") != "completed" || metadata.optInt("segments") != count ||
                metadata.optInt("sealedDigests") != count || !queue.allVerified(item.session,count) ||
                destinationFolder == null) {
                guarded(item) { queue.finish(item,null) }
                return
            }
            val receipt = try {
                BackupEnd.fromArchive(folder,metadata) { if (!valid(item)) throw ObsoleteCopy() }
            } catch (_: IllegalStateException) {
                guarded(item) { queue.finish(item,null) }
                return
            }
            val end = publish(item,destinationFolder,item.receipt,BackupEnd.NAME,"text/plain",receipt,false)
            val name = provider(item) { destination.displayName(end,it) }
            if (!destination.allowed()) throw SecurityException()
            guarded(item) { queue.finish(item,if (BackupEnd.filename.matches(name)) 0L else null) }
            return
        }
        val source = File(folder, item.name)
        require(source.parentFile == folder && source.extension == "aac")
        val index = File(folder, "audio.sha256")
        if (source.length() !in 1L..(8191L * Adts.SEGMENT_FRAMES) ||
            index.length() < (item.ordinal + 1L) * 40) {
            guarded(item) { queue.finish(item,null) }
            return
        }
        val bytes = source.readBytes()
        val scan = Adts.scan(bytes)
        val sha = AudioIntegrity.digest().digest(bytes)
        val good = RandomAccessFile(index,"r").use {
            it.seek(item.ordinal * 40L)
            val offset = it.readLong()
            val trusted = ByteArray(32)
            it.readFully(trusted)
            offset == item.start && sha.contentEquals(trusted)
        }
        if (!good || scan.bytes != bytes.size || scan.frames !in 1L..Adts.SEGMENT_FRAMES.toLong()) {
            guarded(item) { queue.finish(item,null) }
            return
        }
        protectCapture(bytes.size.toLong())
        val app = dir(item,"root",destination.root,"ChronicleAtlas-v1")
        val session = dir(item,item.session,app,item.session)
        val audio = publish(item,session,item.audio,item.name,"audio/aac",bytes,true)
        val name = provider(item) { destination.displayName(audio,it) }
        check(name.length in 1..255 && name != "." && name != ".." &&
            name.none { it == ':' || it == '/' || it == '\\' || it.code < 32 })
        val wall = source.nameWithoutExtension.substringAfter('_').toLong()
        val manifest = JSONObject().put("schema","chronicle.backup.segment.v1")
            .put("sessionId",item.session).put("startFrame",item.start).put("frames",scan.frames)
            .put("sampleRate",Adts.RATE).put("samplesPerFrame",Adts.SAMPLES)
            .put("startedAt",wall).put("offsetMs",Adts.ms(item.start))
            .put("durationMs",Adts.ms(item.start+scan.frames) - Adts.ms(item.start))
            .put("audio",name).put("bytes",bytes.size)
            .put("sha256",sha.joinToString("") { "%02x".format(it.toInt() and 255) })
            .toString().toByteArray()
        publish(item,session,item.receipt,source.nameWithoutExtension + ".receipt.json",
            "application/json",manifest,false)
        if (!destination.allowed()) throw SecurityException()
        guarded(item) { queue.finish(item,bytes.size.toLong()) }
    }
}
