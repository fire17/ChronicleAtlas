package org.chronicleatlas.app

/** Research only. Hypotheses survive intact unless a local activity check vetoes the ID. */
internal class WordVeto(val ranges: List<IntRange>) {
    fun apply(a: Int, b: Int, original: Attribution): Attribution {
        if (original.tag == null || a < 0 || a >= b) return original
        var hidden = 0
        for (range in ranges) {
            if (range.first >= b) break
            hidden += (minOf(b, range.last + 1) - maxOf(a, range.first)).coerceAtLeast(0)
        }
        if (2L * hidden < (b - a)) return original
        return original.copy(tag = null, reason = "insufficient")
    }
}

/** Each 10 s view can vote once. Slots live within one invocation only. */
internal class Coactivity private constructor(
    private val multiple: IntArray, private val speaking: IntArray
) {
    enum class Mode { ANY_UNOPPOSED, TWO_UNOPPOSED, TWO_MAJORITY }

    fun mask(mode: Mode): WordVeto {
        val result = mutableListOf<IntRange>()
        var start = -1
        for (i in 0..multiple.size) {
            val active = i < multiple.size && when (mode) {
                Mode.ANY_UNOPPOSED -> multiple[i] > 0 && multiple[i] == speaking[i]
                Mode.TWO_UNOPPOSED -> multiple[i] >= 2 && multiple[i] == speaking[i]
                Mode.TWO_MAJORITY -> multiple[i] >= 2 && multiple[i] * 2 > speaking[i]
            }
            if (active && start == -1) start = i
            if (!active && start != -1) {
                if (i - start >= 16) result.add(start * TICK until i * TICK)
                start = -1
            }
        }
        return WordVeto(result)
    }

    companion object {
        const val WIDTH = 160000
        private const val TICK = 160

        fun offsets(samples: Int): List<Int> {
            // No repeated pass on short inputs. Bound work to app-size files.
            if (samples !in WIDTH + 1..512000) return emptyList()
            val distance = (samples - WIDTH) / TICK
            val steps = 2 * maxOf(1, (distance + 509) / 510)
            return (0..steps).map { it * distance / steps * TICK }.distinct()
        }

        fun collect(samples: Int, view: (Int) -> List<Span>?): Coactivity? {
            val starts = offsets(samples)
            if (starts.isEmpty()) return null
            val multiple = IntArray(samples / TICK)
            val speaking = IntArray(multiple.size)
            val local = IntArray(WIDTH / TICK)
            for (offset in starts) {
                local.fill(0)
                val observations = view(offset) ?: return null
                for (row in observations) {
                    val first = (row.first.coerceIn(0, WIDTH) + 79) / TICK
                    val last = (row.last.coerceIn(0, WIDTH) + 79) / TICK
                    var mask = 0
                    for (slot in row.labels) {
                        if (slot !in 0..2) return null
                        mask = mask or (1 shl slot)
                    }
                    for (i in first until last) local[i] = local[i] or mask
                }
                for (i in local.indices) {
                    val active = local[i].countOneBits()
                    val index = offset / TICK + i
                    if (active > 0) speaking[index]++
                    if (active > 1) multiple[index]++
                }
            }
            return Coactivity(multiple, speaking)
        }
    }
}
