package org.chronicleatlas.app

import androidx.test.ext.junit.runners.AndroidJUnit4
import org.json.JSONObject
import org.junit.Assert.*
import org.junit.Test
import org.junit.runner.RunWith
import java.io.InputStream
import java.util.UUID

@RunWith(AndroidJUnit4::class)
class FolderReaderTest {
    private val source = UUID.randomUUID().toString()
    private val packet = ByteArray(96).also { Adts.header(it,it.size-Adts.HEADER) }
    private val wall = 1_750_000_000_000L
    private val sha = AudioIntegrity.digest().digest(packet).joinToString("") { "%02x".format(it.toInt() and 255) }
    private val receipt = "0000000000000000_1750000000000.receipt.json"
    private val audio = "0000000000000000_1750000000000.aac"

    private class Tree : RestoreFolder {
        val files = linkedMapOf<String,ByteArray>()
        var reversed = false
        var audioOpens = 0
        override fun children(accept: (String,String) -> Unit) {
            val ordered = if (reversed) files.keys.reversed() else files.keys.toList()
            ordered.forEach { accept(it,"handle/$it") }
        }
        override fun <T> read(document: String, consume: (InputStream) -> T): T {
            require(document.startsWith("handle/"))
            if (document.endsWith(".aac")) audioOpens++
            return files.getValue(document.removePrefix("handle/")).inputStream().use(consume)
        }
    }

    private fun Tree.segment(start: Long, suffix: String = "", session: String = source) {
        val base = start.toString().padStart(16,'0') + "_" + (wall + start*65_000)
        val name = "$base$suffix.aac"
        files[name] = packet
        files["$base.receipt$suffix.json"] = JSONObject().put("schema","chronicle.backup.segment.v1")
            .put("sessionId",session).put("startFrame",start).put("frames",1)
            .put("sampleRate",Adts.RATE).put("samplesPerFrame",Adts.SAMPLES)
            .put("startedAt",wall + start*65_000).put("offsetMs",Adts.ms(start))
            .put("durationMs",Adts.ms(start+1)-Adts.ms(start))
            .put("audio",name).put("bytes",packet.size).put("sha256",sha).toString().toByteArray()
    }

    private fun Tree.rewrite(change: (String) -> String) {
        files[receipt] = change(files.getValue(receipt).toString(Charsets.UTF_8)).toByteArray()
    }

    @Test fun sessionPrefixIgnoresOrphansAndVerifiesRetryAudioIndependently() {
        val folder = Tree().apply {
            segment(1)
            segment(0)
            segment(0," (1)")
            files["orphan.aac"] = byteArrayOf()
        }
        val preview = FolderReader.preview(folder)
        assertEquals("folder",preview.sourceType)
        assertEquals(source,preview.sourceSessionId)
        assertEquals(2,preview.segments)
        assertEquals(1,preview.unreferencedAudio)
        assertEquals(1,preview.duplicateReceipts)
        assertEquals(2L*packet.size,preview.bytes)
        assertEquals(Adts.ms(2),preview.durationMs)
        assertEquals(wall+65_000+Adts.ms(2)-Adts.ms(1),preview.endedAt)
        assertEquals(0,folder.audioOpens)
        folder.reversed = true
        val rows = mutableListOf<RestorePiece>()
        FolderReader.extract(folder,preview,{}) { piece, bytes ->
            rows.add(piece)
            assertArrayEquals(packet,bytes)
        }
        assertEquals(listOf(0L,1L),rows.map { it.start })
        assertEquals(3,folder.audioOpens)
        folder.files[audio.replace(".aac"," (1).aac")] = packet.clone().apply { this[lastIndex] = 1 }
        assertTrue(runCatching { FolderReader.extract(folder,preview,{}) { _,_ -> } }.isFailure)
    }

    @Test fun aCompleteReceiptBindsTheLastSegmentAndBothWallTimes() {
        val tree = Tree().apply { segment(0); segment(1) }
        val expected = BackupEnd(source)
        expected.append(RestorePiece(0,1,wall,packet.size),sha)
        expected.append(RestorePiece(1,1,wall+65_000,packet.size),sha)
        val receipt = expected.encode()
        assertFalse(FolderReader.preview(tree).hasEndReceipt)
        tree.files[BackupEnd.NAME] = receipt.copyOf(8)
        assertFalse(FolderReader.preview(tree).hasEndReceipt)
        tree.files["session.complete (1).txt"] = receipt
        assertTrue(FolderReader.preview(tree).hasEndReceipt)
        tree.rewrite { JSONObject(it).put("startedAt",wall+100).toString() }
        assertTrue(runCatching { FolderReader.preview(tree) }.isFailure)
        tree.segment(0)
        tree.files.keys.removeAll { it.startsWith("0000000000000001_") }
        assertTrue(runCatching { FolderReader.preview(tree) }.isFailure)
    }

    @Test fun onlyAnExactShortWriteBesideAValidRetryCanBeIgnored() {
        val folder = Tree().apply { segment(0) }
        val full = folder.files.getValue(receipt)
        val retry = receipt.replace(".json"," (1).json")
        folder.files[receipt] = full.copyOf(32)
        assertTrue(runCatching { FolderReader.preview(folder) }.isFailure)
        folder.files[retry] = full
        val preview = FolderReader.preview(folder)
        assertEquals(1,preview.partialReceiptRetries)
        assertEquals(0,preview.duplicateReceipts)
        FolderReader.extract(folder,preview,{}) { _,data -> assertArrayEquals(packet,data) }
        folder.files[receipt] = full.copyOf(32).apply { this[6] = 0 }
        assertTrue(runCatching { FolderReader.preview(folder) }.isFailure)
        folder.files[receipt] = full.copyOf(32)
        folder.files.remove(retry)
        folder.files[retry.replace(wall.toString(),(wall+1).toString())] = full
        assertTrue(runCatching { FolderReader.preview(folder) }.isFailure)
    }

    @Test fun missingMiddleUnsafeNameMixedSessionAndConflictsFailClosed() {
        fun invalid(block: Tree.() -> Unit) {
            val folder = Tree().apply { segment(0); block() }
            assertTrue("Invalid folder accepted",runCatching { FolderReader.preview(folder) }.isFailure)
        }
        invalid { files.remove(audio) }
        invalid { files.clear(); segment(1) }
        invalid { segment(2) }
        invalid { segment(1,session=UUID.randomUUID().toString()) }
        invalid { files[receipt] = ByteArray(8193) }
        invalid { files["unrelated.json"] = files.getValue(receipt) }
        invalid { rewrite { it.replace(audio,"../escape.aac") } }
        invalid { rewrite { it.replace("24000","\"24000\"") } }
        invalid { rewrite { it.replace("24000","24000,\"frames\":1") } }
        invalid { segment(0," (1)"); rewrite { it.replace(sha,"0".repeat(64)) } }
    }

    @Test fun sourceChangesAndPartialReadsCannotBePublished() {
        val folder = Tree().apply { segment(0) }
        val preview = FolderReader.preview(folder)
        for (bad in listOf(packet.copyOf(80),packet+byteArrayOf(1),packet.clone().apply { this[0] = 9 })) {
            folder.files[audio] = bad
            val ex = runCatching { FolderReader.extract(folder,preview,{}) { _,_ -> error("emitted") } }
            assertEquals("format",(ex.exceptionOrNull() as RestoreIssue).code)
        }
        folder.segment(0)
        folder.segment(1)
        val result = runCatching { FolderReader.extract(folder,preview,{}) { _,_ -> error("emitted") } }
        assertEquals("changed",(result.exceptionOrNull() as RestoreIssue).code)
    }
}
