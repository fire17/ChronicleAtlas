package org.chronicleatlas.app

import androidx.test.ext.junit.runners.AndroidJUnit4
import org.json.JSONObject
import org.junit.Test
import org.junit.runner.RunWith
import kotlin.math.PI
import kotlin.math.sin

@RunWith(AndroidJUnit4::class)
class PressureMarkersTest {
    /** Generate markers independently of the host player. ID 50 is missing and 70 has bad parity. */
    private fun stream(skew: Int): ShortArray {
        val data = ShortArray(101*Adts.RATE/2)
        var at = Adts.RATE/2
        for (id in 1..100) {
            if (id == 50) continue
            for (i in 0 until 60*24) {
                val t = i/24000.0
                data[at+i] = (12000*sin(2*PI*t*(2000+1000*t/0.06))).toInt().toShort()
            }
            val parity = (Integer.bitCount(id)%2) xor (if (id == 70) 1 else 0)
            val bits = id or (parity shl 8)
            var start = at+60*24
            for (bit in 0..8) {
                val hz = if ((bits and (1 shl bit)) == 0) 800 else 1700
                val length = (40 + if (bit == 2 && id != 70) skew else 0)*24
                repeat(length) { i ->
                    data[start++] = (12000*sin(2*PI*i*hz/24000)).toInt().toShort()
                }
            }
            at += Adts.RATE/2
        }
        return data
    }

    @Test fun missingTimeAndBadParityAreNotReconstructed() {
        val markers = PressureMarkers(stream(0))
        val summary = JSONObject()
        markers.summary(summary)
        check(summary.getInt("matchedMarkers") == 98)
        check(summary.getInt("rejectedMarkers") == 1)
        check(summary.getInt("sourceTimeLostMs") == 500)
        markers.describe(summary,25_000L)
        check(summary.getInt("markerStepMs") == 500)
        check(summary.getInt("localMissingMarkers") == 1)
    }

    @Test fun aSingleTimingSlipRetainsParityChecksAndTheMeasuredGap() {
        var recovered = 0
        for (skew in listOf(-15,15)) {
            val markers = PressureMarkers(stream(skew))
            val summary = JSONObject()
            markers.summary(summary)
            check(summary.getInt("matchedMarkers") in 94..98)
            check(summary.getInt("rejectedMarkers") >= 1)
            check(summary.getInt("sourceTimeLostMs") == 500)
            recovered += summary.getInt("matchedMarkers")-summary.getInt("strictDecodedMarkers")
        }
        check(recovered > 0)
    }
}
