package org.chronicleatlas.app

import java.io.DataInputStream
import java.io.DataOutputStream

internal data class ReviewSpan(val start:Int, val end:Int, val mask:Int, val risk:Boolean)

private fun synthetic() {
    check(Coactivity.offsets(160000).isEmpty())
    check(Coactivity.offsets(240298) == listOf(0, 40000, 80160))
    check(Coactivity.collect(240000) { null } == null)
    val duplicate = Coactivity.collect(240000) {
        listOf(Span(0,160000,setOf(1)), Span(0,160000,setOf(1)))
    }!!
    check(duplicate.mask(Coactivity.Mode.ANY_UNOPPOSED).ranges.isEmpty())
    val tallies = Coactivity.collect(240000) { offset ->
        val first = Span(0,160000,setOf(0))
        if (offset == 40000) listOf(first) else listOf(first, Span(0,160000,setOf(2)))
    }!!
    check(tallies.mask(Coactivity.Mode.TWO_UNOPPOSED).ranges.isEmpty())
    val mask = tallies.mask(Coactivity.Mode.TWO_MAJORITY)
    check(mask.ranges == listOf(80000 until 160000))
    val before = Attribution(7,"hypothesis", setOf(7),0)
    check(mask.apply(70000,81000,before) == before)
    check(mask.apply(79000,81000,before) == before.copy(tag=null,reason="insufficient"))
    val unknown = Attribution(null,"overlap",setOf(7),2000)
    check(mask.apply(79000,81000,unknown) == unknown)
}

private fun DataInputStream.spans(size: Int): List<Span> {
    val n = readInt()
    require(n in 0..20000)
    return List(n) {
        val a = readInt()
        val b = readInt()
        val count = readInt()
        require(a in 0 until b && b <= size && count in 0..64)
        Span(a,b,List(count) { readInt() }.toSet())
    }
}

private fun DataInputStream.veto(size: Int): WordVeto {
    val n = readInt()
    require(n in 0..20000)
    var last = 0
    return WordVeto(List(n) {
        val a = readInt()
        val b = readInt()
        require(last <= a && a < b && b <= size)
        last = b
        a until b
    })
}

fun main() {
    synthetic()
    val input = DataInputStream(System.`in`.buffered())
    val output = DataOutputStream(System.out.buffered())
    val files = input.readInt()
    require(files in 1..128)
    repeat(files) {
        val size = input.readInt()
        require(size in 1..500000)
        val identities = mutableMapOf<Int,Int>()
        val count = input.readInt()
        require(count in 0..32)
        repeat(count) {
            val key = input.readInt()
            identities[key] = input.readInt()
        }
        val spans = input.spans(size)
        val ten = input.veto(size)
        val selected = input.veto(size)
        val views = input.readInt()
        val starts = if (count == 0) emptyList() else Coactivity.offsets(size)
        require(views == starts.size)
        val archive = starts.associateWith { begin ->
            require(input.readInt() == begin)
            input.spans(Coactivity.WIDTH)
        }
        val start = System.nanoTime()
        val votes = if (views == 0) null else requireNotNull(Coactivity.collect(size) { archive[it] })
        val empty = WordVeto(emptyList())
        val one = votes?.mask(Coactivity.Mode.ANY_UNOPPOSED) ?: empty
        val two = votes?.mask(Coactivity.Mode.TWO_UNOPPOSED) ?: empty
        val majority = votes?.mask(Coactivity.Mode.TWO_MAJORITY) ?: empty
        output.writeLong(System.nanoTime() - start)
        val checks = listOf(empty,ten,selected,one,two,majority)
        for (i in 0 until size/3200) {
            val a = i*3200
            val b = a+3200
            val direct = who(a,b,spans,identities)
            val guarded = guardedAttribution(AlignedWord("",a,b),spans,identities)
            val choices = listOf(direct,guarded)
            for (mask in checks) {
                for (original in choices) {
                    val changed = mask.apply(a,b,original)
                    require(changed.tag == null || changed == original)
                    require(changed.overlap == original.overlap)
                    output.writeInt(changed.tag ?: -1)
                }
            }
            for (original in choices) {
                val changed = majority.apply(a,b,ten.apply(a,b,original))
                output.writeInt(changed.tag ?: -1)
            }
            output.writeInt(direct.overlap)
        }
    }
    require(input.read() == -1)
    output.flush()
}
