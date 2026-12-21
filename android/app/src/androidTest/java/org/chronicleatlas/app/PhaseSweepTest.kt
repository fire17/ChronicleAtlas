package org.chronicleatlas.app

import android.Manifest
import android.content.Context
import android.content.Intent
import android.os.Build
import android.os.Bundle
import android.os.Debug
import android.os.Process
import android.os.SystemClock
import androidx.test.core.app.ApplicationProvider
import androidx.test.ext.junit.runners.AndroidJUnit4
import androidx.test.filters.SdkSuppress
import androidx.test.platform.app.InstrumentationRegistry
import androidx.test.rule.GrantPermissionRule
import org.json.JSONArray
import org.json.JSONObject
import org.junit.Assume.assumeTrue
import org.junit.Rule
import org.junit.Test
import org.junit.runner.RunWith
import java.util.Locale
import java.util.zip.CRC32

/** Opt-in benchmark. The production recorder never sees the experimental segmentation policy. */
@RunWith(AndroidJUnit4::class)
@SdkSuppress(minSdkVersion=33)
class PhaseSweepTest {
    @get:Rule val permission: GrantPermissionRule = GrantPermissionRule.grant(
        Manifest.permission.RECORD_AUDIO,Manifest.permission.POST_NOTIFICATIONS)
    private val ctx get() = ApplicationProvider.getApplicationContext<Context>()
    private val args get() = InstrumentationRegistry.getArguments()
    private val db get() = Integration.db(ctx).readableDatabase
    private lateinit var host: MainActivity
    private lateinit var source: PhaseSource
    private val sessions = mutableListOf<String>()
    private val token = Regex("[a-z]+")
    private fun now() = SystemClock.elapsedRealtime()
    private fun call(action: String) =
        checkNotNull(Integration.call(host,JSONObject().put("action",action))).also { check(it.getBoolean("ok")) }

    private fun report(stage: String, data: JSONObject) {
        data.put("stage",stage)
        InstrumentationRegistry.getInstrumentation().sendStatus(2,Bundle().apply {
            putString("stream","AtlasPhase $data\n")
        })
    }

    private fun until(phase: String, seconds: Int, test: () -> Boolean) {
        val expires = now()+seconds*1000L
        while (!test()) {
            check(now() < expires) { "Timeout during $phase" }
            Thread.sleep(100)
        }
    }

    private fun capture(): List<Segment> {
        check(!Integration.enabled(ctx) && Capture.status == "idle" && InputFactory.synthetic == null)
        val started = now()
        InputFactory.synthetic = { source }
        try {
            InstrumentationRegistry.getInstrumentation().runOnMainSync {
                check(Capture.begin())
                host.startForegroundService(Intent(host,RecorderService::class.java).setAction("start"))
            }
            until("start",45) { Capture.status == "recording" }
            val id = checkNotNull(Capture.id)
            sessions.add(id)
            until("encoding",180) {
                check(Capture.status == "recording")
                source.position == source.total
            }
            check(Capture.command("stop"))
            until("stop",45) { Capture.status == "idle" }
            val audit = AudioIntegrity.audit(ctx,id)
            check(audit.getString("state") == "verified" && audit.getInt("gaps") == 0)
            check(audit.getJSONObject("inputSignal").getInt("inputSamples") == source.total)
            val parts = Archive.segments(ctx,id)
            val captured = now()-started
            val alignment = source.locate(parts)
            report("source",alignment.put("captureWallMs",captured).put("alignmentWallMs",now()-started-captured)
                .put("mediaMs",Adts.ms(source.totalFrames.toLong())).put("clipSamples",source.length)
                .put("splitSamples",source.split))
            return parts
        } finally {
            Capture.command("stop")
            until("capture cleanup",40) { Capture.status == "idle" }
            InputFactory.synthetic = null
        }
    }

    private fun replay(base: List<Segment>, seconds: Int, adaptive: Boolean): String {
        Archive.configure(ctx,JSONObject().put("segmentSeconds",seconds).put("bitrateKbps",48))
        val row = Archive.new(ctx)
        val writer = Journal(ctx,row)
        sessions.add(writer.id)
        val limit = writer.profile.segmentFrames
        try {
            var cut = SpeechCut(limit)
            var n = 0
            val original = CRC32()
            for ((frame,packet) in packets(base).take(source.totalFrames).withIndex()) {
                original.update(packet)
                writer.append(packet,packet.size,row.getLong("startedAt")+Adts.ms(frame.toLong()))
                n++
                // No future PCM is available to the policy. Reset on every actual seal.
                val close = if (adaptive) cut.shouldSeal(n,source.peaks[frame]) else n == limit
                if (close || (frame+1)%PhaseSource.FRAMES == 0) {
                    writer.seal()
                    n = 0
                    cut = SpeechCut(limit)
                }
            }
            writer.finish()
            check(writer.frames == source.totalFrames.toLong())
            val replayed = CRC32()
            for (part in Archive.segments(ctx,writer.id)) replayed.update(part.audio())
            check(original.value == replayed.value)
            return writer.id
        } finally {
            Capture.reset()
        }
    }

    private fun repeated(previous: List<String>, current: List<String>): Int {
        for (width in minOf(previous.size,current.size,16) downTo 1) {
            if (previous.takeLast(width) == current.take(width)) return width
        }
        return 0
    }

    private fun evaluate(id: String, index: Int, parts: List<Segment>, profile: String): JSONObject {
        val cell = source.cells[index]
        val start = Adts.ms(PhaseSource.FRAMES.toLong()*index)
        val end = Adts.ms(PhaseSource.FRAMES.toLong()*(index+1))
        check(parts.first().offsetMs == start && parts.last().offsetMs+parts.last().durationMs == end)
        val origin = source.origin(index)*1000L/Adts.RATE
        val finished = (source.origin(index)+source.length)*1000L/Adts.RATE
        val scorer = PacedScores(1,PhaseSource.SAMPLES.toLong(),cell.lead,source.split.toLong(),true,
            recordedOriginsMs=longArrayOf(origin),fixtureSamples=source.length,
            windows=parts.map { it.offsetMs until it.offsetMs+it.durationMs })
        val words = List(parts.size) { mutableListOf<String>() }
        val query = "SELECT payload FROM evidence WHERE s=? AND pos>=? AND pos<? ORDER BY pos"
        db.rawQuery(query,arrayOf(id,start.toString(),end.toString())).use { rows ->
            while (rows.moveToNext()) {
                val item = JSONObject(rows.getString(0))
                check(!item.getBoolean("verified") && item.getString("sessionId") == id)
                val begin = item.getLong("start_ms")
                val until = item.getLong("end_ms")
                val number = parts.indexOfLast { it.offsetMs <= begin }
                val segment = parts[number]
                check(begin < until && until <= segment.offsetMs+segment.durationMs)
                check(item.getLong("startedAt") == segment.startedAt+begin-segment.offsetMs)
                check(item.getLong("endAt") == segment.startedAt+until-segment.offsetMs)
                scorer.add(item,number)
                words[number].addAll(token.findAll(item.getString("text").lowercase(Locale.ROOT)).map { it.value })
            }
        }
        val cuts = JSONArray()
        var duplicate = 0
        var split = 0
        var active20 = 0
        var active100 = 0
        for (i in 1 until parts.size) {
            val boundary = source.cut(index,parts[i].startFrame)
            val count = repeated(words[i-1],words[i])
            duplicate += count
            if (boundary.getString("region") in setOf("first","second","gap")) split++
            if (boundary.getBoolean("active20")) active20++
            if (boundary.getBoolean("active100")) active100++
            cuts.put(boundary.put("repeatedBoundaryWords",count))
        }
        val owner = parts.first { it.offsetMs+it.durationMs >= finished }
        val wait = owner.offsetMs+owner.durationMs-finished
        val score = scorer.summary(allowEmpty=true)
        if (profile.startsWith("fixed")) {
            val expected = cell.name in setOf("first","second","gap") ||
                (cell.name == "lead-8000" && profile == "fixed-10")
            check(split == if (expected) 1 else 0) { "Unexpected fixed phase geometry in $profile and ${cell.name}" }
        }
        return score.put("profile",profile).put("cell",cell.name).put("leadSamples",cell.lead)
            .put("expectedEndToSealMs",wait).put("segments",parts.size).put("cuts",cuts)
            .put("splitCount",split).put("active20",active20).put("active100",active100)
            .put("wordsPerSegment",JSONArray(words.map { it.size })).put("repeatedBoundaryWords",duplicate)
    }

    private fun measure(base: List<Segment>, seconds: Int, adaptive: Boolean, decoderOnly: Boolean) {
        val profile = (if (adaptive) "early" else "fixed")+"-$seconds"
        val began = now()
        val cpu = Process.getElapsedCpuTime()
        val id = replay(base,seconds,adaptive)
        val parts = Archive.segments(ctx,id)
        val ready = now()
        val audit = AudioIntegrity.audit(ctx,id)
        check(audit.getString("state") == "verified" && audit.getInt("gaps") == 0)
        check(audit.getLong("durationMs") == Adts.ms(source.totalFrames.toLong()))
        if (decoderOnly) {
            check(!Integration.enabled(ctx))
            DecoderStudy(source,::report).measure(profile,parts)
            Archive.delete(ctx,id)
            return
        }
        var peak = 0L
        var pending = 0
        var last = 0L
        until("processing $profile",750) {
            check(call("engine").getString("state") == "ready")
            peak = maxOf(peak,Debug.getNativeHeapAllocatedSize())
            val counts = "SELECT count(*),sum(done=1),sum(done=2) FROM segments WHERE s=?"
            db.rawQuery(counts,arrayOf(id)).use { result ->
                check(result.moveToFirst() && result.getInt(2) == 0)
                val queued = result.getInt(0)
                val done = result.getInt(1)
                pending = maxOf(pending,queued-done)
                if (now()-last >= 20000) {
                    report("processing",JSONObject().put("profile",profile).put("elapsedMs",now()-began)
                        .put("queued",queued).put("done",done).put("segments",parts.size))
                    last = now()
                }
                done == parts.size
            }
        }
        val ended = now()
        val cpuMs = Process.getElapsedCpuTime()-cpu
        val rows = source.cells.indices.map { index ->
            val selected = parts.filter { (it.startFrame/PhaseSource.FRAMES).toInt() == index }
            evaluate(id,index,selected,profile).also { report("cell",it) }
        }
        fun sum(key: String) = rows.sumOf { it.getInt(key) }
        check(sum("heardTokens") > 0)
        val summary = JSONObject().put("profile",profile).put("mediaMs",audit.getLong("durationMs"))
            .put("segments",parts.size).put("identicalPackets",true).put("frameGaps",audit.getInt("gaps"))
            .put("journalMs",ready-began).put("wallMs",ended-began).put("processCpuMs",cpuMs)
            .put("peakPending",pending).put("peakNativeBytes",peak)
            .put("silentTokens",rows.sumOf { it.getJSONObject("silence").getInt("silentWindowTokens") })
            .put("insertionCount",rows.sumOf { it.getJSONObject("edits").getInt("insertions") })
            .put("omissionCount",rows.sumOf { it.getJSONObject("edits").getInt("omissions") })
            .put("substitutionCount",rows.sumOf { it.getJSONObject("edits").getInt("substitutions") })
        for (key in listOf("referenceTokens","tokenEdits","matchedTokens","splitCount","active20",
            "active100","repeatedBoundaryWords","timedTokens","heardTokens")) summary.put(key,sum(key))
        report("profile",summary)
        Archive.delete(ctx,id)
    }

    @Test fun sweep() {
        assumeTrue(args.getString("phaseSweep") == "synthetic")
        check(Build.HARDWARE in setOf("ranchu","goldfish") || Build.MODEL.contains("sdk_gphone"))
        check(AudioBackup.scope(ctx) == null && !Integration.enabled(ctx) && Archive.list(ctx).length() == 0)
        val mode = args.getString("phaseMode") ?: "both"
        check(mode in setOf("fixed","both","early"))
        val windows = when (args.getString("phaseWindow") ?: "both") {
            "both" -> listOf(10,30)
            "10" -> listOf(10)
            "30" -> listOf(30)
            else -> error("Unsupported window")
        }
        source = PhaseSource(ctx)
        val screen = openTestScreen()
        try {
            screen.onActivity { host = it }
            val base = capture()
            val study = args.getString("phaseStudy") ?: "inference"
            check(study in setOf("decoder","inference","review"))
            val prepared = linkedMapOf<String,String>()
            if (study == "review") {
                check(ReviewPack.supported(ctx))
                // Prepare all synthetic sessions while analysis is disabled so no ordinary job
                // can consume these windows or compete with the service timing experiment.
                for (seconds in windows) {
                    if (mode != "early") prepared["fixed-$seconds"] = replay(base,seconds,false)
                    if (mode != "fixed") prepared["early-$seconds"] = replay(base,seconds,true)
                }
            }
            if (study != "decoder") {
                call("installEngine")
                until("installation",480) {
                    val state = call("engine").getString("state")
                    check(state != "error")
                    state == "ready"
                }
            }
            if (study == "review") {
                val request = JSONObject().put("action","installReview").put("consent",true)
                check(checkNotNull(Integration.call(host,request)).getBoolean("ok"))
                until("acoustic model",480) {
                    val state = call("engine").getString("reviewState")
                    check(state != "error")
                    state == "ready"
                }
                for ((profile,id) in prepared) {
                    val audit = AudioIntegrity.audit(ctx,id)
                    check(audit.getString("state") == "verified" && audit.getInt("gaps") == 0)
                    ReviewGateStudy(ctx,::report).measure(profile,id,Archive.segments(ctx,id))
                }
            } else for (seconds in windows) {
                if (mode != "early") measure(base,seconds,false,study == "decoder")
                if (mode != "fixed") measure(base,seconds,true,study == "decoder")
            }
            report("passed",JSONObject().put("study",study).put("mode",mode).put("windows",JSONArray(windows)))
        } finally {
            if (Integration.enabled(ctx)) call("removeEngine")
            sessions.forEach { if (Archive.dir(ctx,it).isDirectory) Archive.delete(ctx,it) }
            screen.finishTestScreen()
        }
    }
}
