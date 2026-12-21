package org.chronicleatlas.app

import android.content.Context
import androidx.work.Worker
import androidx.work.WorkerParameters
import java.util.concurrent.CountDownLatch
import java.util.concurrent.TimeUnit

/** Debug-only stand-in for the last moments of a worker, armed by synthetic instrumentation. */
class InferenceBarrier(context: Context, parameters: WorkerParameters) : Worker(context,parameters) {
    class Control {
        val entered = CountDownLatch(1)
        val finishBody = CountDownLatch(1)
        val returning = CountDownLatch(1)
        val finishWork = CountDownLatch(1)
        fun release() {
            finishBody.countDown()
            finishWork.countDown()
        }
    }
    companion object {
        @Volatile var control: Control? = null
    }

    override fun doWork(): Result {
        val control = Companion.control ?: return Result.success()
        InferenceSchedule.work(applicationContext) {
            control.entered.countDown()
            check(control.finishBody.await(90,TimeUnit.SECONDS))
        }
        control.returning.countDown()
        check(control.finishWork.await(90,TimeUnit.SECONDS))
        return Result.success()
    }
}
