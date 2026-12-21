package org.chronicleatlas.app

import android.Manifest
import android.annotation.SuppressLint
import android.app.Activity
import android.content.BroadcastReceiver
import android.content.Context
import android.content.IntentFilter
import android.media.AudioManager
import android.content.Intent
import android.content.pm.PackageManager
import android.graphics.Color
import android.net.Uri
import android.os.Build
import android.os.Bundle
import android.view.Gravity
import android.view.WindowInsets
import android.widget.FrameLayout
import android.widget.ProgressBar
import android.webkit.JavascriptInterface
import android.webkit.WebResourceRequest
import android.webkit.WebResourceResponse
import android.webkit.WebSettings
import android.webkit.WebView
import android.webkit.WebViewClient
import androidx.work.ExistingPeriodicWorkPolicy
import androidx.work.PeriodicWorkRequest
import androidx.work.WorkManager
import androidx.work.Worker
import androidx.work.WorkerParameters
import org.json.JSONObject
import java.io.ByteArrayInputStream
import java.lang.ref.WeakReference
import java.util.concurrent.ConcurrentHashMap
import java.util.concurrent.Executors
import java.util.concurrent.TimeUnit

private const val HOME = "https://appassets.androidplatform.net/index.html"
private const val MIC = 1400
private const val EXPORT = 1401
private val archiveTasks = Executors.newSingleThreadExecutor()
private val exportTasks = Executors.newSingleThreadExecutor()
private val integrityTasks = Executors.newSingleThreadExecutor()

// No network fallthrough, even for missing assets. No other HTML documents, frames or scripts.
private class Assets(private val context: Context) : WebViewClient() {
    private val accept = Regex("/[A-Za-z0-9_-]+(?:/[A-Za-z0-9_-]+)*\\.(?:css|js|svg|woff2|png)")
    override fun shouldOverrideUrlLoading(view: WebView, request: WebResourceRequest) = true

    override fun shouldInterceptRequest(view: WebView, request: WebResourceRequest): WebResourceResponse {
        val uri = request.url
        val path = uri.encodedPath.orEmpty()
        val allowed = request.method == "GET" && uri.scheme == "https" &&
            uri.encodedAuthority == "appassets.androidplatform.net" &&
            if (request.isForMainFrame) uri.toString() == HOME else accept.matches(path)
        if (allowed) {
            val stream = runCatching { context.assets.open(path.removePrefix("/")) }.getOrNull()
            if (stream != null) {
                val mime = when (path.substringAfterLast(".")) {
                    "css" -> "text/css"
                    "js" -> "application/javascript"
                    "woff2" -> "font/woff2"
                    "svg" -> "image/svg+xml"
                    "png" -> "image/png"
                    else -> "text/html"
                }
                val headers = mapOf(
                    "Content-Security-Policy" to "default-src 'none'; script-src 'self'; " +
                        "style-src 'self' 'unsafe-inline'; img-src 'self' data:; font-src 'self'; " +
                        "frame-src 'none'; frame-ancestors 'none'; base-uri 'none'; form-action 'none'",
                    "X-Content-Type-Options" to "nosniff",
                    "Cache-Control" to "no-store"
                )
                return WebResourceResponse(mime, "utf-8", 200, "OK", headers, stream)
            }
        }
        return WebResourceResponse("text/plain", "utf-8", 403, "Denied", emptyMap(), ByteArrayInputStream(byteArrayOf()))
    }
}

class MainActivity : Activity() {
    private lateinit var web: WebView
    private lateinit var playback: Playback
    private val headphonesUnplugged = object : BroadcastReceiver() {
        override fun onReceive(context: Context?, intent: Intent?) {
            if (intent?.action == AudioManager.ACTION_AUDIO_BECOMING_NOISY) playback.pause()
        }
    }
    @Volatile private var visible = false
    @Volatile private var permissionPending = false
    @Volatile private var exportId: String? = null
    private var exportTimeline = false
    private var awaitingPicker = false
    private var ready = false
    private val pendingAudits = ConcurrentHashMap<String, JSONObject>()

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        playback = Playback(applicationContext)
        exportId = savedInstanceState?.getString("exportId")
        exportTimeline = savedInstanceState?.getBoolean("timeline") == true
        awaitingPicker = exportId != null
        val host = FrameLayout(this)
        host.setBackgroundColor(Color.rgb(11, 23, 26))
        val spinner = ProgressBar(this)
        host.addView(spinner, FrameLayout.LayoutParams(-2, -2, Gravity.CENTER))
        if (Build.VERSION.SDK_INT >= 30) {
            @Suppress("DEPRECATION")
            window.setDecorFitsSystemWindows(false)
            host.setOnApplyWindowInsetsListener { view, insets ->
                val bars = insets.getInsets(WindowInsets.Type.systemBars() or
                    WindowInsets.Type.displayCutout() or WindowInsets.Type.ime())
                view.setPadding(bars.left, bars.top, bars.right, bars.bottom)
                WindowInsets.CONSUMED
            }
        }
        setContentView(host)
        Capture.screen = WeakReference(this)
        if (Build.VERSION.SDK_INT >= 33) {
            onBackInvokedDispatcher.registerOnBackInvokedCallback(
                android.window.OnBackInvokedDispatcher.PRIORITY_DEFAULT
            ) { handleBack() }
        }
        // Present a responsive window before cold Chromium startup or archive recovery.
        host.postOnAnimation {
            archiveTasks.execute {
                TimelineRestore.onStartup(applicationContext)
                Archive.maintain(applicationContext)
                runCatching { AudioBackup.onStartup(applicationContext) }
                runCatching { Integration.onStartup(applicationContext) }
                    .onFailure { Capture.error("Audio analysis could not start") }
                runOnUiThread {
                    if (!isDestroyed && !isFinishing) attachPage(host, spinner)
                }
                WorkManager.getInstance(applicationContext).enqueueUniquePeriodicWork(
                    "expire-sessions", ExistingPeriodicWorkPolicy.KEEP,
                    PeriodicWorkRequest.Builder(ExpiryWorker::class.java, 6, TimeUnit.HOURS).build()
                )
            }
        }
    }

    @SuppressLint("SetJavaScriptEnabled")
    private fun attachPage(host: FrameLayout, spinner: ProgressBar) {
        web = WebView(this)
        web.tag = "atlas-shell"
        web.setBackgroundColor(Color.rgb(11, 23, 26))
        web.settings.apply {
            javaScriptEnabled = true
            domStorageEnabled = true
            allowFileAccess = false
            allowContentAccess = false
            javaScriptCanOpenWindowsAutomatically = false
            mixedContentMode = WebSettings.MIXED_CONTENT_NEVER_ALLOW
            setGeolocationEnabled(false)
            cacheMode = WebSettings.LOAD_NO_CACHE
        }
        web.webViewClient = Assets(applicationContext)
        web.addJavascriptInterface(Bridge(), "AtlasNative")
        host.removeView(spinner)
        host.addView(web, FrameLayout.LayoutParams(-1, -1))
        ready = true
        web.loadUrl(HOME)
        if (!visible) web.onPause()
    }

    private fun handleBack() {
        if (!ready) {
            moveTaskToBack(true)
            return
        }
        web.evaluateJavascript("typeof window.atlasBack==='function' && window.atlasBack()===true") {
            if (it != "true" && !isDestroyed) moveTaskToBack(true)
        }
    }

    @Deprecated("Compatibility for Android 8 through 12")
    override fun onBackPressed() = handleBack()

    fun emit(event: JSONObject) {
        // A multi-hour file may still be scanning when the user leaves the app.
        // Redeliver the aggregate result on resume without retaining any audio.
        val auditId = event.optString("id").takeIf { event.optString("type") == "integrity" }
        if (auditId != null) pendingAudits[auditId] = event
        if (!visible) return
        val value = JSONObject.quote(event.toString())
        runOnUiThread {
            // Do not re-enter the bridge while holding a service or playback lock.
            if (!isDestroyed && visible && ready) web.post {
                if (!isDestroyed && visible && ready) {
                    web.evaluateJavascript(
                        "if(typeof window.atlasEvent==='function')window.atlasEvent(JSON.parse($value))", null)
                    if (auditId != null) pendingAudits.remove(auditId, event)
                }
            }
        }
    }

    internal fun playbackProgress() = playback.progress()

    private fun state(): JSONObject = JSONObject().put("ok", true)
        .put("status", Capture.status).put("id", Capture.id ?: JSONObject.NULL)
        .put("startedAt", Capture.startedAt).put("elapsedMs", Capture.elapsedMs)
        .put("savedMs", Capture.savedMs).put("level", Capture.level).put("muted", Capture.muted)
        .put("freeBytes", filesDir.usableSpace).put("retentionDays", Archive.days(this))
        .put("playback", playback.state()).put("clipPlayback",true)
        .apply {
            val profile = Archive.profile(this@MainActivity)
            put("bitrateKbps", profile.bitrateKbps)
            put("segmentSeconds", profile.segmentSeconds)
            put("quietCuts",profile.quietCuts)
            put("analysisWaitingForResume",Capture.status == "recording" && Integration.enabled(this@MainActivity) &&
                AnalysisGrant.forRecording(this@MainActivity) == null)
        }

    private fun fail(reason: String) = JSONObject().put("ok", false).put("error", reason)

    private inner class Bridge {
        @JavascriptInterface
        fun call(raw: String): String = try {
            require(raw.length <= 256 * 1024)
            route(JSONObject(raw)).toString()
        } catch (ex: Exception) {
            // Expose the exception class only, never a path or user-provided content.
            fail("Could not complete this action (${ex.javaClass.simpleName})").toString()
        }

        private fun route(request: JSONObject): JSONObject {
            val action = request.getString("action")
            val id = request.optString("id")
            val ok = JSONObject().put("ok", true)
            when (action) {
                "state" -> return state()
                "caption" -> {
                    val reply=LiveCaptions.poll(applicationContext,id,visible && request.opt("active")==true)
                    if (!visible) { LiveCaptions.stop(); return ok }
                    return reply
                }
                "list" -> return Archive.catalog(applicationContext,request)
                "start" -> {
                    if (!visible) return fail(getString(R.string.background_error))
                    if (request.opt("consent") != true) return fail("Recording consent is required")
                    if (permissionPending || Capture.status != "idle") return fail("Already recording")
                    if (InputFactory.freeSpace(filesDir) < Capture.RESERVE_BYTES) return fail(getString(R.string.low_storage))
                    playback.pause(clear = true)
                    permissionPending = true
                    runOnUiThread { requestMicrophone() }
                }
                "pause", "resume", "stop" -> {
                    if (!Capture.command(action)) return fail("Recording state has changed")
                }
                "play" -> {
                    if (!visible || permissionPending) return fail("Playback unavailable")
                    if (request.has("endMs")) {
                        val from=request.get("offsetMs")
                        val end=request.get("endMs")
                        require((from is Int || from is Long) && (end is Int || end is Long))
                        playback.play(id, request.getLong("offsetMs"), request.getLong("endMs"))
                    } else playback.play(id, request.optLong("offsetMs"))
                }
                "pausePlayback" -> playback.pause()
                "settings" -> Archive.configure(applicationContext, request)
                "restoreStatus", "restoreTimeline", "restoreFolder", "confirmRestore", "cancelRestore", "dismissRestore" -> {
                    if (action != "restoreStatus" && !visible) return fail(getString(R.string.background_error))
                    return TimelineRestore.call(this@MainActivity,request,permissionPending)
                }
                "backupStatus" -> return AudioBackup.status(applicationContext)
                "chooseBackup" -> {
                    check(visible)
                    AudioBackup.choose(this@MainActivity,request)
                }
                "disableBackup" -> {
                    check(visible)
                    AudioBackup.disable(applicationContext)
                }
                "retryBackup" -> {
                    check(visible)
                    AudioBackup.onStartup(applicationContext,force=true)
                }
                "auditRecording" -> {
                    if (id == Capture.id || !Archive.dir(applicationContext, id).isDirectory)
                        return fail("Recording unavailable")
                    integrityTasks.execute {
                        val report = runCatching { AudioIntegrity.audit(applicationContext, id) }
                            .getOrElse { JSONObject().put("state", "unavailable") }
                        emit(JSONObject().put("type", "integrity").put("id", id).put("report", report))
                    }
                    return ok.put("state", "checking")
                }
                "delete", "export", "exportTimeline" -> {
                    if (!visible || id == Capture.id || !Archive.dir(applicationContext, id).isDirectory)
                        return fail("Recording unavailable")
                    if (exportId != null) return fail("Export already in progress")
                    if (action == "delete") {
                        if (playback.id == id) playback.pause(clear = true)
                        Archive.delete(applicationContext, id)
                        Capture.changed()
                    } else {
                        exportId = id
                        runOnUiThread { chooseDestination(id, action == "exportTimeline") }
                    }
                }
                else -> return Integration.call(this@MainActivity, request) ?: fail("Unknown action")
            }
            return ok
        }
    }

    private fun requestMicrophone() {
        if (!visible || isDestroyed) {
            permissionPending = false
            return
        }
        val permissions = mutableListOf(Manifest.permission.RECORD_AUDIO)
        if (Build.VERSION.SDK_INT >= 33) permissions.add(Manifest.permission.POST_NOTIFICATIONS)
        val requested = permissions.filter { checkSelfPermission(it) != PackageManager.PERMISSION_GRANTED }
        if (requested.isNotEmpty()) requestPermissions(requested.toTypedArray(), MIC)
        else startRecording()
    }

    private fun startRecording() {
        permissionPending = false
        if (!visible) {
            Capture.error(getString(R.string.background_error))
            return
        }
        if (checkSelfPermission(Manifest.permission.RECORD_AUDIO) != PackageManager.PERMISSION_GRANTED) {
            Capture.error(getString(R.string.permission))
            return
        }
        if (!Capture.begin()) return
        TimelineRestore.recordingStarted(applicationContext)
        try {
            startForegroundService(Intent(this, RecorderService::class.java).setAction("start"))
            Capture.changed()
        } catch (_: Exception) {
            Capture.reset()
            Capture.error(getString(R.string.interrupted))
        }
    }

    override fun onRequestPermissionsResult(code: Int, permissions: Array<out String>, results: IntArray) {
        super.onRequestPermissionsResult(code, permissions, results)
        if (code == MIC && permissionPending) startRecording()
    }

    private fun chooseDestination(id: String, timeline: Boolean) {
        try {
            val ext = if (timeline) "zip" else "aac"
            exportTimeline = timeline
            awaitingPicker = true
            startActivityForResult(Intent(Intent.ACTION_CREATE_DOCUMENT)
                .addCategory(Intent.CATEGORY_OPENABLE).setType(if (timeline) "application/zip" else "audio/aac")
                .putExtra(Intent.EXTRA_TITLE, "Chronicle-$id.$ext"), EXPORT)
        } catch (_: Exception) {
            awaitingPicker = false
            exportId = null
            Capture.error(getString(R.string.export_error))
        }
    }

    private fun export(id: String, uri: Uri, timeline: Boolean) {
        exportTasks.execute {
            try {
                val segments = Archive.segments(applicationContext, id)
                check(segments.isNotEmpty() && uri.scheme == "content")
                checkNotNull(contentResolver.openOutputStream(uri, "w")).buffered().use { output ->
                    val row = Archive.read(Archive.dir(applicationContext,id))
                    val source = row?.optString("sourceSessionId")?.takeIf { it.isNotEmpty() } ?: id
                    Timeline.write(output, source, segments, timeline)
                }
                emit(JSONObject().put("type", "exported").put("id", id))
            } catch (_: Exception) {
                Capture.error(getString(R.string.export_error))
            } finally {
                exportId = null
            }
        }
    }

    @Deprecated("Platform activity result callback")
    override fun onActivityResult(requestCode: Int, resultCode: Int, data: Intent?) {
        if (requestCode == TimelineRestore.PICK) {
            TimelineRestore.picked(applicationContext,resultCode,data)
        } else if (requestCode == AudioBackup.PICK) {
            AudioBackup.picked(applicationContext,resultCode,data)
        } else if (requestCode == EXPORT) {
            awaitingPicker = false
            val uri = data?.data
            val id = exportId
            if (resultCode == RESULT_OK && uri != null && id != null) export(id, uri, exportTimeline)
            else exportId = null
        } else if (!Integration.onActivityResult(this, requestCode, resultCode, data)) {
            super.onActivityResult(requestCode, resultCode, data)
        }
    }
    override fun onSaveInstanceState(outState: Bundle) {
        super.onSaveInstanceState(outState)
        if (awaitingPicker) {
            outState.putString("exportId", exportId)
            outState.putBoolean("timeline", exportTimeline)
        }
    }
    override fun onStart() {
        super.onStart()
        visible = true
        val action = IntentFilter(AudioManager.ACTION_AUDIO_BECOMING_NOISY)
        if (Build.VERSION.SDK_INT >= 33) {
            registerReceiver(headphonesUnplugged, action, RECEIVER_NOT_EXPORTED)
        } else {
            @Suppress("DEPRECATION")
            registerReceiver(headphonesUnplugged, action)
        }
        if (ready) {
            web.onResume()
            Capture.changed()
            pendingAudits.values.toList().forEach { emit(it) }
            TimelineRestore.notifyScreen(applicationContext)
        }
    }
    override fun onStop() {
        visible = false
        LiveCaptions.stop()
        unregisterReceiver(headphonesUnplugged)
        playback.pause()
        if (ready) web.onPause()
        super.onStop()
    }
    override fun onDestroy() {
        ready = false
        if (Capture.screen.get() === this) Capture.screen.clear()
        playback.release()
        if (::web.isInitialized) {
            web.stopLoading()
            web.removeJavascriptInterface("AtlasNative")
            (web.parent as? FrameLayout)?.removeView(web)
            web.destroy()
        }
        super.onDestroy()
    }
}

class ExpiryWorker(context: Context, params: WorkerParameters) : Worker(context, params) {
    override fun doWork(): Result {
        Archive.maintain(applicationContext)
        // Reuse the existing retention check as a recovery point after an unclean process exit.
        if (Integration.enabled(applicationContext)) Integration.schedule(applicationContext)
        return Result.success()
    }
}
