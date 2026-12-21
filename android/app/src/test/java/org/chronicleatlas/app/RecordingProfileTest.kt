package org.chronicleatlas.app

import org.junit.Assert.*
import org.junit.Test
import kotlin.math.abs

class RecordingProfileTest {
    @Test fun existingArchiveSettingsRemainCompatible() {
        assertEquals(RecordingProfile(), RecordingProfile.restored(null, null))
        assertEquals(RecordingProfile(10,32,true), RecordingProfile.restored(10,32,true))
        assertEquals(RecordingProfile(30,48,true), RecordingProfile.restored(null,null,true))
        assertFalse(RecordingProfile.restored(10,32).quietCuts)
        assertEquals(RecordingProfile(), RecordingProfile.restored(-1, 0))
        assertEquals(RecordingProfile(15,48), RecordingProfile.restored(15, 47))
        assertEquals(RecordingProfile(30,32), RecordingProfile.restored(null, 32))
        assertEquals(704, RecordingProfile().segmentFrames)
        assertEquals(48_000, RecordingProfile().bitsPerSecond)
    }

    @Test fun allPresetsFitTheSameDecoderAndClock() {
        for (seconds in listOf(10, 15, 30)) {
            for (bitrateKbps in listOf(32, 48, 64)) {
                val profile = RecordingProfile(seconds, bitrateKbps)
                val count = profile.segmentFrames
                assertTrue(count in Adts.SYNC_FRAMES..Adts.SEGMENT_FRAMES)
                assertTrue(abs(Adts.ms(count.toLong()) - seconds * 1000L) <= 43)
                assertEquals(bitrateKbps * 1000, profile.bitsPerSecond)
                // The final segment can be shorter. Across a year rounding must not accumulate.
                val year = Adts.frameAt(365L * 24 * 3600 * 1000)
                val start = (year / count) * count
                assertTrue(Adts.ms(year) - Adts.ms(start) in 0L..(seconds * 1000L + 43))
            }
        }
    }

    @Test fun invalidRequestsAreRejectedInsteadOfSilentlyChangingThePolicy() {
        for (value in listOf(-1, 0, 1, 29, 120, Int.MAX_VALUE)) {
            assertThrows(IllegalArgumentException::class.java) { RecordingProfile(segmentSeconds = value) }
            assertThrows(IllegalArgumentException::class.java) { RecordingProfile(bitrateKbps = value) }
        }
    }
}
