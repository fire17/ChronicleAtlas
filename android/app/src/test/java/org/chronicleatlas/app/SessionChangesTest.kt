package org.chronicleatlas.app

import org.junit.Test

class SessionChangesTest {
    private fun SessionChanges.poll(previous: String? = null, refresh: Boolean = false) =
        plan(previous,refresh,null,"idle")

    @Test fun repeatedPollsRequireNoMetadataUntilAWrite() {
        val changes = SessionChanges()
        val initial = changes.poll()
        check(initial.ids == null)
        check(changes.poll(initial.revision).ids == emptySet<String>())
        changes.mark("a")
        changes.mark("b")
        changes.mark("a")
        val update = changes.poll(initial.revision)
        check(update.ids == setOf("a","b"))
        check(changes.poll(update.revision).ids == emptySet<String>())
        // Second consumer on an earlier revision still gets both changes.
        check(changes.poll(initial.revision) == update)
        check(changes.poll().ids == null)
    }

    @Test fun staleMalformedFutureOrPriorProcessTokensForceFreshSnapshot() {
        val changes = SessionChanges(2)
        val before = changes.poll().revision
        changes.mark("a")
        val next = changes.poll().revision
        changes.mark("b")
        changes.mark("c")
        check(changes.poll(before).ids == null)
        check(changes.poll(next).ids == setOf("b","c"))
        val current = changes.poll().revision
        val prefix = current.substringBeforeLast('/')+"/"
        for (bad in listOf("",current+"x",prefix+"-1",prefix+"03",prefix+"4",prefix+"9".repeat(100)))
            check(changes.poll(bad).ids == null)
        check(SessionChanges().poll(current).ids == null)
        val forced = changes.poll(current,refresh=true)
        check(forced.ids == null && forced.revision != current)
        check(changes.poll(current).ids == null)
    }

    @Test fun transitionsAreVisibleEvenWithoutWritingAnAudioSegment() {
        val changes = SessionChanges()
        val before = changes.poll()
        val live = changes.plan(before.revision,false,"a","recording")
        check(live.ids == setOf("a"))
        val pause = changes.plan(live.revision,false,"a","paused")
        check(pause.ids == setOf("a") && pause.revision != live.revision)
        val next = changes.plan(pause.revision,false,"b","recording")
        check(next.ids == setOf("a","b"))
        check(changes.poll(next.revision).ids == setOf("b"))
    }

    @Test fun racingUpdatesAfterWatermarkRemainVisible() {
        val changes = SessionChanges()
        val base = changes.poll()
        changes.mark("x")
        val reading = changes.poll(base.revision)
        changes.mark("x")
        changes.mark("y")
        check(reading.ids == setOf("x"))
        check(changes.poll(reading.revision).ids == setOf("x","y"))
    }
}
