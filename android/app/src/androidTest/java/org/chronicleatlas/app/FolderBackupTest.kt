package org.chronicleatlas.app

import android.app.Instrumentation
import android.content.Context
import android.content.Intent
import android.net.Uri
import android.os.Build
import android.os.Bundle
import android.os.ParcelFileDescriptor
import android.os.SystemClock
import android.provider.DocumentsContract
import android.view.accessibility.AccessibilityNodeInfo
import androidx.test.core.app.ApplicationProvider
import androidx.test.ext.junit.runners.AndroidJUnit4
import androidx.test.filters.SdkSuppress
import androidx.test.platform.app.InstrumentationRegistry
import org.json.JSONObject
import org.junit.Assert.*
import org.junit.Assume.assumeTrue
import org.junit.Test
import org.junit.runner.RunWith
import java.io.File
import java.util.UUID

/** Explicitly enabled on a disposable, empty, English-language API 33 emulator only. */
@RunWith(AndroidJUnit4::class)
@SdkSuppress(minSdkVersion = 33)
class FolderBackupTest {
    private val context get() = ApplicationProvider.getApplicationContext<Context>()
    private val instrumentation get() = InstrumentationRegistry.getInstrumentation()
    private val resolver get() = context.contentResolver
    private var marker = "Atlas-" + UUID.randomUUID().toString().take(8)
    private val authority = "com.android.externalstorage.documents"
    private val root get() = "primary:Documents/$marker"
    private val tree get() = DocumentsContract.buildTreeDocumentUri(authority,root)
    private val packet = ByteArray(96).also { Adts.header(it,it.size-Adts.HEADER) }
    private val created = mutableListOf<String>()

    private fun report(stage: String) {
        instrumentation.sendStatus(2,Bundle().apply {
            putString("stream","AtlasFolder $stage\n")
        })
    }

    private fun until(stage: String, seconds: Int = 25, done: () -> Boolean) {
        val deadline = SystemClock.elapsedRealtime() + seconds * 1000L
        while (!done()) {
            check(SystemClock.elapsedRealtime() < deadline) { "Timeout at $stage" }
            Thread.sleep(150)
        }
        report(stage)
    }

    private fun accept(label: String, target: String = marker) {
        val automation = instrumentation.uiAutomation
        until(label) {
            val window = automation.rootInActiveWindow ?: return@until false
            if (window.packageName?.toString() !in setOf("com.android.documentsui","com.google.android.documentsui"))
                return@until false
            // Do not click through a picker that ignored the specific test-only folder.
            if (window.findAccessibilityNodeInfosByText(target).isEmpty()) return@until false
            window.findAccessibilityNodeInfosByText(label).any { node ->
                node.text?.toString()?.equals(label,true) == true && node.isVisibleToUser &&
                    node.isEnabled && node.isClickable && node.performAction(AccessibilityNodeInfo.ACTION_CLICK)
            }
        }
    }

    private fun choose(activity: MainActivity) {
        // Only the initial location is provided. Android grants access through real DocumentsUI.
        val monitor = object : Instrumentation.ActivityMonitor() {
            override fun onStartActivity(intent: Intent): Instrumentation.ActivityResult? {
                if (intent.action == Intent.ACTION_OPEN_DOCUMENT_TREE)
                    intent.putExtra(DocumentsContract.EXTRA_INITIAL_URI,
                        DocumentsContract.buildDocumentUri(authority,root))
                return null
            }
        }
        instrumentation.addMonitor(monitor)
        try {
            assertTrue(runCatching { AudioBackup.choose(activity,JSONObject()) }.isFailure)
            AudioBackup.choose(activity,JSONObject().put("consent",true))
            accept("Use this folder")
            accept("Allow")
            until("grant") {
                AudioBackup.scope(context) != null && resolver.persistedUriPermissions.singleOrNull()?.let {
                    it.uri == tree && it.isReadPermission && it.isWritePermission
                } == true
            }
        } finally {
            instrumentation.removeMonitor(monitor)
        }
    }

    private fun fixture(open: Boolean = false): Journal {
        check(Capture.id == null)
        val journal = Journal(context,Archive.new(context))
        created.add(journal.id)
        journal.append(packet,packet.size,1_750_000_000_000L)
        journal.seal()
        if (!open) {
            journal.finish()
            Capture.reset()
        }
        return journal
    }

    private fun children(id: String): List<Pair<String,String>> {
        val uri = DocumentsContract.buildChildDocumentsUriUsingTree(tree,id)
        val projection = arrayOf(DocumentsContract.Document.COLUMN_DOCUMENT_ID,
            DocumentsContract.Document.COLUMN_DISPLAY_NAME)
        return checkNotNull(resolver.query(uri,projection,null,null,null)).use { rows ->
            buildList { while (rows.moveToNext()) add(rows.getString(0) to rows.getString(1)) }
        }
    }

    private fun contents(id: String): ByteArray {
        val doc: Uri = DocumentsContract.buildDocumentUriUsingTree(tree,id)
        return checkNotNull(resolver.openInputStream(doc)).use { it.readBytes() }
    }

    private fun verified(count: Int, ended: Int = 0) {
        until("verified-$count",60) {
            val status = AudioBackup.status(context)
            status.getString("state") == "ready" && status.getInt("verified") == count &&
                status.getLong("verifiedBytes") == count.toLong() * packet.size &&
                status.getInt("completedSessions") == ended && status.getInt("pendingCompletions") == 0 &&
                status.getInt("pending") == 0 && status.getInt("skipped") == 0 &&
                status.getLong("pendingBytes") == 0L && status.getInt("pendingUnknown") == 0
        }
    }

    @Test fun realDocumentsUiAndWorkManager() {
        assumeTrue(InstrumentationRegistry.getArguments().getString("folderTest") == "yes")
        check(Build.HARDWARE in setOf("ranchu","goldfish") || Build.MODEL.contains("sdk_gphone"))
        check(Archive.list(context).length() == 0 && !Integration.enabled(context))
        check(AudioBackup.scope(context) == null && resolver.persistedUriPermissions.isEmpty())
        val automation = instrumentation.uiAutomation
        val command = automation.executeShellCommand("mkdir /sdcard/Documents/$marker")
        ParcelFileDescriptor.AutoCloseInputStream(command).bufferedReader().use { check(it.readText().isBlank()) }
        val screen = openTestScreen()
        var staged = false
        try {
            lateinit var host: MainActivity
            screen.onActivity { host = it }
            until("screen") {
                var ready = false
                screen.onActivity {
                    ready = it.window.decorView.findViewWithTag<android.view.View>("atlas-shell") != null
                }
                ready
            }
            fixture()
            val live = fixture(open=true)
            choose(host)
            verified(1)
            live.append(packet,packet.size,1_750_000_100_000L)
            live.finish()
            Capture.reset()
            val future = fixture()
            verified(3,2)
            val parent = children(root).single()
            check(parent.second == "ChronicleAtlas-v1")
            val groups = children(parent.first)
            check(groups.size == 2 && groups.map { it.second }.toSet() == setOf(live.id,future.id))
            val digest = AudioIntegrity.digest().digest(packet).joinToString("") { "%02x".format(it.toInt() and 255) }
            for ((group,session) in groups) {
                val entries = children(group)
                val expected = if (session == live.id) 2 else 1
                assertEquals(2*expected+1,entries.size)
                val end = entries.single { it.second == BackupEnd.NAME }
                val folder = Archive.dir(context,session)
                val metadata = checkNotNull(Archive.read(folder))
                assertArrayEquals(BackupEnd.fromArchive(folder,metadata) {},contents(end.first))
                val receipts = entries.filter { it.second.endsWith(".json") }
                assertEquals(expected,receipts.size)
                for ((doc,_) in receipts) {
                    val receipt = JSONObject(contents(doc).toString(Charsets.UTF_8))
                    check(receipt.getString("sessionId") == session)
                    assertEquals(digest,receipt.getString("sha256"))
                    val audio = entries.single { it.second == receipt.getString("audio") }
                    assertArrayEquals(packet,contents(audio.first))
                }
            }
            Archive.delete(context,live.id)
            verified(1,1)
            assertEquals(5,children(groups.single { it.second == live.id }.first).size)
            if (InstrumentationRegistry.getArguments().getString("phase") == "stage") {
                stageMissedSeal()
                staged = true
                report("staged")
            } else {
                detach()
                report("passed")
            }
        } finally {
            Capture.reset()
            if (!staged) cleanup()
            screen.finishTestScreen()
        }
    }

    /** Simulate a completed sync and digest commit, followed by process death before onSeal. */
    private fun stageMissedSeal() {
        val row = Archive.new(context)
        val id = row.getString("id")
        created.add(id)
        val folder = Archive.dir(context,id)
        val file = File(folder,"0000000000000000_1750000000000.aac")
        file.outputStream().use { it.write(packet); it.fd.sync() }
        AudioIntegrity.remember(folder,0,AudioIntegrity.digest().digest(packet))
        Archive.write(folder,row.put("segments",1).put("sealedDigests",1)
            .put("bytes",packet.size).put("durationMs",Adts.ms(1)))
        Capture.reset()
        val before = AudioBackup.status(context)
        assertEquals(1,before.getInt("verified"))
        assertEquals(0,before.getInt("pending"))
    }

    private fun detach() {
        AudioBackup.disable(context)
        until("detached") {
            AudioBackup.status(context).getString("state") == "off" &&
                resolver.persistedUriPermissions.isEmpty()
        }
    }

    private fun cleanup() {
        if (AudioBackup.scope(context) != null) AudioBackup.disable(context)
        for (id in created) if (Archive.dir(context,id).exists()) Archive.delete(context,id)
    }

    private fun restoreDeletedFromFolder(host: MainActivity, group: Pair<String,String>, complete: Boolean) {
        val (document,source) = group
        check(document == "$root/ChronicleAtlas-v1/$source" && UUID.fromString(source).toString() == source)
        check(!Archive.duplicate(context,source) && resolver.persistedUriPermissions.isEmpty())
        val monitor = object : Instrumentation.ActivityMonitor() {
            override fun onStartActivity(intent: Intent): Instrumentation.ActivityResult? {
                if (intent.action == Intent.ACTION_OPEN_DOCUMENT_TREE)
                    intent.putExtra(DocumentsContract.EXTRA_INITIAL_URI,
                        DocumentsContract.buildDocumentUri(authority,document))
                return null
            }
        }
        fun call(action: String, vararg options: Pair<String,Any>): JSONObject {
            val request = JSONObject().put("action",action)
            for ((key,value) in options) request.put(key,value)
            return TimelineRestore.call(host,request,false)
        }
        fun wait(state: String) {
            until("restore-$state") {
                val current = TimelineRestore.status(context)
                check(current.getString("state") != "failed") {
                    "Restore failed with " + current.optString("errorCode")
                }
                current.getString("state") == state
            }
        }
        instrumentation.addMonitor(monitor)
        try {
            check(call("restoreFolder").optString("errorCode") == "consent")
            check(call("restoreFolder","consent" to true).getBoolean("ok"))
            accept("Use this folder",source.take(8))
            accept("Allow",source.take(8))
            wait("preview")
            val plan = TimelineRestore.status(context)
            assertEquals("folder",plan.getString("sourceType"))
            assertEquals(if (complete) 2 else 1,plan.getInt("totalSegments"))
            assertEquals(complete,plan.getBoolean("hasEndReceipt"))
            assertEquals(0,plan.getInt("unreferencedAudio"))
            assertEquals(0,plan.getInt("duplicateReceipts"))
            check(!Archive.duplicate(context,source))
            val token = plan.getString("previewId")
            val initial = call("confirmRestore","previewId" to token,"consent" to true,"retentionDays" to 1)
            if (complete) check(initial.getBoolean("ok")) else {
                assertEquals("consent",initial.getString("errorCode"))
                check(call("confirmRestore","previewId" to token,"consent" to true,
                    "retentionDays" to 1,"acceptPartial" to true).getBoolean("ok"))
            }
            wait("completed")
            val session = TimelineRestore.status(context).getString("id")
            assertNotEquals(source,session)
            created.add(session)
            val metadata = checkNotNull(Archive.read(Archive.dir(context,session)))
            assertEquals("folder",metadata.getString("sourceType"))
            assertEquals(complete,metadata.getBoolean("hasEndReceipt"))
            assertEquals(source,metadata.getString("sourceSessionId"))
            assertEquals("verified",AudioIntegrity.audit(context,session).getString("state"))
            val restored = Archive.segments(context,session)
            val clocks = if (complete) listOf(1_750_000_000_000L,1_750_000_100_000L)
                else listOf(1_750_000_000_000L)
            assertEquals(clocks,restored.map { it.startedAt })
            for (segment in restored) assertArrayEquals(packet,segment.audio())
            assertTrue(resolver.persistedUriPermissions.isEmpty())
            assertEquals(0,Integration.db(context).pending())
            assertFalse(BackupGrant("test","tree",null,true).includes(metadata))
            call("dismissRestore")
            report(if (complete) "restored-complete" else "restored-prefix")
        } finally {
            instrumentation.removeMonitor(monitor)
        }
    }

    @Test fun coldStartBackfillsOnlyTheUnqueuedSeal() {
        val args = InstrumentationRegistry.getArguments()
        assumeTrue(args.getString("folderTest") == "yes" && args.getString("phase") == "recover")
        check(Build.HARDWARE in setOf("ranchu","goldfish") || Build.MODEL.contains("sdk_gphone"))
        check(AudioBackup.scope(context) != null && !Integration.enabled(context))
        val persisted = resolver.persistedUriPermissions.single()
        val document = DocumentsContract.getTreeDocumentId(persisted.uri)
        check(Regex("primary:Documents/Atlas-[0-9a-f]{8}").matches(document))
        marker = document.substringAfterLast('/')
        check(persisted.uri == tree && persisted.isReadPermission && persisted.isWritePermission)
        val rows = Archive.list(context)
        assertEquals(3,rows.length())
        for (i in 0 until rows.length()) {
            val session = rows.getJSONObject(i).getString("id")
            val bytes = Archive.segments(context,session).single().audio()
            assertArrayEquals(packet,bytes)
            created.add(session)
        }
        val screen = openTestScreen()
        try {
            verified(2,1)
            screen.recreate()
            verified(2,1)
            val parent = children(root).single()
            check(parent.second == "ChronicleAtlas-v1")
            val sessions = children(parent.first)
            // The previously deleted session remains, the opted-out prior session does not.
            check(sessions.size == 3)
            check(sessions.count { it.second in created } == 2)
            val sizes = sessions.map { children(it.first).size }.sorted()
            assertEquals(listOf(2,3,5),sizes)
            val recovered = Archive.list(context)
            check((0 until recovered.length()).count {
                recovered.getJSONObject(it).optBoolean("recovered")
            } == 1)
            report("backfilled")
            val deleted = sessions.single { it.second !in created }
            detach()
            lateinit var host: MainActivity
            screen.onActivity { host = it }
            restoreDeletedFromFolder(host,deleted,complete=true)
            val interrupted = (0 until recovered.length()).map { recovered.getJSONObject(it) }
                .single { it.optBoolean("recovered") }.getString("id")
            val prefix = sessions.single { it.second == interrupted }
            Archive.delete(context,interrupted)
            restoreDeletedFromFolder(host,prefix,complete=false)
            report("passed")
        } finally {
            cleanup()
            screen.finishTestScreen()
        }
    }
}
