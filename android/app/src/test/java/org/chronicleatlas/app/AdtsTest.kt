package org.chronicleatlas.app

import org.junit.Assert.*
import org.junit.Rule
import org.junit.Test
import org.junit.rules.TemporaryFolder
import java.io.File
import kotlin.random.Random

class AdtsTest {
    @get:Rule val temp = TemporaryFolder()
    private fun frame(payload: Int = 255) = ByteArray(Adts.HEADER + payload) { 12 }.also {
        Adts.header(it, payload)
    }

    @Test fun goldenHeaderAndLengthLimits() {
        // ISO/IEC 13818-7 variable header for a 262 byte access unit, VBR.
        assertArrayEquals(byteArrayOf(-1, -15, 0x58, 0x40, 0x20, 0xdf.toByte(), 0xfc.toByte()),
            frame().copyOfRange(0, 7))
        for (payload in 1..8184) {
            val bytes = frame(payload)
            assertEquals(payload + 7, Adts.size(bytes, 0))
            assertEquals(0, Adts.size(bytes, 0, bytes.size - 1))
        }
        assertThrows(IllegalArgumentException::class.java) { frame(0) }
        assertThrows(IllegalArgumentException::class.java) { frame(8185) }
    }

    @Test fun drainAtEndOfInputPreservesAnEmptyRecordingAndBoundsVendorHints() {
        assertEquals(0,Adts.flushFrames(0,null))
        assertEquals(0,Adts.flushFrames(0,4096))
        for (hint in listOf(null,Int.MIN_VALUE,0,1024,2048)) {
            assertEquals(2,Adts.flushFrames(1,hint))
        }
        assertEquals(3,Adts.flushFrames(1024,2049))
        assertEquals(8,Adts.flushFrames(Long.MAX_VALUE,Int.MAX_VALUE))
    }

    @Test fun preservePartialPcmAtEveryPossibleEndOffset() {
        for (clock in listOf(0L, 1024L * 1_000_000_000L)) {
            for (remainder in 0 until Adts.SAMPLES) {
                val input = clock + remainder
                val zeros = Adts.paddingSamples(input)
                assertTrue(zeros in 0 until Adts.SAMPLES)
                assertEquals(0L, (input + zeros) % Adts.SAMPLES)
                assertEquals(remainder == 0, zeros == 0)
            }
        }
        // A 90-second segment ends 384 samples past its last complete frame.
        assertEquals(640, Adts.paddingSamples(90L * Adts.RATE))
    }

    @Test fun everyPossibleByteCutPreservesExactlyTheCompleteFrames() {
        val sizes = listOf(11, 8, 300, 257, 898)
        val bytes = sizes.fold(byteArrayOf()) { stream, size -> stream + frame(size - Adts.HEADER) }
        val ends = sizes.runningFold(0, Int::plus)
        for (cut in 0..bytes.size) {
            val scan = Adts.scan(bytes.copyOf(cut))
            assertEquals(ends.count { it <= cut } - 1, scan.frames.toInt())
            assertEquals(ends.last { it <= cut }, scan.bytes)
        }
    }

    @Test fun corruptHeaderCannotMakeScannerResynchronizeInsidePayload() {
        val damaged = frame()
        damaged[0] = 0
        val bytes = frame() + damaged + frame()
        assertEquals(Adts.Scan(1, frame().size), Adts.scan(bytes))
        val random = Random(4217)
        repeat(400) {
            val trial = random.nextBytes(500)
            val found = Adts.scan(trial)
            assertTrue(found.bytes in 0..trial.size)
        }
    }

    @Test fun inspectionLeavesTheTornSourceUntouched() {
        val file = temp.newFile("zero.part")
        val valid = frame() + frame(84)
        val original = valid + frame().copyOf(27)
        file.writeBytes(original)
        repeat(2) {
            assertEquals(Adts.Scan(2, valid.size), Adts.inspect(file))
            assertArrayEquals(original, file.readBytes())
        }
    }

    @Test fun wallClockGapsDoNotStretchMediaOffsets() {
        val folder = temp.newFolder()
        File(folder, "0000000000000003_1750000010000.aac").writeBytes(frame())
        File(folder, "0000000000000000_1750000000000.aac").writeBytes(frame() + frame() + frame())
        File(folder, "0000000000000004_1750000020000.part").writeBytes(frame())
        val segments = Segment.read(folder)
        assertEquals(2, segments.size)
        assertEquals(10_000L, segments.last().startedAt - segments.first().startedAt)
        assertEquals(128L, segments.last().offsetMs)
        assertEquals(170L, segments.sumOf { it.durationMs })
    }

    @Test fun timelineLabelsSeekExactlyAndDiscardTheDecoderPrefix() {
        val offsets = listOf(0L,1L,2L,3L,234L,352L,704L,70_400L,739_125_000L)
        for (frame in offsets) {
            val beginning = Adts.ms(frame)
            assertEquals(frame,Adts.frameAt(beginning))
            if (frame > 0) assertEquals(frame-1,Adts.frameAt(beginning-1))
            for (millisecond in beginning until Adts.ms(frame+1)) {
                val seek = Adts.seek(millisecond,frame+1)
                assertTrue(seek.skipSamples in 0 until 3*Adts.SAMPLES)
                assertEquals(millisecond,seek.positionMs)
                val target = maxOf(frame*Adts.SAMPLES,millisecond*Adts.RATE/1000)
                assertEquals(target,seek.firstFrame*Adts.SAMPLES+seek.skipSamples)
            }
        }
        assertEquals(0L,Adts.seek(-1000,704).positionMs)
        assertEquals(Adts.ms(704)-1,Adts.seek(Long.MAX_VALUE,704).positionMs)
        assertThrows(IllegalArgumentException::class.java) { Adts.seek(0,0) }
    }

    @Test fun playbackChecksTheIndividualSegmentBeforeDecoding() {
        val file = temp.newFile("test.aac")
        val packet = frame()
        file.writeBytes(packet)
        val segment = Segment(file,0,1,1)
        assertArrayEquals(packet,segment.audio())
        file.appendBytes(packet)
        assertThrows(IllegalStateException::class.java) { segment.audio() }
        file.writeBytes(ByteArray(8192))
        assertThrows(IllegalArgumentException::class.java) { segment.audio() }
    }

    @Test fun longSessionsStayOnOneClock() {
        val hours = listOf(1, 10, 24, 24 * 365)
        for (h in hours) {
            val goal = 3_600_000L * h
            val frames = Adts.frameAt(goal)
            assertTrue(goal - Adts.ms(frames) in 0L..43L)
            assertEquals((frames / 3) * 128L + (frames % 3) * 128 / 3, Adts.ms(frames))
        }
        var total = 0L
        repeat(3000) { i ->
            val start = i.toLong() * Adts.SEGMENT_FRAMES
            total += Segment(File("unused"), start, Adts.SEGMENT_FRAMES.toLong(), 0).durationMs
        }
        assertEquals(Adts.ms(3000L * Adts.SEGMENT_FRAMES), total)
    }
}
