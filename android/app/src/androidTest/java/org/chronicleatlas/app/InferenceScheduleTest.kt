package org.chronicleatlas.app

import android.content.Context
import android.os.Build
import android.os.Bundle
import android.os.SystemClock
import androidx.test.core.app.ApplicationProvider
import androidx.test.ext.junit.runners.AndroidJUnit4
import androidx.test.platform.app.InstrumentationRegistry
import androidx.work.ExistingWorkPolicy
import androidx.work.OneTimeWorkRequest
import androidx.work.WorkInfo
import androidx.work.WorkManager
import org.json.JSONObject
import org.junit.Assume.assumeTrue
import org.junit.Test
import org.junit.runner.RunWith
import java.io.File
import java.util.concurrent.CountDownLatch
import java.util.concurrent.TimeUnit
import kotlin.concurrent.thread

/** No mic, no source text in output. Runs on an isolated AVD that is force-stopped between phases. */
@RunWith(AndroidJUnit4::class)
class InferenceScheduleTest {
    private val ctx get() = ApplicationProvider.getApplicationContext<Context>()
    private val args get() = InstrumentationRegistry.getArguments()
    private val manager get() = WorkManager.getInstance(ctx)
    private val ledger get() = Integration.db(ctx)
    private val seed get() = File(ctx.filesDir,"queue-seed")
    private val nonce get() = checkNotNull(args.getString("queueRun"))
    private lateinit var host: MainActivity
    private var maxUnfinished = 0
    private var largestHistory = 0
    private fun time() = SystemClock.elapsedRealtime()
    private fun jobs(): List<WorkInfo> {
        val jobs = manager.getWorkInfosForUniqueWork(InferenceSchedule.NAME).get(15,TimeUnit.SECONDS)
        val active = jobs.filterNot { it.state.isFinished }
        maxUnfinished = maxOf(maxUnfinished,active.size)
        largestHistory = maxOf(largestHistory,jobs.size)
        check(active.size <= 1 && active.none { it.state == WorkInfo.State.BLOCKED })
        return active
    }

    private fun report(stage: String, extra: JSONObject = JSONObject()) {
        val row = extra.put("stage",stage).put("pending",ledger.pending()).put("maxUnfinished",maxUnfinished)
            .put("largestHistory",largestHistory).put("enabled",Integration.enabled(ctx))
        InstrumentationRegistry.getInstrumentation().sendStatus(2,Bundle().apply {
            putString("stream","AtlasQueue $row\n")
        })
    }

    private fun waitFor(phase: String, seconds: Long = 180, test: () -> Boolean) {
        val expires = time()+seconds*1000
        while (!test()) {
            check(time() < expires) { "Timed out in $phase" }
            Thread.sleep(200)
        }
    }

    private fun call(action: String) =
        checkNotNull(Integration.call(host,JSONObject().put("action",action))).also { check(it.getBoolean("ok")) }

    private fun generate(): String {
        check(!Integration.enabled(ctx) && Capture.status == "idle")
        val pcm = ctx.assets.open("queue.aac").use { it.readBytes() }
        val row = Archive.new(ctx)
        val journal = Journal(ctx,row)
        try {
            var at = 0
            while (at < pcm.size) {
                val size = Adts.size(pcm,at)
                check(size > 0)
                journal.append(pcm.copyOfRange(at,at+size),size,row.getLong("startedAt")+Adts.ms(journal.frames))
                at += size
            }
            journal.finish()
            check(Archive.segments(ctx,journal.id).size == 1)
            return journal.id
        } finally {
            Capture.reset()
        }
    }

    private fun put(id: String) {
        val segment = Archive.segments(ctx,id).single()
        ledger.schedule(Chunk(id,segment.file,segment.offsetMs,segment.durationMs,segment.startedAt))
        check(ledger.pending() == 1)
    }

    private fun state(id: String) =
        ledger.readableDatabase.rawQuery("SELECT done FROM segments WHERE s=?",arrayOf(id)).use {
            check(it.moveToFirst())
            it.getInt(0)
        }

    private fun evidence(id: String) =
        ledger.readableDatabase.rawQuery("SELECT count(*) FROM evidence WHERE s=?",arrayOf(id)).use {
            check(it.moveToFirst())
            it.getInt(0)
        }

    private fun drained(id: String) {
        waitFor("drain") {
            val running = jobs()
            check(state(id) != 2)
            running.isEmpty() && state(id) == 1 && ledger.pending() == 0
        }
        check(evidence(id) > 0)
    }

    private fun withBarrier(test: (InferenceBarrier.Control) -> Unit) {
        check(jobs().isEmpty())
        val control = InferenceBarrier.Control()
        InferenceBarrier.control = control
        try {
            val request = OneTimeWorkRequest.Builder(InferenceBarrier::class.java).build()
            manager.enqueueUniqueWork(InferenceSchedule.NAME,ExistingWorkPolicy.KEEP,request)
                .result.get(15,TimeUnit.SECONDS)
            check(control.entered.await(45,TimeUnit.SECONDS))
            check(jobs().single().id == request.id)
            test(control)
        } finally {
            control.release()
            InferenceBarrier.control = null
        }
    }

    private fun beforeDeath(ids: List<String>) {
        call("installEngine")
        waitFor("voice installation",480) {
            val engine = call("engine")
            check(engine.getString("state") != "error")
            engine.getString("state") == "ready" && jobs().isEmpty()
        }
        withBarrier {
            put(ids[0])
            val start = time()
            val latch = CountDownLatch(8)
            repeat(8) {
                thread {
                    repeat(2500) { Integration.schedule(ctx) }
                    latch.countDown()
                }
            }
            check(latch.await(30,TimeUnit.SECONDS))
            check(jobs().single().state == WorkInfo.State.RUNNING && state(ids[0]) == 0)
            report("burst",JSONObject().put("signals",20000).put("signalWallMs",time()-start))
        }
        drained(ids[0])
        report("burst-drained")
        withBarrier { control ->
            control.finishBody.countDown()
            check(control.returning.await(10,TimeUnit.SECONDS))
            put(ids[1])
            Integration.schedule(ctx) // exactly one notification after the worker relinquished its claim
            Thread.sleep(1600)
            check(jobs().single().state == WorkInfo.State.RUNNING && state(ids[1]) == 0)
            report("late-commit")
        }
        drained(ids[1])
        check(largestHistory <= 1)
        report("late-drained")
        put(ids[2]) // simulate process death after commit, before the scheduler is signalled
        check(jobs().isEmpty())
        report("force-stop")
        Thread.sleep(45_000)
        error("Runner did not force-stop at the requested checkpoint")
    }

    private fun afterDeath(ids: List<String>) {
        check(Integration.enabled(ctx) && Capture.status == "idle")
        drained(ids[2])
        check(ids.take(3).all { state(it) == 1 && evidence(it) > 0 })
        report("restart-drained")
        withBarrier { control ->
            control.finishBody.countDown()
            check(control.returning.await(10,TimeUnit.SECONDS))
            put(ids[3])
            Integration.schedule(ctx)
            Thread.sleep(450)
            call("removeEngine")
        }
        waitFor("cancellation",30) { jobs().isEmpty() }
        repeat(1000) { Integration.schedule(ctx) }
        Thread.sleep(2500)
        check(!Integration.enabled(ctx) && call("engine").getString("state") == "absent")
        check(jobs().isEmpty() && state(ids[3]) == 0 && evidence(ids[3]) == 0)
        check(largestHistory <= 1)
        report("disabled")
        ids.forEach { Archive.delete(ctx,it) }
        check(ledger.pending() == 0)
        seed.delete()
        report("passed")
    }

    @Test fun processHandoff() {
        assumeTrue(args.getString("queueTest") == "synthetic")
        check(Build.HARDWARE in setOf("ranchu","goldfish") || Build.MODEL.contains("sdk_gphone"))
        check(nonce.matches(Regex("[0-9_]{3,50}")) && AudioBackup.scope(ctx) == null)
        val create = when (args.getString("queuePhase")) {
            "create" -> true
            "verify" -> false
            else -> error("Unknown phase")
        }
        val ids = if (create) {
            check(!seed.exists() && Archive.list(ctx).length() == 0 && !Integration.enabled(ctx))
            List(4) { generate() }.also { seed.writeText((listOf(nonce)+it).joinToString("\n")) }
        } else {
            val lines = seed.readLines()
            check(lines.size == 5 && lines.first() == nonce)
            lines.drop(1)
        }
        val screen = openTestScreen()
        try {
            screen.onActivity { host = it }
            if (create) beforeDeath(ids) else afterDeath(ids)
        } finally {
            screen.finishTestScreen()
        }
    }
}
