package org.chronicleatlas.app

import android.os.Process
import android.os.SystemClock
import org.json.JSONArray
import org.json.JSONObject
import kotlin.math.abs
import kotlin.math.sqrt

/**
 * Deterministic AAC startup comparison on synthetic recordings only. Decode up to two preceding
 * access units and discard exactly their 24 kHz PCM. Compare with the continuous decoder at
 * identical media positions. No packets come from an adjacent cell or a different recording.
 */
internal class DecoderStudy(
    private val source: PhaseSource,
    private val emit: (String,JSONObject) -> Unit
) {
    private class Error {
        private var refPower = 0L
        private var testPower = 0L
        private var mismatch = 0L
        private var samples = 0
        private var different = 0
        private var peak = 0

        fun add(ref: ShortArray, test: ShortArray, offset: Int, first: Int, end: Int) {
            for (i in first until end) {
                val a = ref[i].toLong()
                val b = test[i+offset].toLong()
                val difference = a-b
                mismatch += difference*difference
                refPower += a*a
                testPower += b*b
                if (difference != 0L) different++
                peak = maxOf(peak,abs(difference).toInt())
                samples++
            }
        }

        private fun rms(power: Long) = if (samples > 0) sqrt(power.toDouble()/samples) else 0.0
        fun result() = JSONObject().put("samples",samples).put("changedSamples",different)
            .put("peakAbs",peak).put("rmsError",rms(mismatch)).put("rmsReference",rms(refPower))
            .put("rmsProbe",rms(testPower))
            .apply { if (refPower > 0L) put("relativeRmsError",sqrt(mismatch.toDouble()/refPower)) }
    }

    private class Trial {
        val first20 = Error()
        val first100 = Error()
        val afterPacket = Error()
        var probes = 0
        fun add(ref: ShortArray, probe: ShortArray, skip: Int) {
            first20.add(ref,probe,skip,0,PhaseSource.BLOCK)
            first100.add(ref,probe,skip,0,5*PhaseSource.BLOCK)
            afterPacket.add(ref,probe,skip,Adts.SAMPLES,5*PhaseSource.BLOCK)
            probes++
        }
        fun result() = JSONObject().put("probes",probes).put("first20",first20.result())
            .put("first100",first100.result()).put("afterPacket",afterPacket.result())
    }

    fun measure(profile: String, parts: List<Segment>) {
        val began = SystemClock.elapsedRealtime()
        val cpu = Process.getElapsedCpuTime()
        val all = List(3) { Trial() }
        val active = List(3) { Trial() }
        var skipped = 0
        var tail = emptyList<ByteArray>()
        for (part in parts) {
            val frame = part.startFrame
            val index = (frame/PhaseSource.FRAMES).toInt()
            val packets = packets(listOf(part)).toList()
            // Cell boundaries are artificial resets in silence and are excluded.
            if (frame%PhaseSource.FRAMES != 0L) {
                if (tail.size < 2 || packets.size < 4) {
                    skipped++
                } else {
                    val cut = source.cut(index,frame)
                    val levels = cut.getJSONArray("decoded")
                    val audible = levels.getInt(3) >= PhaseSource.FLOOR
                    val predictions = JSONArray()
                    val ref = source.reference(frame,5*PhaseSource.BLOCK)
                    for (prior in 0..2) {
                        val stream = tail.takeLast(prior)+packets.take(4)
                        val probe = decodeProbe(stream.asSequence(),stream.size)
                        val skip = prior*Adts.SAMPLES
                        check(probe.size >= skip+ref.size) { "Short decoded probe" }
                        all[prior].add(ref,probe,skip)
                        if (audible) active[prior].add(ref,probe,skip)
                        val local = Error()
                        local.add(ref,probe,skip,0,ref.size)
                        predictions.put(local.result().put("priorPackets",prior))
                    }
                    emit("probe",cut.put("profile",profile).put("cell",source.cells[index].name)
                        .put("rightActive",audible).put("first100",predictions))
                }
            }
            tail = packets.takeLast(2)
        }
        val elapsed = SystemClock.elapsedRealtime()-began
        val process = Process.getElapsedCpuTime()-cpu
        check(all[0].probes+skipped == parts.size-source.cells.size)
        check(all.all { it.probes == all[0].probes && it.probes > 0 })
        for (prior in 0..2) {
            emit("decoder",JSONObject().put("profile",profile).put("priorPackets",prior)
                .put("all",all[prior].result()).put("rightActive",active[prior].result())
                .put("segments",parts.size).put("skipped",skipped).put("wallMs",elapsed)
                .put("processCpuMs",process))
        }
    }
}
