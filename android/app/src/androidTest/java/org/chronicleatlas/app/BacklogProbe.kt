package org.chronicleatlas.app

import android.content.Context
import android.os.SystemClock
import androidx.work.WorkInfo
import androidx.work.WorkManager
import org.json.JSONObject
import java.util.concurrent.CountDownLatch
import java.util.concurrent.TimeUnit
import kotlin.concurrent.thread

/**
 * Instrumentation only. Mimic exclusive access to the shared model directory while the
 * standard worker waits. Leave the microphone, journal, consent checks and SQLite unblocked.
 */
internal class BacklogProbe(private val ctx: Context, period: Int) : AutoCloseable {
    private val database get() = Integration.db(ctx).writableDatabase
    private val holdMs = if (period == 10) 48_000L else 93_000L
    private val window = Adts.ms(RecordingProfile(period,48).segmentFrames.toLong())
    private val holding = CountDownLatch(1)
    private val release = CountDownLatch(1)
    private var owner: Thread? = null
    @Volatile private var timedOut = false
    private var began = 0L
    private var released = 0L
    private var committed = 0L
    private var count = 0
    private var firstCatch = -1L
    private var frontierCatch = -1L
    private var firstLocked = false
    private var frontierLocked = false
    private fun now() = SystemClock.elapsedRealtime()
    private fun workers() = WorkManager.getInstance(ctx)
        .getWorkInfosForUniqueWork(InferenceSchedule.NAME).get(6,TimeUnit.SECONDS)
        .filterNot { it.state.isFinished }

    fun hold() {
        check(owner == null && Capture.status == "recording")
        owner = thread(isDaemon=true,name="fixture-model-maintenance") {
            synchronized(PackWorker.lock) {
                holding.countDown()
                if (!release.await(holdMs+25_000,TimeUnit.MILLISECONDS)) timedOut = true
            }
        }
        check(holding.await(5,TimeUnit.SECONDS))
        began = now()
    }

    fun observe(id: String, locked: Boolean, through: Long, pending: Int, pendingMs: Long) {
        if (Capture.status != "recording") return
        check(!timedOut && began > 0)
        val at = now()
        if (released == 0L) {
            check(through == 0L)
            if (!locked || at-began < holdMs) return
            check(workers().single().state == WorkInfo.State.RUNNING)
            database.rawQuery("SELECT count(*),sum(duration) FROM segments WHERE s=? AND done=0",arrayOf(id)).use {
                check(it.moveToFirst())
                count = it.getInt(0)
                committed = it.getLong(1)
            }
            check(count >= 2 && count >= pending && committed >= pendingMs && committed > window)
            released = now()
            release.countDown()
        } else {
            if (firstCatch < 0 && through >= committed) {
                firstCatch = at-released
                firstLocked = locked
            }
            // Require at least one new seal beyond the initial backlog before calling it caught up.
            if (frontierCatch < 0 && through > committed && pending == 0 &&
                Capture.elapsedMs-through <= window+500) {
                frontierCatch = at-released
                frontierLocked = locked
            }
        }
    }

    fun status(out: JSONObject) {
        out.put("backlogHoldMs",if (released > 0) released-began else 0)
            .put("backlogSegments",count).put("backlogMediaMs",committed)
            .put("backlogProcessedMs",firstCatch).put("backlogProcessedLocked",firstLocked)
            .put("backlogCaughtUpMs",frontierCatch).put("backlogCaughtUpLocked",frontierLocked)
    }

    private fun verifyQueue(id: String, parts: List<Segment>) {
        database.rawQuery("SELECT pos,duration,wall,name,done FROM segments WHERE s=? ORDER BY pos",
            arrayOf(id)).use { cursor ->
            for (part in parts) {
                check(cursor.moveToNext())
                check(cursor.getLong(0) == part.offsetMs && cursor.getLong(1) == part.durationMs)
                check(cursor.getLong(2) == part.startedAt && cursor.getString(3) == part.file.name)
                check(cursor.getInt(4) == 1)
            }
            check(!cursor.moveToNext())
        }
    }

    private fun settled(id: String): Boolean {
        val complete = database.rawQuery("SELECT 1 FROM segments WHERE s=? AND done<>1 LIMIT 1",arrayOf(id))
            .use { !it.moveToFirst() }
        return complete && workers().isEmpty()
    }

    private fun waitForIdle(id: String) {
        val deadline = now()+180_000
        while (!settled(id)) {
            check(now() < deadline && !Integration.prefs(ctx).contains("failure"))
            Thread.sleep(200)
        }
    }

    /** Re-run the public Process operation after simulating a stale completion on one speech row. */
    fun verifyReplay(id: String, parts: List<Segment>, result: JSONObject) {
        check(!timedOut && firstCatch >= 0 && frontierCatch >= firstCatch)
        check(Capture.status == "idle" && Integration.enabled(ctx))
        waitForIdle(id)
        verifyQueue(id,parts)
        fun evidence() = database.rawQuery("SELECT payload FROM evidence WHERE s=? ORDER BY pos",arrayOf(id))
            .use { cursor ->
                buildList<String> { while (cursor.moveToNext()) add(cursor.getString(0)) }
            }
        val before = evidence()
        val words = before.sumOf { JSONObject(it).optJSONArray("words")?.length() ?: 0 }
        check(words > 0)
        val pos = before.asSequence().map { JSONObject(it) }
            .first { (it.optJSONArray("words")?.length() ?: 0) > 0 }.getLong("start_ms")
        val part = parts.single { pos >= it.offsetMs && pos < it.offsetMs+it.durationMs }
        // Only this generated session is touched. Retain the original evidence as the replay oracle.
        database.compileStatement("UPDATE segments SET done=2 WHERE s=? AND pos=? AND done=1").use {
            it.bindString(1,id)
            it.bindLong(2,part.offsetMs)
            check(it.executeUpdateDelete() == 1)
        }
        val start = now()
        val action = JSONObject().put("action","process").put("id",id)
        check(Integration.call(checkNotNull(Capture.screen.get()),action)?.getBoolean("ok") == true)
        waitForIdle(id)
        verifyQueue(id,parts)
        val after = evidence()
        check(before == after)
        result.put("replayExact",true).put("replayRows",after.size).put("replayTimedWords",words)
            .put("replayMs",now()-start).put("replayQueueRows",parts.size)
    }

    override fun close() {
        release.countDown()
        owner?.join(3000)
    }
}
