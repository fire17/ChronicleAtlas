package org.chronicleatlas.app

import android.content.Context
import android.net.Uri
import android.provider.DocumentsContract
import org.json.JSONObject
import java.io.File
import java.io.FileNotFoundException
import java.io.RandomAccessFile
import java.util.concurrent.locks.ReentrantLock
import kotlin.concurrent.withLock

/** Capabilities intentionally omit deletion, renaming and overwriting existing files. */
internal interface BackupTarget {
    val root: String
    fun allowed(): Boolean
    fun directory(parent: String, name: String): String
    fun create(parent: String, name: String, type: String): String
    fun displayName(doc: String): String
    fun writeNew(doc: String, bytes: ByteArray)
    fun matches(doc: String, bytes: ByteArray): Boolean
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
    override fun directory(parent: String, name: String) =
        create(parent, name, DocumentsContract.Document.MIME_TYPE_DIR)
    override fun create(parent: String, name: String, type: String): String {
        val uri = checkNotNull(DocumentsContract.createDocument(resolver, scoped(parent), type, name))
        return scoped(uri.toString()).toString()
    }
    override fun displayName(doc: String): String = checkNotNull(resolver.query(scoped(doc),
        arrayOf(DocumentsContract.Document.COLUMN_DISPLAY_NAME),null,null,null)).use {
        check(it.moveToFirst())
        it.getString(0)
    }
    override fun writeNew(doc: String, bytes: ByteArray) {
        checkNotNull(resolver.openOutputStream(scoped(doc),"w")).use { it.write(bytes) }
    }
    override fun matches(doc: String, bytes: ByteArray): Boolean {
        try {
            checkNotNull(resolver.openInputStream(scoped(doc))).use { input ->
                val scratch = ByteArray(32 * 1024)
                val digest = AudioIntegrity.digest()
                var size = 0
                while (true) {
                    val n = input.read(scratch)
                    if (n < 0) break
                    if (n == 0 || size + n > bytes.size) return false
                    digest.update(scratch, 0, n)
                    size += n
                }
                return size == bytes.size && digest.digest().contentEquals(AudioIntegrity.digest().digest(bytes))
            }
        } catch (_: FileNotFoundException) { return false }
    }
}

internal class ObsoleteCopy : Exception()

/** Disable and removal share this lock with each external mutation, never with background reads. */
internal object BackupGate {
    private val gate = ReentrantLock(true)
    fun <T> exclusive(action: () -> T) = gate.withLock(action)
}

internal class BackupTransfer(
    private val context: Context,
    private val queue: BackupQueue,
    private val destination: BackupTarget,
    private val active: () -> Boolean
) {
    private fun <T> guarded(item: BackupItem, action: () -> T): T = BackupGate.exclusive {
        if (!active() || !Archive.dir(context, item.session).isDirectory) throw ObsoleteCopy()
        if (!destination.allowed()) throw SecurityException()
        action()
    }

    private fun dir(item: BackupItem, key: String, parent: String, name: String): String =
        queue.folder(key) ?: guarded(item) {
            queue.folder(key) ?: destination.directory(parent, name).also { queue.folder(key,it) }
        }

    private fun publish(item: BackupItem, parent: String, old: String?, name: String,
                        type: String, bytes: ByteArray, audio: Boolean): String {
        // Existing documents are read-only. A failed partial copy never authorizes overwriting it.
        if (old != null && destination.matches(old, bytes)) return old
        val doc = guarded(item) {
            val uri = destination.create(parent, name, type)
            queue.attach(item, audio, uri)
            uri
        }
        guarded(item) { destination.writeNew(doc, bytes) }
        check(destination.matches(doc, bytes))
        return doc
    }

    fun copy(item: BackupItem) {
        val folder = Archive.dir(context, item.session)
        if (!active() || !folder.isDirectory) throw ObsoleteCopy()
        if (!destination.allowed()) throw SecurityException()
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
        val app = dir(item,"root",destination.root,"ChronicleAtlas-v1")
        val session = dir(item,item.session,app,item.session)
        val audio = publish(item,session,item.audio,item.name,"audio/aac",bytes,true)
        val name = destination.displayName(audio)
        check(name.length in 1..255 && name != "." && name != ".." &&
            name.none { it == '/' || it == '\\' || it.code < 32 })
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
        guarded(item) { queue.finish(item,bytes.size.toLong()) }
    }
}
