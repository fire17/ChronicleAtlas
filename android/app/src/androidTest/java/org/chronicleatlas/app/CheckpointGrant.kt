package org.chronicleatlas.app

import android.app.Instrumentation
import android.content.Context
import android.content.Intent
import android.os.ParcelFileDescriptor
import android.os.SystemClock
import android.provider.DocumentsContract
import android.view.accessibility.AccessibilityNodeInfo
import androidx.test.platform.app.InstrumentationRegistry
import org.json.JSONObject
import java.util.UUID

/** Exercise loss of the app's persisted tree grant on its own fresh, synthetic directory. */
internal class CheckpointGrant(private val context: Context) {
    private val instrumentation get() = InstrumentationRegistry.getInstrumentation()
    private val marker = "Atlas-" + UUID.randomUUID().toString().take(8)
    private val authority = "com.android.externalstorage.documents"
    private val root = "primary:Documents/$marker"
    private val tree = DocumentsContract.buildTreeDocumentUri(authority,root)
    private val resolver = context.contentResolver

    private fun until(label: String, done: () -> Boolean) {
        val deadline = SystemClock.elapsedRealtime()+50_000
        while (!done()) {
            check(SystemClock.elapsedRealtime() < deadline) { "Timeout at $label" }
            Thread.sleep(120)
        }
    }

    private fun accept(label: String) {
        until(label) {
            val window = instrumentation.uiAutomation.rootInActiveWindow ?: return@until false
            if (window.packageName?.toString() !in setOf("com.android.documentsui","com.google.android.documentsui"))
                return@until false
            if (window.findAccessibilityNodeInfosByText(marker).isEmpty()) return@until false
            window.findAccessibilityNodeInfosByText(label).any { node ->
                node.text?.toString()?.equals(label,true) == true && node.isVisibleToUser &&
                    node.isEnabled && node.isClickable && node.performAction(AccessibilityNodeInfo.ACTION_CLICK)
            }
        }
    }

    fun acquire(host: MainActivity) {
        val command = instrumentation.uiAutomation.executeShellCommand("mkdir /sdcard/Documents/$marker")
        ParcelFileDescriptor.AutoCloseInputStream(command).bufferedReader().use { check(it.readText().isBlank()) }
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
            AudioBackup.choose(host,JSONObject().put("consent",true))
            accept("Use this folder")
            accept("Allow")
            until("persisted grant") {
                AudioBackup.scope(context) != null && resolver.persistedUriPermissions.singleOrNull()?.let {
                    it.uri == tree && it.isReadPermission && it.isWritePermission
                } == true
            }
        } finally {
            instrumentation.removeMonitor(monitor)
        }
    }

    fun revokeDuringCapture() {
        until("first external receipt") {
            check(Capture.status == "recording")
            AudioBackup.status(context).getInt("verified") > 0
        }
        val before = Capture.savedMs
        val grant = resolver.persistedUriPermissions.single()
        check(grant.uri == tree)
        resolver.releasePersistableUriPermission(tree,
            Intent.FLAG_GRANT_READ_URI_PERMISSION or Intent.FLAG_GRANT_WRITE_URI_PERMISSION)
        check(resolver.persistedUriPermissions.isEmpty())
        val count = AudioBackup.status(context).getInt("verified")
        until("blocked external queue with local progress") {
            check(Capture.status == "recording")
            val state = AudioBackup.status(context)
            check(state.getString("state") == "permission_lost" && state.getInt("verified") == count)
            state.getInt("pending") > 0 && Capture.savedMs > before
        }
        AudioBackup.disable(context)
        until("detached") { AudioBackup.status(context).getString("state") == "off" }
    }
}
