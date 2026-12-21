package org.chronicleatlas.app

import android.content.Context
import androidx.test.core.app.ApplicationProvider
import androidx.test.ext.junit.runners.AndroidJUnit4
import org.junit.Assert.*
import org.junit.Test
import org.junit.runner.RunWith
import java.io.File

@RunWith(AndroidJUnit4::class)
class AudioIntegrityTest {
    private val ctx get() = ApplicationProvider.getApplicationContext<Context>()
    private val packet = ByteArray(68).also { Adts.header(it, it.size - Adts.HEADER) }

    @Test fun legacyFilesAreNeverPromotedToDigestVerified() {
        val row = Archive.new(ctx)
        val id = row.getString("id")
        val folder = Archive.dir(ctx, id)
        try {
            val first = File(folder, "0000000000000000_1750000000000.aac")
            val second = File(folder, "0000000000000001_1750000001000.aac")
            first.writeBytes(packet)
            second.writeBytes(packet)
            for (field in listOf("sealedDigests", "bitrateKbps", "segmentSeconds")) row.remove(field)
            Archive.write(folder, row.put("segments", 2).put("bytes", packet.size * 2)
                .put("durationMs", Adts.ms(2)).put("status", "completed"))
            Capture.reset()
            val report = AudioIntegrity.audit(ctx,id)
            assertEquals("structure_only", report.getString("state"))
            assertEquals(0, report.getInt("checkedDigests"))
            assertEquals(0, report.getInt("gaps"))
            assertTrue(second.renameTo(File(folder, "0000000000000004_1750000001000.aac")))
            val gap = AudioIntegrity.audit(ctx,id)
            assertEquals("damaged", gap.getString("state"))
            assertEquals(1, gap.getInt("gaps"))
            assertEquals(0, gap.getInt("corruptSegments"))
            assertArrayEquals(packet, first.readBytes())
        } finally {
            Capture.reset()
            Archive.delete(ctx, id)
        }
    }

    @Test fun interruptedFirstHeaderRemainsAvailableForInspection() {
        val row = Archive.new(ctx)
        val id = row.getString("id")
        val folder = Archive.dir(ctx,id)
        try {
            val original = packet.copyOf(5)
            File(folder, "0000000000000000_1750000000000.part").writeBytes(original)
            Capture.reset()
            repeat(2) { Archive.maintain(ctx) }
            val report = AudioIntegrity.audit(ctx, id)
            assertEquals("damaged", report.getString("state"))
            assertEquals(1, report.getInt("preservedFragments"))
            assertEquals("process_loss", report.getString("stopReason"))
            assertEquals(0L, report.getLong("durationMs"))
            assertArrayEquals(original, folder.listFiles().orEmpty().single { it.extension == "fragment" }.readBytes())
        } finally {
            Capture.reset()
            Archive.delete(ctx, id)
        }
    }
}
