package org.chronicleatlas.app

import android.app.Activity
import android.app.Instrumentation
import android.content.ContentValues
import android.content.Context
import android.content.Intent
import android.content.IntentFilter
import android.os.SystemClock
import android.provider.MediaStore
import androidx.test.core.app.ApplicationProvider
import androidx.test.ext.junit.runners.AndroidJUnit4
import androidx.test.filters.SdkSuppress
import androidx.test.platform.app.InstrumentationRegistry
import org.json.JSONObject
import org.junit.Assert.*
import org.junit.Test
import org.junit.runner.RunWith
import java.io.ByteArrayOutputStream
import java.io.File
import java.util.UUID
import java.util.zip.CRC32
import java.util.zip.ZipEntry
import java.util.zip.ZipInputStream
import java.util.zip.ZipOutputStream

/** All fixtures are frame-shaped synthetic bytes. Playback and ASR are deliberately never started. */
@RunWith(AndroidJUnit4::class)
class TimelineRestoreTest {
    private val ctx get() = ApplicationProvider.getApplicationContext<Context>()
    private val sourceId = UUID.randomUUID().toString()
    private val first = 1_200_000_000_000L
    private val second = first + 70_000L
    private val packet = ByteArray(128) { 0x45 }.also { Adts.header(it,it.size-Adts.HEADER) }
    private val media = ByteArray(703 * packet.size) { packet[it % packet.size] }

    private fun exported(): ByteArray {
        val audio = File.createTempFile("restore",".aac",ctx.cacheDir)
        val tail = File.createTempFile("restore",".aac",ctx.cacheDir)
        return try {
            audio.writeBytes(media.copyOfRange(0,700*packet.size))
            tail.writeBytes(media.copyOfRange(700*packet.size,media.size))
            val output = ByteArrayOutputStream()
            Timeline.write(output,sourceId,listOf(
                Segment(audio,0,700,first),Segment(tail,700,3,second)),true)
            output.toByteArray()
        } finally { audio.delete(); tail.delete() }
    }

    private fun changed(archive: ByteArray, edit: (String) -> String = { it },
                        audio: ByteArray = media, extra: Boolean = false): ByteArray {
        val text = ZipInputStream(archive.inputStream()).use {
            checkNotNull(it.nextEntry)
            it.readBytes().toString(Charsets.UTF_8)
        }
        val output = ByteArrayOutputStream()
        ZipOutputStream(output).use {
            it.putNextEntry(ZipEntry("timeline.json"))
            it.write(edit(text).toByteArray())
            it.closeEntry()
            it.putNextEntry(ZipEntry("recording.aac").apply {
                method = ZipEntry.STORED
                size = audio.size.toLong()
                compressedSize = size
                setCrc(CRC32().apply { update(audio) }.value)
            })
            it.write(audio)
            it.closeEntry()
            if (extra) {
                it.putNextEntry(ZipEntry("extra.txt"))
                it.closeEntry()
            }
        }
        return output.toByteArray()
    }

    private fun rejected(bytes: ByteArray, expected: RestorePreview? = null) {
        val result = runCatching {
            val plan = expected ?: TimelineReader.preview(bytes.inputStream())
            TimelineReader.extract(bytes.inputStream(),plan,{}) { _, _ -> }
        }
        assertTrue("Invalid archive accepted",result.isFailure)
    }

    @Test fun rejectsAlteredFramesAmbiguousManifestAndMissingDirectory() {
        val bytes = exported()
        val plan = TimelineReader.preview(bytes.inputStream())
        assertEquals(sourceId,plan.sourceSessionId)
        assertEquals(first,plan.startedAt)
        assertEquals(second+Adts.ms(703)-Adts.ms(700),plan.endedAt)
        val restored = ByteArrayOutputStream()
        TimelineReader.extract(bytes.inputStream(),plan,{}) { _, piece -> restored.write(piece) }
        assertArrayEquals(media,restored.toByteArray())
        rejected(bytes.copyOf(bytes.size-1))
        rejected(bytes.copyOf(bytes.size-120))
        rejected(bytes.clone().apply { this[size-2000] = 0x33 })
        rejected(changed(bytes,extra=true))
        rejected(changed(bytes,{ it.replace("24000","24001") }))
        rejected(changed(bytes,{ it.replace("24000","\"24000\"") }))
        rejected(changed(bytes,{ it.replace("24000","24000,\"sampleRate\":24000") }))
        rejected(changed(bytes,{ it.replace("byteOffset\":0","byteOffset\":1") }))
        rejected(changed(bytes,{ it.replace(sourceId,"../unsafe") }))
        rejected(changed(bytes,{ it.replace(sourceId,"a".repeat(8192)) }))
        rejected(changed(bytes,audio=media.clone().apply { this[0] = 0 }))
        rejected(changed(bytes,{ it.replace(first.toString(),(first+1).toString()) }),plan)
    }

    @Test fun storageCancellationAndCorruptionLeaveNoPublishedOrStagedCopies() {
        val bytes = exported()
        val plan = TimelineReader.preview(bytes.inputStream())
        val token = UUID.randomUUID().toString()
        var stop = false
        fun attempt(payload: ByteArray, cancelAfterFirst: Boolean): Throwable? {
            val result = runCatching {
                val check = { if (stop) throw RestoreIssue("cancelled") }
                RestoreArchive.store(ctx,plan,token,7,check,
                    { emit -> TimelineReader.extract(payload.inputStream(),plan,check,emit) },
                    { count, _ -> if (cancelAfterFirst && count == 1) stop = true }
                ) { _,_ -> error("Unexpected commit") }
            }
            assertFalse(Archive.staging(ctx,token).exists())
            assertFalse(Archive.duplicate(ctx,sourceId))
            return result.exceptionOrNull()
        }
        try {
            InputFactory.availableBytes = plan.requiredBytes - 1
            assertEquals("storage",(attempt(bytes,false) as RestoreIssue).code)
            InputFactory.availableBytes = null
            assertEquals("cancelled",(attempt(bytes,true) as RestoreIssue).code)
            stop = false
            assertEquals("format",(attempt(bytes.copyOf(bytes.size-1),false) as RestoreIssue).code)
        } finally { InputFactory.availableBytes = null }
    }

    @Test @SdkSuppress(minSdkVersion = 29)
    fun readOnlyPickerRequiresFreshConfirmationAndKeepsImportedAudioLocal() {
        val instrumentation = InstrumentationRegistry.getInstrumentation()
        val resolver = ctx.contentResolver
        val uri = checkNotNull(resolver.insert(MediaStore.Downloads.EXTERNAL_CONTENT_URI,ContentValues().apply {
            put(MediaStore.MediaColumns.DISPLAY_NAME,"synthetic-timeline.zip")
            put(MediaStore.MediaColumns.MIME_TYPE,"application/zip")
            put(MediaStore.MediaColumns.IS_PENDING,1)
        }))
        val bytes = exported()
        val monitor = instrumentation.addMonitor(IntentFilter(Intent.ACTION_OPEN_DOCUMENT).apply {
            addCategory(Intent.CATEGORY_OPENABLE)
            addDataType("application/zip")
        },Instrumentation.ActivityResult(Activity.RESULT_OK,Intent().setData(uri)),true)
        val screen = openTestScreen()
        lateinit var activity: MainActivity
        var restored: String? = null
        fun call(action: String, vararg options: Pair<String,Any>): JSONObject {
            val request = JSONObject().put("action",action)
            for ((key,value) in options) request.put(key,value)
            return TimelineRestore.call(activity,request,false)
        }
        fun expect(state: String): JSONObject {
            val until = SystemClock.elapsedRealtime()+15_000
            while (true) {
                val status = TimelineRestore.status(ctx)
                val current = status.getString("state")
                if (current == state) return status
                check(current != "failed" && SystemClock.elapsedRealtime()<until) {
                    "Restore expected $state, received $current " + status.optString("errorCode")
                }
                Thread.sleep(50)
            }
        }
        try {
            checkNotNull(resolver.openOutputStream(uri,"w")).use { it.write(bytes) }
            screen.onActivity { activity = it }
            val pendingBefore = Integration.db(ctx).pending()
            assertEquals("consent",call("restoreTimeline").getString("errorCode"))
            assertTrue(call("restoreTimeline","consent" to true).getBoolean("ok"))
            val old = expect("preview").getString("previewId")
            assertFalse(Archive.duplicate(ctx,sourceId))
            assertTrue(call("cancelRestore").getBoolean("ok"))
            expect("cancelled")
            call("dismissRestore")
            assertTrue(call("restoreTimeline","consent" to true).getBoolean("ok"))
            val summary = expect("preview")
            assertTrue(monitor.hits >= 2)
            assertEquals(media.size.toLong(),summary.getLong("totalBytes"))
            assertEquals(2,summary.getInt("totalSegments"))
            assertEquals(Archive.days(ctx),summary.getInt("retentionDays"))
            val previewId = summary.getString("previewId")
            fun confirm(token: String) = call("confirmRestore","consent" to true,
                "previewId" to token,"retentionDays" to 7)
            assertEquals("changed",confirm(old).getString("errorCode"))
            InputFactory.availableBytes = summary.getLong("requiredBytes")-1
            assertEquals("storage",confirm(previewId).getString("errorCode"))
            InputFactory.availableBytes = null
            assertTrue(confirm(previewId).getBoolean("ok"))
            val id = expect("completed").getString("id")
            restored = id
            assertNotEquals(sourceId,id)
            val row = checkNotNull(Archive.read(Archive.dir(ctx,id)))
            assertEquals("timeline",row.getString("origin"))
            assertEquals(sourceId,row.getString("sourceSessionId"))
            assertEquals(7,row.getInt("retentionDays"))
            assertFalse(Archive.expired(row))
            assertTrue(Archive.expired(row,row.getLong("importedAt")+7*86_400_000L))
            assertFalse(row.getBoolean("recovered"))
            assertFalse(BackupGrant("test","tree",id,true).includes(row))
            assertEquals("verified",AudioIntegrity.audit(ctx,id).getString("state"))
            val chunks = Archive.segments(ctx,id)
            assertEquals(listOf(first,second),chunks.map { it.startedAt })
            assertArrayEquals(media,chunks[0].audio()+chunks[1].audio())
            assertEquals(pendingBefore,Integration.db(ctx).pending())
            call("dismissRestore")
            call("restoreTimeline","consent" to true)
            assertEquals("duplicate",expect("failed").getString("errorCode"))
            assertArrayEquals(bytes,checkNotNull(resolver.openInputStream(uri)).use { it.readBytes() })
        } finally {
            InputFactory.availableBytes = null
            instrumentation.removeMonitor(monitor)
            resolver.delete(uri,null,null)
            call("dismissRestore")
            restored?.let { if (Archive.dir(ctx,it).exists()) Archive.delete(ctx,it) }
            screen.finishTestScreen()
        }
    }
}
