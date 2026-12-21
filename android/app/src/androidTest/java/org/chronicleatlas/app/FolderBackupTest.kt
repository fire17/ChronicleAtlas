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
import java.util.UUID

/** Explicitly enabled on a disposable, empty, English-language API 33 emulator only. */
@RunWith(AndroidJUnit4::class)
@SdkSuppress(minSdkVersion = 33)
class FolderBackupTest {
    private val context get() = ApplicationProvider.getApplicationContext<Context>()
    private val instrumentation get() = InstrumentationRegistry.getInstrumentation()
    private val resolver get() = context.contentResolver
    private val marker = "Atlas-" + UUID.randomUUID().toString().take(8)
    private val authority = "com.android.externalstorage.documents"
    private val root = "primary:Documents/$marker"
    private val tree = DocumentsContract.buildTreeDocumentUri(authority,root)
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

    private fun accept(label: String) {
        val automation = instrumentation.uiAutomation
        until(label) {
            val window = automation.rootInActiveWindow ?: return@until false
            if (window.packageName?.toString() !in setOf("com.android.documentsui","com.google.android.documentsui"))
                return@until false
            // Do not click through a picker that ignored the specific test-only folder.
            if (window.findAccessibilityNodeInfosByText(marker).isEmpty()) return@until false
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

    private fun verified(count: Int) {
        until("verified-$count",60) {
            val status = AudioBackup.status(context)
            status.getString("state") == "ready" && status.getInt("verified") == count &&
                status.getLong("verifiedBytes") == count.toLong() * packet.size &&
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
            verified(3)
            val parent = children(root).single()
            check(parent.second == "ChronicleAtlas-v1")
            val groups = children(parent.first)
            check(groups.size == 2 && groups.map { it.second }.toSet() == setOf(live.id,future.id))
            val digest = AudioIntegrity.digest().digest(packet).joinToString("") { "%02x".format(it.toInt() and 255) }
            for ((group,session) in groups) {
                val entries = children(group)
                val expected = if (session == live.id) 2 else 1
                assertEquals(2*expected,entries.size)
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
            verified(1)
            assertEquals(4,children(groups.single { it.second == live.id }.first).size)
            AudioBackup.disable(context)
            until("detached") {
                AudioBackup.status(context).getString("state") == "off" &&
                    resolver.persistedUriPermissions.isEmpty()
            }
            report("passed")
        } finally {
            Capture.reset()
            if (AudioBackup.scope(context) != null) AudioBackup.disable(context)
            for (id in created) if (Archive.dir(context,id).exists()) Archive.delete(context,id)
            screen.finishTestScreen()
        }
    }
}
