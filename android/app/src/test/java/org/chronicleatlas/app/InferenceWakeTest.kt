package org.chronicleatlas.app

import org.junit.Test
import java.util.concurrent.CountDownLatch
import java.util.concurrent.TimeUnit
import java.util.concurrent.atomic.AtomicInteger
import kotlin.concurrent.thread

class InferenceWakeTest {
    @Test fun burstPostsOneProbeAndLateWritesSurviveTheProbe() {
        val gate = InferenceWake()
        val go = CountDownLatch(1)
        val finished = CountDownLatch(8)
        val posted = AtomicInteger()
        repeat(8) {
            thread {
                go.await()
                repeat(2500) { if (gate.request()) posted.incrementAndGet() }
                finished.countDown()
            }
        }
        go.countDown()
        check(finished.await(10,TimeUnit.SECONDS) && posted.get() == 1)
        val first = checkNotNull(gate.take())
        check(!gate.request())
        check(gate.release(first,false))
        val late = checkNotNull(gate.take())
        check(!gate.release(late,false))
    }

    @Test fun committedTailAfterTheFinalPollGetsOneSuccessor() {
        val gate = InferenceWake()
        gate.enter()
        repeat(10000) { check(!gate.request()) }
        check(gate.leave())
        val justReturning = checkNotNull(gate.take())
        // WorkManager still reports RUNNING after the last database check.
        check(gate.release(justReturning,true))
        val afterReturn = checkNotNull(gate.take())
        check(gate.commit(afterReturn) { "enqueued" } == "enqueued")
        check(!gate.release(afterReturn,false))
        gate.enter()
        check(!gate.leave())
    }

    @Test fun runningWorkerAndProbeCannotConsumeEachOthersFinalSignal() {
        val gate = InferenceWake()
        check(gate.request())
        gate.enter()
        check(gate.take() == null)
        check(!gate.release(null,false))
        check(gate.leave())
        val probe = checkNotNull(gate.take())
        gate.enter()
        check(!gate.request())
        check(!gate.leave())
        check(gate.release(probe,false))
        check(!gate.release(checkNotNull(gate.take()),false))
    }

    @Test fun cancellationInvalidatesOutstandingAndDelayedProbes() {
        val gate = InferenceWake()
        check(gate.request())
        val old = checkNotNull(gate.take())
        gate.disable()
        check(gate.commit(old) { "must never run" } == null)
        check(!gate.release(old,true))
        check(gate.request())
        gate.disable()
        check(gate.take() == null)
        check(!gate.release(null,false))
        check(gate.request())
        val fresh = checkNotNull(gate.take())
        check(fresh != old && gate.commit(fresh) { true } == true)
        gate.disable()
        check(!gate.request()) // explicitly enabled again before the stale probe returns
        check(gate.release(fresh,true))
        check(!gate.release(checkNotNull(gate.take()),false))
    }

    @Test fun quietSuccessfulReviewAndAnUnavailableRuntimeAreDifferent() {
        val silence = AcousticDecision(true,emptyList())
        check(silence.review == null && !silence.warn(false))
        // The baseline decoder is still run. If it hears speech its rows carry fallback flags.
        check(silence.fallback && silence.warn(true))
        val unavailable = AcousticDecision(true,null)
        check(unavailable.review == null && unavailable.fallback && unavailable.warn(false))
        val spans = listOf(ReviewSpan(0,400,1,false))
        val active = AcousticDecision(true,spans)
        check(active.review == spans && !active.fallback && !active.warn(true))
        val disabled = AcousticDecision(false,null)
        check(disabled.review == null && !disabled.fallback && !disabled.warn(true))
    }
}
