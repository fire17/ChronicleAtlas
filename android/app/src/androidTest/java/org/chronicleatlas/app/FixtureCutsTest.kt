package org.chronicleatlas.app

import androidx.test.ext.junit.runners.AndroidJUnit4
import org.junit.Test
import org.junit.runner.RunWith
import java.nio.ByteBuffer
import java.nio.ByteOrder

@RunWith(AndroidJUnit4::class)
class FixtureCutsTest {
    @Test fun bothRecordingProfilesSeeInteriorAndOnlyShortWindowsCutLatePairs() {
        // Counts match the generated synthetic fixture in the original fixed30 study.
        val generated = ByteArray(163832*2)
        for (seconds in listOf(10,30)) {
            val window = RecordingProfile(seconds,48).segmentFrames.toLong()*Adts.SAMPLES
            val inside = FixtureCuts(generated,99062,720000,36000,window)
            val late = FixtureCuts(generated,99062,720000,192000,window)
            repeat(30) { i ->
                inside.add(i,0)
                late.add(i,1)
            }
            check(inside.summary(0).getInt("wholePairs") == 30)
            val report = late.summary(30)
            val expected = if (seconds == 10) 30 else 0
            check(report.getInt("splitPairs") == expected && report.getInt("firstClipCuts") == expected)
            check(report.getInt("activeNeither100Ms") == expected)
            check(report.getInt("splitTokenEdits") == expected)
        }
    }

    @Test fun energyNearBoundaryAndSilentGapDoNotDependOnRecognizer() {
        val cut = 48000
        fun example(left: Boolean, right: Boolean, split: Long): org.json.JSONObject {
            val pcm = ByteBuffer.allocate(200000).order(ByteOrder.LITTLE_ENDIAN)
            for (i in cut-480 until cut+480) {
                if (if (i < cut) left else right) pcm.putShort(2*i,184)
            }
            val cuts = FixtureCuts(pcm.array(),split,720000,192000,240000)
            cuts.add(0,2)
            return cuts.summary(5)
        }
        val both = example(true,true,84000)
        check(both.getInt("activeBoth20Ms") == 1 && both.getInt("activeBoth100MsTokenEdits") == 2)
        check(both.getInt("outsidePairsTokenEdits") == 3 && both.getInt("firstClipCuts") == 1)
        val one = example(false,true,42000)
        check(one.getInt("activeOne100Ms") == 1 && one.getInt("secondClipCuts") == 1)
        val gap = example(false,false,56000)
        check(gap.getInt("activeNeither100Ms") == 1 && gap.getInt("insertedGapCuts") == 1)
    }
}
