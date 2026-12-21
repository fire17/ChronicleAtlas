package org.chronicleatlas.app

import android.Manifest
import android.content.Context
import android.content.Intent
import android.os.Build
import android.os.Bundle
import android.os.SystemClock
import androidx.test.core.app.ActivityScenario
import androidx.test.core.app.ApplicationProvider
import androidx.test.ext.junit.runners.AndroidJUnit4
import androidx.test.platform.app.InstrumentationRegistry
import androidx.test.rule.GrantPermissionRule
import org.json.JSONObject
import org.junit.Assert.*
import org.junit.Assume.assumeTrue
import org.junit.Rule
import org.junit.Test
import org.junit.runner.RunWith
import java.io.File
import java.io.FileOutputStream
import java.nio.ByteBuffer
import java.nio.ByteOrder
import java.util.concurrent.CountDownLatch
import java.util.concurrent.TimeUnit
import java.util.zip.CRC32

/** Two explicitly selected phases on the same disposable emulator. See android/ci-crash.sh. */
@RunWith(AndroidJUnit4::class)
class CrashRecoveryTest {
    @get:Rule val grant: GrantPermissionRule =
        if (Build.VERSION.SDK_INT >= 33) GrantPermissionRule.grant(
            Manifest.permission.RECORD_AUDIO, Manifest.permission.POST_NOTIFICATIONS)
        else GrantPermissionRule.grant(Manifest.permission.RECORD_AUDIO)
    private val ctx get() = ApplicationProvider.getApplicationContext<Context>()
    private val marker get() = File(ctx.noBackupFilesDir, "test-recovery.json")
    private val phase get() = InstrumentationRegistry.getArguments().getString("crashPhase")
    private val nonce get() = checkNotNull(InstrumentationRegistry.getArguments().getString("crashNonce"))

    private fun signal(message: String) {
        InstrumentationRegistry.getInstrumentation().sendStatus(2, Bundle().apply {
            putString("stream", "AtlasCrash $message\n")
        })
    }

    private class InterruptedTone : AudioInput {
        private var n = 0
        val frozen = CountDownLatch(1)
        val releaseRead = CountDownLatch(1)
        override fun start() {}
        override fun read(buffer: ByteBuffer, length: Int): Int {
            if (Capture.savedMs > 34_000L) {
                // Model a process loss while waiting for the next microphone read.
                frozen.countDown()
                releaseRead.await(45, TimeUnit.SECONDS)
            }
            buffer.order(ByteOrder.LITTLE_ENDIAN)
            for (i in 0 until length step 2) {
                buffer.putShort(i, (if ((n++ / 25) % 2 == 0) 8000 else -8000).toShort())
            }
            Thread.sleep(4)
            return length
        }
        override fun stop() {}
        override fun release() {}
    }

    @Test fun recordUntilKilled() {
        assumeTrue(phase == "capture")
        check(Build.HARDWARE in listOf("ranchu", "goldfish") || Build.MODEL.contains("sdk_gphone"))
        check(Archive.list(ctx).length() == 0 && !Integration.enabled(ctx))
        val input = InterruptedTone()
        InputFactory.synthetic = { input }
        val screen = ActivityScenario.launch(MainActivity::class.java)
        try {
            screen.onActivity {
                check(Capture.begin())
                it.startForegroundService(Intent(it, RecorderService::class.java).setAction("start"))
            }
            check(input.frozen.await(40, TimeUnit.SECONDS))
            val id = checkNotNull(Capture.id)
            val chunks = Archive.segments(ctx, id)
            val partial = Archive.dir(ctx, id).listFiles().orEmpty().single { it.extension == "part" }
            val checksum = CRC32()
            chunks.forEach { checksum.update(it.file.readBytes()) }
            checksum.update(partial.readBytes())
            val record = JSONObject().put("id", id).put("nonce", nonce)
                .put("syncedMs", Capture.savedMs).put("encodedMs", Capture.elapsedMs)
                .put("crc", checksum.value).put("closed", chunks.size)
            FileOutputStream(marker).use {
                it.write(record.toString().toByteArray())
                it.fd.sync()
            }
            signal("READY-$nonce")
            Thread.sleep(30_000)
            fail("Runner did not interrupt the emulator process")
        } finally {
            // Only reached on timeout or setup failure. A true process loss skips this block.
            Capture.command("stop")
            input.releaseRead.countDown()
            screen.close()
        }
    }

    @Test fun verifyAfterForceStop() {
        assumeTrue(phase == "verify")
        val record = JSONObject(marker.readText())
        check(nonce == record.getString("nonce"))
        val id = record.getString("id")
        val folder = Archive.dir(ctx, id)
        assertTrue(folder.listFiles().orEmpty().any { it.extension == "part" })
        assertEquals("idle", Capture.status)
        val screen = ActivityScenario.launch(MainActivity::class.java)
        try {
            val deadline = SystemClock.elapsedRealtime() + 20_000
            var row = Archive.list(ctx).getJSONObject(0)
            while (!row.optBoolean("recovered")) {
                check(SystemClock.elapsedRealtime() < deadline)
                Thread.sleep(100)
                row = Archive.list(ctx).getJSONObject(0)
            }
            assertEquals("interrupted", row.getString("status"))
            assertEquals(id, row.getString("id"))
            val restored = row.getLong("durationMs")
            assertTrue(restored >= record.getLong("syncedMs"))
            assertEquals(record.getLong("encodedMs"), restored)
            val chunks = Archive.segments(ctx, id)
            assertEquals(record.getInt("closed") + 1, chunks.size)
            assertFalse(folder.listFiles().orEmpty().any { it.extension == "part" })
            val checksum = CRC32()
            chunks.forEach { checksum.update(it.file.readBytes()) }
            assertEquals(record.getLong("crc"), checksum.value)
            assertEquals("idle", Capture.status)
            signal("RECOVERED-$nonce mediaMs=$restored segments=${chunks.size} contiguousCRC=true")
        } finally {
            screen.close()
            Archive.delete(ctx, id)
            marker.delete()
        }
    }
}
