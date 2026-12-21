package org.chronicleatlas.app

import android.Manifest
import android.content.Context
import android.os.Build
import android.os.Bundle
import android.os.ParcelFileDescriptor
import android.os.SystemClock
import android.view.ViewGroup
import android.webkit.WebView
import androidx.lifecycle.Lifecycle
import androidx.test.core.app.ActivityScenario
import androidx.test.platform.app.InstrumentationRegistry
import org.json.JSONObject
import java.nio.ByteBuffer
import java.nio.ByteOrder
import java.util.concurrent.CountDownLatch
import java.util.concurrent.TimeUnit
import kotlin.math.PI
import kotlin.math.sin

/**
 * Disposable language runner only. Keep the real WebView, bridge, recorder,
 * caption child and lifecycle. Synthetic input never opens a microphone.
 * The separate decoder test checks words. This one observes only booleans.
 */
internal class CaptionScreen(private val ctx: Context) {
    private val instrumentation = InstrumentationRegistry.getInstrumentation()
    private lateinit var screen: ActivityScenario<MainActivity>
    private var created: String? = null

    private class Tone : AudioInput {
        private var sample = 0L
        override fun start() = Unit
        override fun read(buffer: ByteBuffer, length: Int): Int {
            SystemClock.sleep(1000L * length / (2 * Adts.RATE))
            buffer.order(ByteOrder.LITTLE_ENDIAN)
            for (i in 0 until length step 2) {
                val x = sin(2 * PI * 440 * sample++ / Adts.RATE)
                buffer.putShort(i, (x * 9000).toInt().toShort())
            }
            return length
        }
        override fun stop() = Unit
        override fun release() = Unit
    }

    private fun await(stage: String, test: () -> Boolean) {
        val until = SystemClock.elapsedRealtime() + 25_000
        do {
            if (test()) return
            SystemClock.sleep(120)
        } while (SystemClock.elapsedRealtime() < until)
        error("Caption view timed out at $stage")
    }

    private fun page(expression: String): Boolean {
        var result = false
        val ready = CountDownLatch(1)
        screen.onActivity {
            val host = it.findViewById<ViewGroup>(android.R.id.content)
            val web = host.findViewWithTag<WebView>("atlas-shell")
            if (web == null) {
                ready.countDown()
            } else web.evaluateJavascript("Boolean($expression)") { value ->
                result = value == "true"
                ready.countDown()
            }
        }
        check(ready.await(8, TimeUnit.SECONDS)) { "WebView callback timeout" }
        return result
    }

    private fun click(selector: String) {
        val button = "document.querySelector('$selector')"
        await(selector) { page("$button && !$button.disabled && $button.getClientRects().length") }
        check(page("(() => { $button.click(); return true })()"))
    }

    private fun visible(id: String) {
        await("visible draft") {
            LiveCaptions.activeFor(id) && page("!document.hidden && document.querySelector(" +
                "'dialog[open] #live-caption .caption-text')?.getBoundingClientRect().height > 0 && " +
                "document.querySelector('#recap-toggle')?.getAttribute('aria-expanded') === 'true' && " +
                "!document.querySelector('#live-caption .source-label')")
        }
        check(!LiveCaptions.activeFor("other"))
    }

    private fun hidden(id: String) {
        await("release draft") {
            !LiveCaptions.activeFor(id) && page("!document.querySelector('#live-caption')")
        }
        // Cross the next expected heartbeat. Removing a node alone must not pass.
        SystemClock.sleep(700)
        check(!LiveCaptions.activeFor(id) && page("!document.querySelector('#live-caption')"))
    }

    private fun blocked(id: String) {
        check(Capture.status == "recording" && AnalysisGrant.forRecording(ctx) == null)
        val response = LiveCaptions.poll(ctx,id,true)
        check(response.getBoolean("ok") && response.getString("text").isEmpty())
        check(LiveCaptions.frameLease() == null && !LiveCaptions.activeFor(id))
    }

    private fun restart(id: String) {
        click("dialog [data-act=pause]")
        await("paused") { Capture.status == "paused" }
        hidden(id)
        click("dialog [data-act=resume]")
        await("permitted run") { Capture.status == "recording" && AnalysisGrant.forRecording(ctx) != null }
        visible(id)
    }

    private fun device(command: String) {
        ParcelFileDescriptor.AutoCloseInputStream(instrumentation.uiAutomation.executeShellCommand(command)).use {
            val bytes = ByteArray(1024)
            while (it.read(bytes) > 0) Unit
        }
    }

    private fun foreground() {
        device("am start -a android.intent.action.MAIN -c android.intent.category.LAUNCHER " +
            "-n org.chronicleatlas.app/.MainActivity")
        await("activity resumed") { screen.state == Lifecycle.State.RESUMED && page("!document.hidden") }
    }

    private fun exercise() {
        screen = openTestScreen()
        await("bundled page") {
            page("window.AtlasNative && window.atlasEvent && document.querySelector('nav [data-act=record]')")
        }
        // Both packs are staged. The initial runner preference has no grant.
        // A new grant cannot authorize the current encoder, even in a visible view.
        check(AnalysisGrant.active(ctx) == null)
        click("nav [data-act=record]")
        click("dialog [data-act=start]")
        await("recording") { Capture.status == "recording" && Capture.id != null }
        val id = checkNotNull(Capture.id)
        created = id
        hidden(id)
        blocked(id)
        AnalysisGrant.enable(ctx)
        val first = checkNotNull(AnalysisGrant.active(ctx))
        Capture.changed()
        blocked(id)
        click("#recap-toggle")
        hidden(id)
        restart(id)
        check(AnalysisGrant.forRecording(ctx) == first)
        // Long enough to require renewal of the native three-second expiry.
        SystemClock.sleep(3400)
        visible(id)
        check(Capture.savedMs > 0)
        click("dialog [data-act=recapTab][data-value=topics]")
        hidden(id)
        click("dialog [data-act=recapTab][data-value=words]")
        visible(id)
        val oldLease = checkNotNull(LiveCaptions.frameLease())
        check(AnalysisGrant.disable(ctx))
        check(!oldLease.alive() && LiveCaptions.frameLease() == null)
        blocked(id)
        // A quick reinstallation in this same session must not revive the old preview.
        AnalysisGrant.enable(ctx)
        val second = checkNotNull(AnalysisGrant.active(ctx))
        check(first != second)
        Capture.changed()
        blocked(id)
        hidden(id)
        restart(id)
        check(AnalysisGrant.forRecording(ctx) == second && LiveCaptions.frameLease() !== oldLease)
        // Exercise an ordinary pause directly from an authorized preview too.
        restart(id)

        device("input keyevent KEYCODE_HOME")
        await("activity stopped") { screen.state == Lifecycle.State.CREATED }
        check(!LiveCaptions.activeFor(id))
        val cursor = Capture.elapsedMs
        await("background capture") { Capture.elapsedMs >= cursor + 700 }
        check(!LiveCaptions.activeFor(id))
        foreground()
        hidden(id)
        check(page("document.querySelector('#recap-toggle')?.getAttribute('aria-expanded') === 'false' && " +
            "document.querySelector('#recap')?.childElementCount === 0"))
        check(Capture.id == id && Capture.status == "recording")
        click("#recap-toggle")
        visible(id)
        click("dialog [data-act=stop]")
        await("finalized") { Capture.status == "idle" }
        hidden(id)
    }

    fun verify() {
        check(InstrumentationRegistry.getArguments().getString("languages") == "yes")
        check(Build.VERSION.SDK_INT >= 33 && (Build.HARDWARE in listOf("ranchu","goldfish") ||
            Build.MODEL.contains("sdk_gphone")))
        check(Capture.status == "idle" && Archive.list(ctx).length() == 0 && AudioBackup.scope(ctx) == null)
        check(HebrewPack.activeDir(ctx) != null && AnalysisGrant.active(ctx) == null && InputFactory.synthetic == null)
        InputFactory.synthetic = { Tone() }
        try {
            for (permission in listOf(Manifest.permission.RECORD_AUDIO, Manifest.permission.POST_NOTIFICATIONS))
                instrumentation.uiAutomation.grantRuntimePermission(ctx.packageName, permission)
            exercise()
        } finally {
            val id = created ?: Capture.id
            try {
                Capture.command("stop")
                await("recorder cleanup") { Capture.status == "idle" }
                LiveCaptions.stop()
                if (::screen.isInitialized) {
                    if (screen.state == Lifecycle.State.CREATED) foreground()
                    screen.finishTestScreen()
                }
            } finally {
                InputFactory.synthetic = null
                check(AnalysisGrant.disable(ctx))
                if (id != null && Capture.status == "idle") {
                    if (Archive.dir(ctx, id).isDirectory) Archive.delete(ctx, id)
                    check(!Archive.dir(ctx, id).exists())
                    val db = Integration.db(ctx).readableDatabase
                    for (table in listOf("segments", "evidence", "centroid")) {
                        db.rawQuery("SELECT 1 FROM $table WHERE s=? LIMIT 1", arrayOf(id)).use {
                            check(!it.moveToFirst())
                        }
                    }
                }
            }
        }
        check(Archive.list(ctx).length() == 0)
        // Restore the precondition for the pack selection/removal checks in this runner.
        // Wait until any worker on the generated tone has released its pack.
        synchronized(PackWorker.lock) {
            check(Integration.prefs(ctx).edit().putBoolean("enabled",true).remove("since").commit())
        }
        check(AnalysisGrant.active(ctx) == null)
        val report = JSONObject().put("language", "he-screen").put("draft", true)
            .put("grantAtRunStart",true).put("revoked",true).put("newGrantAfterResume",true)
            .put("navigation", true).put("paused", true).put("homeReturn", true)
            .put("release", true).put("clean", true)
        instrumentation.sendStatus(2, Bundle().apply { putString("stream", "AtlasLanguage $report\n") })
    }
}
