package org.chronicleatlas.app

import android.os.Handler
import android.os.Looper
import android.os.SystemClock
import android.util.Log
import androidx.test.core.app.ActivityScenario
import java.util.concurrent.CountDownLatch
import java.util.concurrent.TimeUnit
import java.util.concurrent.atomic.AtomicBoolean
import kotlin.concurrent.thread

/** Debug test diagnostics. Print stack locations only, with no input data or method arguments. */
private object MainWatchdog {
    private val active = AtomicBoolean(false)
    fun trace(stage: String) {
        Log.w("AtlasWatch", "UI stalled during $stage")
        Thread.getAllStackTraces().forEach { (t, stack) ->
            if (t == Looper.getMainLooper().thread || t.name.startsWith("Instr:") ||
                t.name.contains("JavaBridge") || stack.any { it.className.startsWith("org.chronicleatlas.app") }) {
                Log.w("AtlasWatch", "${t.name} ${t.state}\n" + stack.take(24).joinToString("\n"))
            }
        }
    }
    fun start() {
        if (!active.compareAndSet(false, true)) return
        val handler = Handler(Looper.getMainLooper())
        thread(isDaemon = true, name = "atlas-test-watch") {
            while (true) {
                val ack = CountDownLatch(1)
                handler.post { ack.countDown() }
                if (!ack.await(2200, TimeUnit.MILLISECONDS)) trace("main loop")
                Thread.sleep(500)
            }
        }
    }
}

internal fun openTestScreen(): ActivityScenario<MainActivity> {
    MainWatchdog.start()
    return ActivityScenario.launch(MainActivity::class.java)
}

/** Let Android finish the activity directly. The default test invoker may start another APK. */
internal fun ActivityScenario<MainActivity>.finishTestScreen() {
    Log.i("AtlasWatch", "Finishing activity")
    lateinit var screen: MainActivity
    val finished = AtomicBoolean(false)
    thread(isDaemon = true, name = "atlas-finish-watch") {
        Thread.sleep(2400)
        if (!finished.get()) MainWatchdog.trace("activity teardown")
    }
    try {
        onActivity {
            screen = it
            it.finish()
        }
        val deadline = SystemClock.elapsedRealtime() + 6000
        while (!screen.isDestroyed && SystemClock.elapsedRealtime() < deadline) Thread.sleep(40)
        check(screen.isDestroyed) { "Activity did not finish within 6 seconds" }
        close()
        Log.i("AtlasWatch", "Activity finished")
    } finally {
        finished.set(true)
    }
}
