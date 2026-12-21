package org.chronicleatlas.app

import org.junit.Test
import kotlin.math.abs

class SpeechInputTest {
    @Test fun exactExistingCutoffBeforeReview() {
        for (length in listOf(0,1,3199,3200,3201,16000,480000)) {
            for (peak in listOf(0f,.00099f,.001f,-.001f,.00101f,-.00101f,1f,-1f)) {
                val samples = FloatArray(length)
                if (samples.isNotEmpty()) samples[samples.lastIndex] = peak
                val priorExcluded = samples.size < 3200 || samples.none { abs(it) > .001f }
                check(speechInputEligible(samples) == !priorExcluded)
            }
        }
    }
}
