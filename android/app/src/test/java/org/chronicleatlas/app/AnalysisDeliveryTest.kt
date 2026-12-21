package org.chronicleatlas.app

import org.junit.Test

class AnalysisDeliveryTest {
    @Test fun cursorAdvancesOnlyAfterCommitAndCompletedWorkLeavesNoMarker() {
        val pending = AnalysisDelivery("a")
        pending.open("a")
        val first = checkNotNull(pending.seal("a",0,100))
        pending.open("a")
        val second = checkNotNull(pending.seal("a",100,180))
        check(pending.pending("a",180)?.frame == 0L)
        first.committed()
        first.committed()
        check(pending.pending("a",180)?.frame == 100L)
        second.committed()
        check(pending.pending("a")?.frame == 180L)
        check(pending.pending("a",180) == null)
    }

    @Test fun aLaterCommitCannotSkipAnEarlierHole() {
        val pending = AnalysisDelivery("a")
        pending.open("a")
        checkNotNull(pending.seal("a",0,200))
        pending.open("a")
        checkNotNull(pending.seal("a",200,400)).committed()
        check(pending.pending("a",400) == AnalysisDelivery.Pending("a",0))
    }

    @Test fun switchingGrantInsideTheSegmentSkipsTheStraddlingAudio() {
        val pending = AnalysisDelivery(null)
        pending.open(null)
        check(pending.seal(null,0,100) == null)
        check(pending.pending(null) == null)
        pending.open(null)
        check(pending.seal("a",100,200) == null)
        check(pending.pending("a",200) == null)
        pending.open("a")
        val stale = checkNotNull(pending.seal("a",200,300))
        check(pending.pending("a")?.frame == 200L)
        pending.open("a")
        check(pending.seal("b",300,400) == null)
        check(pending.pending("a") == null)
        check(pending.pending("b",400) == null)
        pending.open("b")
        val next = checkNotNull(pending.seal("b",400,500))
        stale.committed()
        check(pending.pending("b") == AnalysisDelivery.Pending("b",400))
        next.committed()
        check(pending.pending("b",500) == null)
    }

    @Test fun disablingThenStartingANewGrantCannotAdoptOldAudio() {
        val pending = AnalysisDelivery("old")
        pending.open("old")
        check(pending.seal(null,0,100) == null)
        check(pending.pending(null) == null)
        check(pending.pending("old") == null)
        check(pending.pending("new") == null)
        pending.open("new")
        val fresh = checkNotNull(pending.seal("new",100,180))
        check(pending.pending("new")?.frame == 100L)
        check(pending.pending("old") == null)
        fresh.committed()
        check(pending.pending("new",180) == null)
    }
}
