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
import androidx.work.WorkManager
import org.json.JSONObject
import org.junit.Assume.assumeTrue
import org.junit.Rule
import org.junit.Test
import org.junit.runner.RunWith
import java.nio.ByteBuffer
import java.nio.ByteOrder
import java.util.concurrent.TimeUnit
import kotlin.math.abs

/** Isolated WorkManager starts on actual AAC. Report aggregate results only. */
@RunWith(AndroidJUnit4::class)
@SdkSuppress(minSdkVersion=33)
class SilentWorkerTest {
    @get:Rule val permission: GrantPermissionRule = GrantPermissionRule.grant(
        Manifest.permission.RECORD_AUDIO,Manifest.permission.POST_NOTIFICATIONS)
    private val ctx get() = ApplicationProvider.getApplicationContext<Context>()
    private val manager get() = WorkManager.getInstance(ctx)
    private val sql get() = Integration.db(ctx).readableDatabase
    private lateinit var host: MainActivity
    private val sessions = mutableListOf<String>()
    private val cases = mutableListOf<Case>()
    private fun now() = SystemClock.elapsedRealtime()
    private fun idle(name: String) =
        manager.getWorkInfosForUniqueWork(name).get(15,TimeUnit.SECONDS).all { it.state.isFinished }

    private fun report(stage: String, data: JSONObject) {
        data.put("stage",stage)
        InstrumentationRegistry.getInstrumentation().sendStatus(2,Bundle().apply {
            putString("stream","AtlasPhase $data\n")
        })
    }
    private fun call(action: String) =
        checkNotNull(Integration.call(host,JSONObject().put("action",action))).also { check(it.getBoolean("ok")) }

    private fun until(seconds: Int, condition: () -> Boolean) {
        val end = now()+seconds*1000L
        while (!condition()) {
            check(now() < end) { "Worker fixture timed out" }
            Thread.sleep(40)
        }
    }

    private class Scale(ctx: Context) : AudioInput {
        // Select controls after encoding and decoding. Quiet clips can be quantized to zero.
        val levels = listOf(0,4,12,18,23,26,28,30,32,35,38,42,48,60,85,128,256,24000)
        val frames = RecordingProfile(10,48).segmentFrames
        private val bytes = ctx.assets.open("pace.pcm").use { it.readBytes() }
        private val pcm = ShortArray(bytes.size/2).also {
            ByteBuffer.wrap(bytes).order(ByteOrder.LITTLE_ENDIAN).asShortBuffer().get(it)
        }
        private val max = pcm.maxOf { abs(it.toInt()) }
        private val stride = frames*Adts.SAMPLES
        val total = levels.size*stride
        @Volatile var submitted = 0
        init { check(max > 0 && pcm.size+Adts.RATE/2 < stride) }
        override fun start() {}
        override fun stop() {}
        override fun release() {}
        override fun read(buffer: ByteBuffer, length: Int): Int {
            if (submitted >= total) return 0
            check(length == Adts.SAMPLES*2)
            val scale = levels[submitted/stride]
            val base = submitted%stride-Adts.RATE/4
            buffer.order(ByteOrder.LITTLE_ENDIAN)
            for (i in 0 until Adts.SAMPLES) {
                val at = base+i
                val value = if (at in pcm.indices) pcm[at].toInt()*scale/max else 0
                buffer.putShort(value.toShort())
            }
            submitted += Adts.SAMPLES
            return Adts.SAMPLES*2
        }
    }

    private data class Source(val packets: List<ByteArray>, val peak: Float, val loudFrame: Int)
    private data class Case(val name: String, val chunk: Chunk, val active: Boolean)

    private fun prepare(): List<Source> {
        Archive.configure(ctx,JSONObject().put("segmentSeconds",10).put("quietCuts",false).put("bitrateKbps",48))
        val input = Scale(ctx)
        InputFactory.synthetic = { input }
        try {
            InstrumentationRegistry.getInstrumentation().runOnMainSync {
                check(Capture.begin())
                host.startForegroundService(Intent(host,RecorderService::class.java).setAction("start"))
            }
            until(45) { Capture.status == "recording" }
            val id = checkNotNull(Capture.id)
            sessions.add(id)
            until(180) { input.submitted == input.total }
            check(Capture.command("stop"))
            until(45) { Capture.status == "idle" }
            val audit = AudioIntegrity.audit(ctx,id)
            check(audit.getString("state") == "verified" && audit.getInt("gaps") == 0)
            val parts = Archive.segments(ctx,id).take(input.levels.size)
            check(parts.size == input.levels.size && parts.all { it.frames == input.frames.toLong() })
            return parts.map { part ->
                val samples = pcm16k(part.file)
                try {
                    val peakIndex = samples.indices.maxBy { abs(samples[it]) }
                    Source(packets(listOf(part)).toList(),abs(samples[peakIndex]),
                        peakIndex*3/2/Adts.SAMPLES)
                } finally { samples.fill(0f) }
            }
        } finally {
            Capture.command("stop")
            until(45) { Capture.status == "idle" }
            InputFactory.synthetic = null
        }
    }

    private fun trial(name: String, payload: List<ByteArray>, active: Boolean) {
        check(idle(InferenceSchedule.NAME) && Integration.db(ctx).pending() == 0)
        val heap = Debug.getNativeHeapAllocatedSize()
        var peak = heap
        val cpu = Process.getElapsedCpuTime()
        val began = now()
        val row = Archive.new(ctx)
        val writer = Journal(ctx,row)
        sessions.add(writer.id)
        try {
            for ((i,packet) in payload.withIndex())
                writer.append(packet,packet.size,row.getLong("startedAt")+Adts.ms(i.toLong()))
            writer.finish()
        } finally { Capture.reset() }
        val part = Archive.segments(ctx,writer.id).single()
        val chunk = Chunk(writer.id,part.file,part.offsetMs,part.durationMs,part.startedAt)
        until(150) {
            peak = maxOf(peak,Debug.getNativeHeapAllocatedSize())
            val done = sql.rawQuery("SELECT done FROM segments WHERE s=?",arrayOf(writer.id)).use {
                if (!it.moveToFirst()) 0 else it.getInt(0)
            }
            check(done != 2 && !Integration.prefs(ctx).contains("failure"))
            done == 1 && idle(InferenceSchedule.NAME)
        }
        val elapsed = now()-began
        val cost = Process.getElapsedCpuTime()-cpu
        cases.add(Case(name,chunk,active))
        val samples = pcm16k(part.file)
        try {
            check(speechInputEligible(samples) == active)
            report("worker",JSONObject().put("case",name).put("eligible",active).put("samples",samples.size)
                .put("maxAbs",samples.maxOf { abs(it) }.toDouble()).put("wallMs",elapsed)
                .put("cpuMs",cost).put("nativeHeapIncrease",peak-heap))
        } finally { samples.fill(0f) }
    }

    /** Compare in memory. The reference uses independent speaker indexes and the old cutoff. */
    private fun compare() {
        fun projection(row: JSONObject) = listOf("text","speaker","attribution","start_ms","end_ms",
            "startedAt","endAt","overlap","timing","words").map { row.optString(it) }
        var nonempty = 0
        var total = 0
        Inference(VoicePack(ctx).dir).use { reference ->
            for (case in cases) {
                val c = case.chunk
                val actual = mutableListOf<List<String>>()
                sql.rawQuery("SELECT payload FROM evidence WHERE s=? ORDER BY pos",arrayOf(c.session)).use {
                    while (it.moveToNext()) actual.add(projection(JSONObject(it.getString(0))))
                }
                val samples = pcm16k(c.file)
                val expected = try {
                    val excluded = samples.size < 3200 || samples.none { abs(it) > .001f }
                    check(excluded != case.active)
                    if (excluded) emptyList() else {
                        checkNotNull(reference.infer(c,VoiceIndex(),samples,null,false) { true })
                            .distinctBy { it.getLong("start_ms") }.sortedBy { it.getLong("start_ms") }
                            .map { projection(it) }
                    }
                } finally { samples.fill(0f) }
                val match = actual == expected
                report("reference",JSONObject().put("case",case.name).put("exact",match)
                    .put("rows",actual.size).put("referenceRows",expected.size))
                check(match) { "Worker evidence differs from reference in ${case.name}" }
                // All three above-threshold cases produced evidence on the baseline runner,
                // including the 213 ms and barely-above-level clips.
                check(actual.isNotEmpty() == case.active)
                if (actual.isNotEmpty()) nonempty++
                total += actual.size
            }
        }
        check(nonempty > 0)
        report("passed",JSONObject().put("study","gate").put("cases",cases.size)
            .put("matchedCases",cases.size).put("withEvidence",nonempty).put("totalRows",total))
    }

    @Test fun coldAndQuiet() {
        assumeTrue(InstrumentationRegistry.getArguments().getString("phaseSweep") == "synthetic")
        check(Build.HARDWARE in setOf("ranchu","goldfish") || Build.MODEL.contains("sdk_gphone"))
        check(AudioBackup.scope(ctx) == null && InputFactory.synthetic == null)
        check(!Integration.enabled(ctx) && Archive.list(ctx).length() == 0)
        val screen = openTestScreen()
        try {
            screen.onActivity { host = it }
            val inputs = prepare()
            val zero = inputs.first()
            val ordinary = inputs.last()
            val low = inputs.filter { it.peak <= .001f }.maxBy { it.peak }
            val high = inputs.filter { it.peak > .001f }.minBy { it.peak }
            check(zero.peak == 0f && low.peak > 0f && high.peak < .005f && ordinary.peak > .05f)
            val split = (ordinary.loudFrame-2).coerceIn(0,ordinary.packets.size-5)
            call("installEngine")
            until(480) {
                val state = call("engine").getString("state")
                check(state != "error")
                state == "ready" && idle("voicepack")
            }
            repeat(3) { trial("zero-first-$it",zero.packets,false) }
            trial("below-length",ordinary.packets.subList(split,split+4),false)
            trial("above-length",ordinary.packets.subList(split,split+5),true)
            trial("below-level",low.packets,false)
            trial("above-level",high.packets,true)
            trial("normal",ordinary.packets,true)
            repeat(2) { trial("zero-last-$it",zero.packets,false) }
            compare()
        } finally {
            if (Integration.enabled(ctx)) call("removeEngine")
            sessions.forEach { if (Archive.dir(ctx,it).exists()) Archive.delete(ctx,it) }
            screen.finishTestScreen()
        }
    }
}
