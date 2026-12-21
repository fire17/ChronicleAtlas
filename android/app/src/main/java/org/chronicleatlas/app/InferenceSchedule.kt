package org.chronicleatlas.app

import android.content.Context
import androidx.work.ExistingWorkPolicy
import androidx.work.OneTimeWorkRequest
import androidx.work.WorkInfo
import androidx.work.WorkManager
import java.util.concurrent.Executors
import java.util.concurrent.TimeUnit

/** One WorkManager ticket drains the durable ledger. No worker is appended per audio segment. */
internal object InferenceSchedule {
    const val NAME = "inference"
    private val gate = InferenceWake()
    private val serial = Executors.newSingleThreadScheduledExecutor()
    private var delay = 250L

    fun request(context: Context) {
        val ctx = context.applicationContext
        if (Integration.enabled(ctx) && gate.request()) post(ctx,0)
    }

    fun disable(context: Context) {
        val ctx = context.applicationContext
        gate.disable()
        val cancellation = WorkManager.getInstance(ctx).cancelUniqueWork(NAME)
        // A rapid explicit reinstall can race cancellation. Never enable a model from here.
        cancellation.result.addListener({ if (Integration.enabled(ctx)) request(ctx) },serial)
    }

    fun <T> work(ctx: Context, run: () -> T): T {
        gate.enter()
        return try { run() }
        finally {
            if (gate.leave()) post(ctx.applicationContext,0)
        }
    }

    private fun post(ctx: Context, after: Long) {
        serial.schedule({
            val ticket = gate.take()
            var retry = false
            try {
                if (ticket != null) retry = reconcile(ctx,ticket)
            } catch (_: Exception) {
                // A transient scheduler or database failure must not lose a committed tail.
                retry = Integration.enabled(ctx)
            } finally {
                val wait = if (retry) delay else 0L
                delay = if (retry) (delay*2).coerceAtMost(10_000L) else 250L
                if (gate.release(ticket,retry)) post(ctx,wait)
            }
        },after,TimeUnit.MILLISECONDS)
    }

    /** Called off the UI, recorder, ledger and WorkManager executors. */
    private fun reconcile(ctx: Context, ticket: Long): Boolean {
        if (!Integration.enabled(ctx) || !VoicePack(ctx).ready() || Integration.db(ctx).pending() == 0)
            return false
        val manager = WorkManager.getInstance(ctx)
        val jobs = manager.getWorkInfosForUniqueWork(NAME).get(15,TimeUnit.SECONDS)
        if (jobs.any { it.state == WorkInfo.State.ENQUEUED || it.state == WorkInfo.State.BLOCKED })
            return false
        // WorkManager can still report RUNNING after our last database query and doWork return.
        // KEEP in this interval silently drops the request. Recheck after WorkManager finalizes it.
        if (jobs.any { it.state == WorkInfo.State.RUNNING }) return true
        if (Integration.db(ctx).pending() == 0) return false
        val request = OneTimeWorkRequest.Builder(SegmentWorker::class.java).build()
        val operation = gate.commit(ticket) {
            if (Integration.enabled(ctx)) manager.enqueueUniqueWork(NAME,ExistingWorkPolicy.KEEP,request)
            else null
        }
        operation?.result?.get(15,TimeUnit.SECONDS)
        return false
    }
}
