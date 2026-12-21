package org.chronicleatlas.app

import android.content.Context
import android.content.Intent
import android.os.Build
import android.os.Bundle
import android.os.Process
import android.os.SystemClock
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
import java.io.File
import java.nio.ByteBuffer
import java.util.UUID
import java.util.concurrent.CountDownLatch
import java.util.concurrent.TimeUnit
import kotlin.math.ceil

/** Runs only on a fresh disposable emulator. The metadata fixtures contain no transcript or audio. */
@RunWith(AndroidJUnit4::class)
@SdkSuppress(minSdkVersion=33)
class CatalogTest {
    private val ctx get() = ApplicationProvider.getApplicationContext<Context>()
    private val args get() = InstrumentationRegistry.getArguments()
    private val count get() = checkNotNull(args.getString("catalogSize")).toInt()
    private val marker get() = File(ctx.filesDir,"catalog-suite")
    private lateinit var screen: ActivityScenario<MainActivity>
    private var revision = ""
    private var startupMs = 0L
    private val now get() = SystemClock.elapsedRealtime()
    private fun id(n: Int) = UUID.nameUUIDFromBytes("seed-$n".toByteArray()).toString()
    private fun folder(n: Int) = Archive.dir(ctx,id(n))
    private fun metadata(n: Int) = File(folder(n),"session.json")

    private fun report(stage: String, extra: JSONObject = JSONObject()) {
        val runtime = Runtime.getRuntime()
        val row = extra.put("stage",stage).put("sessions",count).put("startupMs",startupMs)
            .put("heapBytes",runtime.totalMemory()-runtime.freeMemory())
            .put("freeBytes",ctx.filesDir.usableSpace).put("savedMs",Capture.savedMs)
            .put("supportsRevision",revision.isNotEmpty())
        InstrumentationRegistry.getInstrumentation().sendStatus(2,Bundle().apply {
            putString("stream","AtlasCatalog $row\n")
        })
    }

    private fun waitFor(test: () -> Boolean) {
        val deadline = now+60_000
        while (!test()) {
            check(now < deadline)
            Thread.sleep(100)
        }
    }

    private fun js(script: String): String {
        val done = CountDownLatch(1)
        var value = "false"
        screen.onActivity { host ->
            val web = host.window.decorView.findViewWithTag<WebView>("atlas-shell")
            if (web == null) done.countDown()
            else web.evaluateJavascript(script) {
                value = it ?: "false"
                done.countDown()
            }
        }
        check(done.await(45,TimeUnit.SECONDS))
        return value
    }

    private fun open() {
        val start = now
        screen = openTestScreen()
        waitFor { js("Boolean(window.AtlasNative && typeof window.atlasEvent === 'function')") == "true" }
        startupMs = now-start
    }

    /** Exercise the actual WebView bridge, including parsing, without copying rows into test logs. */
    private fun request(expected: Int, focus: String = id(0), force: Boolean = false,
                        old: String = revision): JSONObject {
        val request = JSONObject().put("action","list").put("refresh",force).put("since",old)
        val before = SystemClock.elapsedRealtimeNanos()
        val row = JSONObject(js("""
            (() => {
              const raw = AtlasNative.call(JSON.stringify($request));
              const r = JSON.parse(raw);
              if (!r.ok) return {error:true};
              const full = Array.isArray(r.sessions);
              if (full) window.benchRows = new Map(r.sessions.map(x => [x.id,x]));
              else if (Array.isArray(r.changes) && Array.isArray(r.removed)) {
                for (const key of r.removed) window.benchRows.delete(key);
                for (const item of r.changes) window.benchRows.set(item.id,item);
              } else if (!r.unchanged) return {error:true};
              const target = window.benchRows.get("$focus");
              return {count:window.benchRows.size, bytes:raw.length, full, revision:r.revision||'',
                unchanged:r.unchanged===true, present:!!target, durationMs:target?.durationMs??-1,
                status:target?.status||'', recovered:target?.recovered===true};
            })()
        """.trimIndent()))
        val elapsed = (SystemClock.elapsedRealtimeNanos()-before)/1000
        check(!row.has("error") && row.getInt("count") == expected) { "Catalog count mismatch" }
        revision = row.getString("revision")
        if (force) check(row.getBoolean("full"))
        return row.put("bridgeUs",elapsed)
    }

    private fun seed() {
        check(!marker.exists() && Archive.list(ctx).length() == 0)
        val end = System.currentTimeMillis()-120_000
        for (i in 0 until count) {
            val time = end-i*3_600_000L
            val row = JSONObject().put("id",id(i)).put("startedAt",time).put("endedAt",time+60_000)
                .put("durationMs",60_000).put("bytes",360_001).put("segments",2)
                .put("segmentSeconds",30).put("bitrateKbps",48).put("retentionDays",0)
                .put("recovered",false).put("status","completed").put("stopReason","completed")
                .put("signalWarnings",0).put("routeChanges",0).put("sealedDigests",2)
                .put("inputSignal",InputSignal().apply { submit(1_440_000,false,false,true) }.snapshot(false))
            check(folder(i).mkdirs())
            metadata(i).writeText(row.toString())
        }
        // One structurally valid test frame lets ordinary recovery rebuild damaged metadata.
        val bytes = ByteArray(11)
        Adts.header(bytes,4)
        File(folder(3),"0000000000000000_${end-3*3600000}.aac").writeBytes(bytes)
        report("seeded")
    }

    private class Pcm : AudioInput {
        override fun start() {}
        override fun read(buffer: ByteBuffer, length: Int): Int {
            Thread.sleep(30)
            for (i in 0 until length step 2) buffer.putShort(i,(if (i%128 < 64) 3000 else -3000).toShort())
            return length
        }
        override fun stop() {}
        override fun release() {}
    }

    private fun measure(changing: Boolean) {
        val us = mutableListOf<Long>()
        var bytes = 0L
        var full = 0
        var unchanged = 0
        val cpu = Process.getElapsedCpuTime()
        val start = now
        val row = checkNotNull(Archive.read(folder(0)))
        repeat(20) { i ->
            if (changing) Archive.write(folder(0),row.put("durationMs",60_001+i))
            val result = request(count+1)
            check(result.getInt("durationMs") == if (changing) 60_001+i else 60_000)
            check(Capture.status == "recording")
            us.add(result.getLong("bridgeUs"))
            bytes += result.getLong("bytes")
            if (result.getBoolean("full")) full++
            if (result.getBoolean("unchanged")) unchanged++
        }
        val wall = now-start
        fun pct(q: Double) = us.sorted()[ceil(q*us.size).toInt()-1]
        report(if (changing) "edits" else "stable",JSONObject().put("trials",us.size)
            .put("fullResponses",full).put("unchangedResponses",unchanged).put("totalAsciiBytes",bytes).put("wallMs",wall)
            .put("processCpuMs",Process.getElapsedCpuTime()-cpu)
            .put("bridgeP50Us",pct(0.5)).put("bridgeP95Us",pct(0.95)).put("bridgeMaxUs",us.maxOrNull()))
        check(revision.isNotEmpty() && full == 0)
        if (changing) check(unchanged == 0) else check(unchanged > 0)
    }

    private fun baseline() {
        seed()
        open()
        val fresh = request(count,force=true)
        report("forced",JSONObject().put("bridgeUs",fresh.getLong("bridgeUs")).put("asciiBytes",fresh.getLong("bytes")))
        Archive.configure(ctx,JSONObject().put("segmentSeconds",10))
        InputFactory.synthetic = { Pcm() }
        try {
            screen.onActivity {
                check(Capture.begin())
                it.startForegroundService(Intent(it,RecorderService::class.java).setAction("start"))
            }
            waitFor { Capture.status == "recording" }
            val active = checkNotNull(Capture.id)
            check(request(count+1,active).getString("status") == "recording")
            measure(false)
            measure(true)
            waitFor { Capture.savedMs > 10000 }
            check(request(count+1,active).getLong("durationMs") > 0)
            check(Capture.command("pause"))
            waitFor { Capture.status == "paused" }
            check(request(count+1,active).getString("status") == "paused")
            check(Capture.command("stop"))
            waitFor { Capture.status == "idle" }
            check(request(count+1,active).getString("status") == "completed")
        } finally {
            Capture.command("stop")
            waitFor { Capture.status == "idle" }
            InputFactory.synthetic = null
        }
        Archive.delete(ctx,id(1))
        check(!request(count,id(1)).getBoolean("present"))
        val old = checkNotNull(Archive.read(folder(2))).put("retentionDays",1)
            .put("startedAt",System.currentTimeMillis()-2*86400000L)
        Archive.write(folder(2),old)
        Archive.maintain(ctx)
        check(!request(count-1,id(2)).getBoolean("present"))
        metadata(3).writeText("{")
        check(!request(count-2,id(3),force=true).getBoolean("present"))
        Archive.maintain(ctx)
        check(request(count-1,id(3)).getBoolean("recovered"))
        check(request(count-1,old="old-process").getBoolean("full"))
        marker.writeText(revision)
        report("ready-to-reboot")
    }

    private fun verifyAfterReboot() {
        check(marker.isFile)
        open()
        val prior = marker.readText()
        val row = request(count-1,id(3),old=prior)
        check(row.getBoolean("full") && row.getBoolean("recovered"))
        if (prior.isNotEmpty()) check(revision.isNotEmpty() && prior != revision)
        check(!request(count-1,id(1)).getBoolean("present") && !request(count-1,id(2)).getBoolean("present"))
        check(request(count-1).getInt("durationMs") == 60_020)
        check(Capture.status == "idle" && Capture.id == null)
        report("reboot-passed")
    }

    @Test fun exerciseSyntheticCatalog() {
        assumeTrue(args.getString("catalog") == "synthetic-metadata")
        check(Build.HARDWARE in setOf("ranchu","goldfish") || Build.MODEL.contains("sdk_gphone"))
        check(count in setOf(100,1000,3000) && !Integration.enabled(ctx) && AudioBackup.scope(ctx) == null)
        try {
            when (args.getString("catalogPhase")) {
                "create" -> baseline()
                "verify" -> verifyAfterReboot()
                else -> error("Unknown test phase")
            }
        } finally {
            if (::screen.isInitialized) screen.finishTestScreen()
        }
    }
}
