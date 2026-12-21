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

    @Test fun observedIrregularWindowsTreatExactEndpointsAsIntact() {
        val pcm = ByteArray(163832*2)
        // In different slots the next cut lies at onset, end, just after end,
        // inside the inserted gap and beyond the captured boundary list.
        val marks = longArrayOf(192000L,720000L+192000+163832,1440000L+192000+163833,2160000L+192000+86000)
        val raw = FixtureCuts(pcm,99062,720000,192000,239616,marks)
        val shifted = FixtureCuts(pcm,99062,720000,194048,239616,marks)
        repeat(5) { i ->
            raw.add(i,i)
            shifted.add(i,i)
        }
        check(raw.crossings == 1 && raw.summary(10).getInt("insertedGapCuts") == 1)
        check(raw.summary(10).getInt("wholeTokenEdits") == 7)
        check(shifted.crossings == 3 && shifted.summary(10).getInt("secondClipCuts") == 2)
        check(shifted.summary(10).getInt("splitTokenEdits") == 6)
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
