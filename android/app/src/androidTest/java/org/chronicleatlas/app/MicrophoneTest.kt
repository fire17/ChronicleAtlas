package org.chronicleatlas.app

import android.Manifest
import android.accessibilityservice.AccessibilityServiceInfo
import android.app.ActivityManager
import android.app.KeyguardManager
import android.app.Notification
import android.app.NotificationManager
import android.content.Context
import android.content.pm.PackageManager
import android.media.MediaCodec
import android.media.MediaFormat
import android.os.Build
import android.os.Bundle
import android.os.Debug
import android.os.ParcelFileDescriptor
import android.os.PowerManager
import android.os.Process
import android.os.SystemClock
import android.view.accessibility.AccessibilityNodeInfo
import android.webkit.WebView
import androidx.test.core.app.ActivityScenario
import androidx.test.core.app.ApplicationProvider
import androidx.test.ext.junit.runners.AndroidJUnit4
import androidx.test.filters.SdkSuppress
import androidx.test.platform.app.InstrumentationRegistry
import org.json.JSONObject
import org.junit.Assume.assumeTrue
import org.junit.Test
import org.junit.runner.RunWith
import java.nio.ByteBuffer
import java.nio.ByteOrder
import java.util.concurrent.CountDownLatch
import java.util.concurrent.TimeUnit
import kotlin.math.abs
import kotlin.math.sqrt

/**
 * No test AudioInput, no pre-granted permissions. A disposable emulator receives only a generated
 * tone, numbered chirps or pair of synthetic English voices from its isolated runner.
 * This exercise never runs in the ordinary device suite.
 */
@RunWith(AndroidJUnit4::class)
@SdkSuppress(minSdkVersion = 33)
class MicrophoneTest {
    private val ctx get() = ApplicationProvider.getApplicationContext<Context>()
    private val inst get() = InstrumentationRegistry.getInstrumentation()
    private val power get() = ctx.getSystemService(PowerManager::class.java)!!
    private val guard get() = ctx.getSystemService(KeyguardManager::class.java)!!
    private val notifications get() = ctx.getSystemService(NotificationManager::class.java)!!
    private lateinit var screen: ActivityScenario<MainActivity>
    private val cpu = Process.getElapsedCpuTime()
    private var speech: LockedInference? = null
    private var began = 0L
    private var lockedMs = 0L
    private var mediaWhileLocked = 0L
    private var sleepStart = -1L
    private var sleepCursor = 0L
    private var recreated = 0
    private var previews = 0
    private var nonzero = 0
    private var mutedAt = -1L
    private var mutedEntries = 0
    private var mutedClears = 0
    private var mutedChecks = 0
    private var longestMuteMs = 0L
    private var largestSyncLag = 0L
    private var lastProgress = 0L
    private var lastCursor = 0L
    private var nextReport = 0L
    private fun now() = SystemClock.elapsedRealtime()
    private fun elapsed() = if (began == 0L) 0L else now() - began

    private fun report(stage: String, extra: JSONObject = JSONObject()) {
        val runtime = Runtime.getRuntime()
        val wall = elapsed()
        val sleeping = if (sleepStart >= 0L) wall-sleepStart else 0L
        val sleepingAudio = if (sleepStart >= 0L) Capture.elapsedMs-sleepCursor else 0L
        val values = extra.put("stage",stage).put("wallMs",wall).put("lockedMs",lockedMs+sleeping)
            .put("lockedMediaMs",mediaWhileLocked+sleepingAudio).put("recreated",recreated)
            .put("elapsedMs",Capture.elapsedMs).put("savedMs",Capture.savedMs)
            .put("signalChecks",previews).put("signalDetected",nonzero)
            .put("mutedEntries",mutedEntries).put("mutedClears",mutedClears)
            .put("mutedChecks",mutedChecks).put("longestObservedMuteMs",longestMuteMs)
            .put("mutedInLastPoll",mutedAt >= 0L)
            .put("maxSyncLagMs",largestSyncLag).put("cpuMs",Process.getElapsedCpuTime()-cpu)
            .put("heapBytes",runtime.totalMemory()-runtime.freeMemory())
            .put("nativeHeapBytes",Debug.getNativeHeapAllocatedSize()).put("freeBytes",ctx.filesDir.usableSpace)
        speech?.status(values)
        inst.sendStatus(2,Bundle().apply { putString("stream","AtlasMic $values\n") })
    }

    private fun until(label: String, limitMs: Long = 30_000, predicate: () -> Boolean) {
        val deadline = now() + limitMs
        while (!predicate()) {
            check(now() < deadline) { "Timeout at $label" }
            Thread.sleep(150)
        }
    }

    private fun evaluate(script: String): String {
        val done = CountDownLatch(1)
        var value = ""
        screen.onActivity { host ->
            val web = host.window.decorView.findViewWithTag<WebView>("atlas-shell")
            if (web == null) done.countDown()
            else web.evaluateJavascript(script) {
                value = it.orEmpty()
                done.countDown()
            }
        }
        check(done.await(12,TimeUnit.SECONDS)) { "No WebView callback" }
        return value
    }

    private fun ready() = until("visible recorder") {
        evaluate("Boolean(window.AtlasNative && document.querySelector('[data-act=record]'))") == "true"
    }

    private fun click(action: String) = until("recording control") {
        evaluate("(() => {const b=[...document.querySelectorAll('[data-act=$action]')]" +
            ".find(el=>el.getClientRects().length&&!el.disabled);if(!b)return false;b.click();return true})()") == "true"
    }

    private fun granted(permission: String) =
        ctx.checkSelfPermission(permission) == PackageManager.PERMISSION_GRANTED

    private fun authorize() {
        val automation = inst.uiAutomation
        val service = automation.serviceInfo
        val flags = service?.flags
        val controllers = setOf("com.android.permissioncontroller","com.google.android.permissioncontroller")
        val permitted = setOf("permission_allow_foreground_only_button","permission_allow_button")
        var polls = 0
        var controllerPolls = 0
        var appPolls = 0
        var candidates = 0
        var actions = 0
        var next = now()+5000
        fun stats() = JSONObject().put("polls",polls).put("controllerPolls",controllerPolls)
            .put("appLabelPolls",appPolls).put("buttonPolls",candidates).put("clicked",actions)
            .put("interactive",power.isInteractive).put("locked",guard.isKeyguardLocked)
            .put("microphoneGranted",granted(Manifest.permission.RECORD_AUDIO))
            .put("notificationGranted",granted(Manifest.permission.POST_NOTIFICATIONS))
        try {
            if (service != null && flags != null) {
                service.flags = flags or AccessibilityServiceInfo.FLAG_REPORT_VIEW_IDS
                automation.serviceInfo = service
            }
            until("Android permission dialogs",45_000) {
                if (granted(Manifest.permission.RECORD_AUDIO) && granted(Manifest.permission.POST_NOTIFICATIONS))
                    return@until true
                polls++
                if (now() >= next) {
                    report("permissions",stats())
                    next = now()+5000
                }
                val root = automation.rootInActiveWindow ?: return@until false
                if (root.packageName?.toString().orEmpty() !in controllers) return@until false
                controllerPolls++
                // Inspect only the controller's current tree. Never print labels or other UI data.
                if (!root.refresh()) return@until false
                val nodes = mutableListOf(root)
                var index = 0
                while (index < nodes.size && nodes.size < 150) {
                    val node = nodes[index++]
                    for (i in 0 until minOf(node.childCount,150-nodes.size))
                        node.getChild(i)?.let { nodes.add(it) }
                }
                val label = ctx.getString(R.string.app_name)
                if (nodes.none { it.text?.toString()?.replace('\u00a0',' ')?.contains(label) == true })
                    return@until false
                appPolls++
                val button = nodes.firstOrNull {
                    val text = it.text?.toString()
                    it.isEnabled && it.isVisibleToUser && it.isClickable &&
                        it.packageName?.toString().orEmpty() in controllers &&
                        (it.viewIdResourceName?.substringAfterLast('/').orEmpty() in permitted ||
                            text.equals("While using the app",true) || text.equals("Allow",true))
                } ?: return@until false
                candidates++
                if (button.performAction(AccessibilityNodeInfo.ACTION_CLICK)) {
                    actions++
                    Thread.sleep(400)
                }
                false
            }
            report("granted",stats())
        } catch (trouble: Throwable) {
            report("permission-failure",stats())
            throw trouble
        } finally {
            if (service != null && flags != null) {
                service.flags = flags
                automation.serviceInfo = service
            }
        }
    }

    private fun device(command: String) {
        ParcelFileDescriptor.AutoCloseInputStream(inst.uiAutomation.executeShellCommand(command))
            .bufferedReader().use { it.readText() }
    }

    private fun wake() {
        device("input keyevent KEYCODE_WAKEUP")
        until("display wake") { power.isInteractive }
        if (guard.isKeyguardLocked) device("wm dismiss-keyguard")
        until("return from keyguard") {
            var focused = false
            inst.runOnMainSync { focused = Capture.screen.get()?.hasWindowFocus() == true }
            !guard.isKeyguardLocked && focused
        }
    }

    private fun foreground(): Boolean = notifications.activeNotifications.any {
        it.id == 1 && it.notification.flags and Notification.FLAG_FOREGROUND_SERVICE != 0 &&
            it.notification.actions.orEmpty().any { action -> action.title.toString() == ctx.getString(R.string.stop) }
    }

    private fun observe(id: String, locked: Boolean, deadline: Long) {
        while (elapsed() < deadline) {
            check(Capture.id == id && Capture.status == "recording") { "Capture lost while monitoring" }
            if (locked) check(!power.isInteractive && guard.isKeyguardLocked) { "Unexpected unlock" }
            val saved = Capture.savedMs
            check(saved >= lastCursor)
            if (saved > lastCursor) {
                lastCursor = saved
                lastProgress = now()
            }
            check(now()-lastProgress < 15_000) { "No durable recording progress" }
            speech?.poll(id,locked)
            previews++
            val muted = Capture.muted
            if (muted) {
                mutedChecks++
                if (mutedAt < 0L) { mutedAt = elapsed(); mutedEntries++ }
                longestMuteMs = maxOf(longestMuteMs,elapsed()-mutedAt)
            } else if (mutedAt >= 0L) {
                mutedClears++
                mutedAt = -1L
            }
            if (Capture.level > 0.06 && !muted) nonzero++
            largestSyncLag = maxOf(largestSyncLag,Capture.elapsedMs-saved)
            if (elapsed() >= nextReport) {
                check(foreground()) { "Foreground notification missing" }
                report(if (locked) "locked" else "progress")
                nextReport = elapsed()+30_000
            }
            Thread.sleep(250)
        }
    }

    /** The synthetic input remains English. Inspect only the draft lifecycle and our child PSS. */
    private fun exerciseCaptions(id: String, analyzer: LockedInference) {
        click("recapToggle")
        fun visible() = LiveCaptions.activeFor(id) && evaluate("Boolean(!document.hidden && " +
            "document.querySelector('dialog[open] #live-caption .caption-text')?.getClientRects().length)") == "true"
        until("visible preview",8_000L) { visible() }
        val lease = checkNotNull(LiveCaptions.frameLease())
        val opened = now()
        observe(id,false,elapsed()+3250L)
        check(visible() && LiveCaptions.frameLease() === lease && !lease.failed)
        val manager = checkNotNull(ctx.getSystemService(ActivityManager::class.java))
        val child = manager.runningAppProcesses.orEmpty().single { process ->
            process.uid == Process.myUid() && process.processName == ctx.packageName+":captions"
        }
        val pss = manager.getProcessMemoryInfo(intArrayOf(child.pid)).single().totalPss
        val visibleMs = now()-opened
        click("recapToggle")
        until("release preview",5_000L) {
            !lease.alive() && !LiveCaptions.activeFor(id) &&
                evaluate("!document.querySelector('#live-caption')") == "true"
        }
        analyzer.restoreMultilingual(id,visibleMs,pss)
        report("caption-closed")
    }

    private fun recreate(id: String) {
        screen.recreate()
        ready()
        check(id == Capture.id && Capture.status == "recording")
        check(evaluate("JSON.parse(AtlasNative.call(JSON.stringify({action:'state'}))).status==='recording'") == "true")
        recreated++
        report("recreated")
    }

    private fun lockUntil(id: String, deadline: Long) {
        device("input keyevent KEYCODE_SLEEP")
        until("screen off and keyguard") { !power.isInteractive && guard.isKeyguardLocked }
        sleepStart = elapsed()
        sleepCursor = Capture.elapsedMs
        report("sleep")
        observe(id,true,deadline)
        lockedMs += elapsed()-sleepStart
        mediaWhileLocked += Capture.elapsedMs-sleepCursor
        sleepStart = -1L
        wake()
        report("awake")
        recreate(id)
    }

    /** Decode short samples of the actual saved AAC. A timer advancing on silence cannot pass. */
    private fun tone(segment: Segment): Int {
        val bytes = segment.file.readBytes()
        val codec = MediaCodec.createDecoderByType(MediaFormat.MIMETYPE_AUDIO_AAC)
        var positive = false
        var cycles = 0
        var seen = 0
        var count = 0
        var energy = 0.0
        val info = MediaCodec.BufferInfo()
        try {
            val format = MediaFormat.createAudioFormat(MediaFormat.MIMETYPE_AUDIO_AAC,Adts.RATE,1)
            format.setByteBuffer("csd-0",ByteBuffer.wrap(byteArrayOf(0x13,0x08)))
            codec.configure(format,null,null,0)
            codec.start()
            var cursor = 0
            var sent = 0
            val deadline = now()+10_000
            while (count < Adts.RATE*2) {
                check(now() < deadline) { "Decoder stalled" }
                val input = codec.dequeueInputBuffer(5_000)
                if (input >= 0) {
                    val size = Adts.size(bytes,cursor)
                    check(size > Adts.HEADER)
                    checkNotNull(codec.getInputBuffer(input)).apply {
                        clear()
                        put(bytes,cursor+Adts.HEADER,size-Adts.HEADER)
                    }
                    codec.queueInputBuffer(input,0,size-Adts.HEADER,
                        sent * Adts.SAMPLES * 1_000_000L / Adts.RATE,0)
                    cursor += size
                    sent++
                }
                val output = codec.dequeueOutputBuffer(info,5_000)
                if (output >= 0) {
                    try {
                        val pcm = checkNotNull(codec.getOutputBuffer(output)).order(ByteOrder.LITTLE_ENDIAN)
                        for (i in info.offset until info.offset+info.size step 2) {
                            val value = pcm.getShort(i).toInt()
                            if (seen++ < Adts.RATE / 2) continue
                            if (value > 64 && !positive) { positive = true; cycles++ }
                            if (value < -64) positive = false
                            energy += value.toDouble()*value
                            count++
                        }
                    } finally {
                        codec.releaseOutputBuffer(output,false)
                    }
                }
            }
        } finally {
            runCatching { codec.stop() }
            codec.release()
        }
        val frequency = cycles * Adts.RATE / count
        val rms = sqrt(energy/count).toInt()
        report("tone",JSONObject().put("estimatedHz",frequency).put("rms",rms).put("offsetMs",segment.offsetMs))
        check(frequency in 940..1050 && rms > 64) { "Tone mismatch in saved audio" }
        return frequency
    }

    @Test fun foregroundMicAcrossLocks() {
        val args = InstrumentationRegistry.getArguments()
        val source = args.getString("isolatedMic")
        assumeTrue(source in setOf("synthetic-997","synthetic-english","synthetic-chirp"))
        val selection = args.getString("micRate") ?: "auto"
        check(selection in setOf("auto","48000","44100"))
        val rate = selection.toIntOrNull()
        val seconds = args.getString("micSeconds")?.toLong() ?: error("Missing duration")
        val pressure = if (source == "synthetic-chirp") {
            check(seconds == 120L)
            PressureSession(ctx,checkNotNull(args.getString("micTrial")))
        } else null
        if (source == "synthetic-english") {
            val period = checkNotNull(args.getString("micWindow")).toInt()
            speech = LockedInference(ctx,seconds,period,args.getString("micReview") == "true",
                args.getString("micQuiet") == "true",args.getString("micCaptions") == "true",
                args.getString("micBacklog") == "true")
        } else check(seconds in setOf(120L,3600L,14_400L))
        check(Build.HARDWARE in setOf("ranchu","goldfish") || Build.MODEL.contains("sdk_gphone"))
        check(!guard.isDeviceSecure && InputFactory.synthetic == null && Archive.list(ctx).length() == 0)
        check(!Integration.enabled(ctx) && AudioBackup.scope(ctx) == null)
        check(!granted(Manifest.permission.RECORD_AUDIO) && !granted(Manifest.permission.POST_NOTIFICATIONS))
        screen = openTestScreen()
        var session: String? = null
        try {
            check(InputFactory.requiredRate == null)
            InputFactory.requiredRate = rate
            pressure?.prepare()
            ready()
            speech?.let { analysis ->
                analysis.prepare()
                until("model installation",480_000) { analysis.ready() }
                if (analysis.review) {
                    analysis.prepareReview()
                    until("acoustic model installation",420_000) { analysis.reviewReady() }
                }
                if (analysis.captions) {
                    analysis.prepareCaptions()
                    until("caption model installation",420_000) { analysis.captionsReady() }
                    Capture.changed()
                }
                report("installed")
            }
            check(evaluate("JSON.parse(AtlasNative.call(JSON.stringify({action:'start'}))).ok") == "false")
            click("record")
            until("explicit in-app consent") { evaluate("!!document.querySelector('[data-act=start]')") == "true" }
            check(Capture.status == "idle" && !granted(Manifest.permission.RECORD_AUDIO))
            report("consent")
            click("start")
            authorize()
            until("microphone foreground service") { Capture.status == "recording" && foreground() }
            val id = checkNotNull(Capture.id)
            session = id
            began = now()
            lastProgress = now()
            val target = seconds*1000
            pressure?.signal(id)
            speech?.let { analyzer ->
                analyzer.signal()
                if (analyzer.captions) exerciseCaptions(id,analyzer)
            }
            observe(id,false,8_000)
            check(nonzero > 0) { "No synthetic source reached AudioRecord" }
            recreate(id)
            // Finish the last lock just before stopping. Otherwise an automatic display timeout
            // can hide the visible stop control during an hour-scale final unlocked interval.
            val locks = if (seconds >= 10_800L) listOf(target/20,target*15/100,target/4,target/2,
                target*9/10,target-8_000L) else listOf(target*35/100,target*67/100,target-8_000L)
            locks.forEach { deadline -> lockUntil(id,deadline) }
            observe(id,false,target)
            if (!power.isInteractive || guard.isKeyguardLocked) wake()
            click("record")
            click("stop")
            val wall = elapsed()
            speech?.stop()
            until("finalize") { Capture.status == "idle" && !foreground() }
            val audit = AudioIntegrity.audit(ctx,id)
            check(audit.getString("state") == "verified")
            val signal = audit.getJSONObject("inputSignal")
            report("input",JSONObject().put("inputSignal",signal).put("selectedRate",selection))
            if (rate != null) {
                val observed = signal.getJSONArray("sourceRatesHz")
                check(observed.length() == 1 && observed.getInt(0) == rate)
                check(signal.getLong("convertedSamples") == signal.getLong("inputSamples"))
            }
            val segments = Archive.segments(ctx,id)
            val duration = audit.getLong("durationMs")
            val values = JSONObject().put("recordingWallMs",wall).put("durationMs",duration)
                .put("driftMs",duration-wall).put("segments",segments.size)
                .put("frameGaps",audit.getInt("gaps")).put("bytes",segments.sumOf { it.file.length() })
                .put("signalWarnings",audit.optInt("signalWarnings"))
            val analyzer = speech
            if (pressure != null) {
                report("sealed",JSONObject(values.toString()))
                pressure.measure(segments,signal,values)
            } else if (analyzer == null) {
                val full = segments.filter { it.durationMs >= 6_000 }
                check(full.size >= 3)
                val probes = when (seconds) {
                    14_400L -> 25
                    3600L -> 13
                    else -> 3
                }
                check(full.size >= probes)
                repeat(probes) { i -> tone(full[i*(full.size-1)/(probes-1)]) }
            } else {
                report("sealed",JSONObject(values.toString()))
                until("analysis drain",900_000) { analyzer.drained(id,segments,duration) }
                analyzer.measure(id,segments,values)
            }
            report("verified",values)
            check(recreated == locks.size+1 && lockedMs >= target*6/10 && mediaWhileLocked >= lockedMs*9/10)
            if (pressure != null) {
                pressure.verify(values)
                check(nonzero >= previews*6/10) { "Insufficient numbered signal" }
            } else {
                check(abs(duration-wall) <= 1000 + wall/40) { "Excessive media clock drift" }
                if (analyzer == null) check(nonzero >= previews*9/10) { "Insufficient signal continuity" }
            }
            if (analyzer != null) {
                check(values.getInt("lockedCompletions") > 0 && values.getInt("lockedEvidenceRows") > 0)
                check(values.getInt("signalPairsMatched") == values.getInt("signalPairs"))
                val scores = values.getJSONObject("scores")
                check(scores.getInt("matchedTokens") > 0)
                if (analyzer.review) {
                    check(scores.getInt("reviewedRows") > 0)
                    if (analyzer.quiet || analyzer.captions) {
                        check(!values.getBoolean("reviewFallback"))
                        check(scores.getInt("fallbackRows") == 0)
                        check(scores.getInt("reviewedRows") == scores.getInt("evidenceRows"))
                    }
                }
            }
            report("passed",values)
        } finally {
            if (!power.isInteractive || guard.isKeyguardLocked) runCatching { wake() }
            Capture.command("stop")
            until("cleanup") { Capture.status == "idle" }
            pressure?.close()
            InputFactory.requiredRate = null
            speech?.close()
            session?.let { if (Archive.dir(ctx,it).exists()) Archive.delete(ctx,it) }
            screen.finishTestScreen()
        }
    }
}
