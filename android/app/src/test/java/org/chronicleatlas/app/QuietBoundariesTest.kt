package org.chronicleatlas.app

import org.junit.Test

class QuietBoundariesTest {
    @Test fun inputBacklogDoesNotMoveBoundaries() {
        for (limit in listOf(234,352,704)) {
            val quiet = limit-58
            val expected = listOf(quiet,quiet+limit,quiet+limit+quiet)
            for (lag in listOf(0,2,31,63)) {
                val cuts = QuietBoundaries(limit)
                val found = mutableListOf<Int>()
                var output = 0
                fun receive() {
                    output++
                    if (cuts.output()) found.add(output)
                }
                repeat(expected.last()) { i ->
                    cuts.submit(if (i < quiet || i >= quiet+limit) 0 else 16000)
                    if (i >= lag) receive()
                }
                repeat(lag) { receive() }
                check(found == expected)
            }
        }
    }

    @Test fun missingOrOverwrittenPeaksNeverBecomeFalseSilence() {
        val missing = QuietBoundaries(234)
        repeat(468) { i -> check(missing.output() == ((i+1)%234 == 0)) }
        val late = QuietBoundaries(234)
        repeat(64) { late.submit(0) }
        repeat(468) { i ->
            late.submit(0)
            check(late.output() == ((i+1)%234 == 0))
        }
    }
}
