package org.chronicleatlas.app

import android.content.Context
import androidx.test.core.app.ApplicationProvider
import androidx.test.ext.junit.runners.AndroidJUnit4
import org.json.JSONObject
import org.junit.After
import org.junit.Assert.*
import org.junit.Before
import org.junit.Test
import org.junit.runner.RunWith
import java.io.File
import java.io.IOException
import java.util.UUID
import java.util.concurrent.CountDownLatch
import java.util.concurrent.Executors
import java.util.concurrent.TimeUnit

/** Synthetic packets and a write-once provider. No folders are picked or external files created. */
@RunWith(AndroidJUnit4::class)
class BackupTest {
    private val ctx get() = ApplicationProvider.getApplicationContext<Context>()
    private val dbName = "test-" + UUID.randomUUID() + ".db"
    private val packet = ByteArray(96).also { Adts.header(it, it.size - Adts.HEADER) }
    private val target = Provider()
    private lateinit var id: String
    private lateinit var items: List<BackupItem>
    private lateinit var store: BackupQueue
    private var enabled = true
    private fun copy() = BackupTransfer(ctx,store,target) { enabled }.copy(checkNotNull(store.next()))

    private class Provider : BackupTarget {
        override val root = "tree"
        var grant = true
        var directories = 0
        val names = mutableMapOf<String,String>()
        val files = mutableMapOf<String,ByteArray>()
        var onRead: (String) -> Unit = {}
        var onOpen: (BackupLease) -> Unit = {}
        override fun allowed() = grant
        override fun directory(parent: String, name: String, lease: BackupLease): String {
            directories++
            return "$parent/$name"
        }
        override fun create(parent: String, name: String, type: String, lease: BackupLease): String {
            val key = names.size.toString()
            names[key] = if (name == BackupEnd.NAME) name else "provider-$key-$name"
            return key
        }
        override fun displayName(doc: String, lease: BackupLease) = names.getValue(doc)
        override fun writeNew(doc: String, bytes: ByteArray, lease: BackupLease) {
            onOpen(lease)
            lease.checkActive()
            check(!files.containsKey(doc))
            files[doc] = bytes.copyOf()
        }
        override fun matches(doc: String, bytes: ByteArray, lease: BackupLease): Boolean {
            onRead(doc)
            return files[doc]?.contentEquals(bytes) == true
        }
    }

    @Before fun create() {
        check(Capture.id == null && AudioBackup.scope(ctx) == null)
        val row = Archive.new(ctx)
        id = row.getString("id")
        val journal = Journal(ctx,row)
        journal.append(packet,packet.size,1_750_000_000_000L)
        journal.seal()
        journal.append(packet,packet.size,1_750_000_003_000L)
        journal.finish()
        Capture.reset()
        items = Archive.segments(ctx,id).mapIndexed { i, segment ->
            BackupItem(id,segment.startFrame,i,segment.file.name)
        }
        store = BackupQueue(ctx,dbName)
    }

    @After fun cleanup() {
        if (::store.isInitialized) store.close()
        ctx.deleteDatabase(dbName)
        if (::id.isInitialized) {
            Capture.reset()
            if (Archive.dir(ctx,id).isDirectory) Archive.delete(ctx,id)
        }
    }

    @Test fun newScopeDoesNotIncludeHistoricalRecordingsByDefault() {
        assertEquals("off",AudioBackup.status(ctx).getString("state"))
        val prior = checkNotNull(Archive.read(Archive.dir(ctx,id)))
        val grant = BackupGrant("new","tree",null,false)
        assertFalse(grant.includes(prior))
        assertFalse(grant.includes(prior.put("backupScope","old")))
        assertTrue(grant.copy(current=id).includes(prior))
        assertTrue(grant.copy(includeExisting=true).includes(prior))
        assertTrue(grant.includes(prior.put("backupScope","new")))
    }

    @Test fun repeatedBackfillCopiesEachSegmentOnceAndKeepsBothClocks() {
        repeat(3) { store.insert(items,2) }
        assertEquals(2,store.summary().getInt("pending"))
        copy()
        store.insert(items,2)
        copy()
        assertNull(store.next())
        assertEquals(2,target.directories)
        assertEquals(4,target.files.size)
        assertArrayEquals(packet,target.files["0"])
        val first = JSONObject(target.files.getValue("1").toString(Charsets.UTF_8))
        val second = JSONObject(target.files.getValue("3").toString(Charsets.UTF_8))
        assertEquals("chronicle.backup.segment.v1",first.getString("schema"))
        assertEquals(id,first.getString("sessionId"))
        assertEquals(0L,first.getLong("startFrame"))
        assertEquals(1L,first.getLong("frames"))
        assertEquals(target.names.getValue("0"),first.getString("audio"))
        assertEquals(packet.size,first.getInt("bytes"))
        assertEquals(AudioIntegrity.digest().digest(packet).joinToString("") {
            "%02x".format(it.toInt() and 255)
        },first.getString("sha256"))
        assertEquals(Adts.ms(1),second.getLong("offsetMs"))
        assertEquals(Adts.ms(2)-Adts.ms(1),second.getLong("durationMs"))
        assertEquals(1_750_000_003_000L,second.getLong("startedAt"))
        val summary = store.summary()
        assertEquals(2,summary.getInt("verified"))
        assertEquals(packet.size*2,summary.getInt("verifiedBytes"))
        assertTrue(summary.getLong("lastVerifiedAt") > 0)
        store.remove(id)
        for (field in listOf("verified","verifiedBytes","pending","skipped","lastVerifiedAt"))
            assertEquals(0L,store.summary().getLong(field))
        assertEquals(4,target.files.size)
    }

    @Test fun endReceiptWaitsForEverySegmentAndResumesTheSameReadback() {
        store.insert(items,2)
        repeat(2) { store.complete(id,2) }
        assertEquals(1,store.summary().getInt("pendingCompletions"))
        assertNull(store.nextCompletion())
        copy()
        assertNull(store.nextCompletion())
        copy()
        val transfer = BackupTransfer(ctx,store,target) { enabled }
        target.onRead = { if (it == "4") throw IOException() }
        assertTrue(runCatching { transfer.copy(checkNotNull(store.nextCompletion())) }
            .exceptionOrNull() is IOException)
        assertEquals(0,store.summary().getInt("completedSessions"))
        assertEquals(2,store.summary().getInt("verified"))
        store.close()
        store = BackupQueue(ctx,dbName)
        val pending = checkNotNull(store.nextCompletion())
        assertEquals("4",pending.receipt)
        target.onRead = {}
        BackupTransfer(ctx,store,target) { enabled }.copy(pending)
        assertNull(store.nextCompletion())
        assertEquals(5,target.files.size)
        val text = target.files.getValue("4").toString(Charsets.US_ASCII)
        assertTrue(text.startsWith("chronicle.backup.end.v1\n$id\n2\n2\n85\n192\n"))
        assertEquals(0,store.summary().getInt("pendingCompletions"))
        assertEquals(1,store.summary().getInt("completedSessions"))
        store.remove(id)
        assertEquals(0,store.summary().getInt("completedSessions"))
        assertEquals(5,target.files.size)
    }

    @Test fun aSkippedSegmentCannotProduceAnEndReceipt() {
        store.insert(items,2)
        copy()
        store.finish(checkNotNull(store.next()),null)
        store.complete(id,2)
        BackupTransfer(ctx,store,target) { enabled }.copy(checkNotNull(store.nextCompletion()))
        assertEquals(2,target.files.size)
        assertNull(store.nextCompletion())
        assertEquals(0,store.summary().getInt("completedSessions"))
        assertEquals(0,store.summary().getInt("pendingCompletions"))
    }

    @Test fun lostReadAcknowledgementSurvivesReopenWithoutRewritingAudio() {
        store.insert(items.take(1),1)
        target.onRead = { throw IOException() }
        assertTrue(runCatching { copy() }.exceptionOrNull() is IOException)
        assertEquals(1,target.files.size)
        assertEquals(0,store.summary().getInt("verified"))
        store.close()
        store = BackupQueue(ctx,dbName)
        assertEquals("0",store.next()?.audio)
        target.onRead = {}
        copy()
        assertEquals(2,target.files.size)
        assertEquals(1,store.summary().getInt("verified"))
    }

    @Test fun damagedReceiptIsUnacknowledgedAndNeverOverwritten() {
        store.insert(items.take(1),1)
        target.onRead = { if(it == "1") target.files[it] = byteArrayOf(3) }
        assertTrue(runCatching { copy() }.isFailure)
        assertEquals(0,store.summary().getInt("verified"))
        assertEquals(1,store.summary().getInt("pending"))
        target.onRead = {}
        copy()
        assertEquals(1,store.summary().getInt("verified"))
        assertEquals(3,target.files.size)
        assertArrayEquals(byteArrayOf(3),target.files.getValue("1"))
    }

    @Test fun revocationAndDisableBlockFollowingMutations() {
        store.insert(items,2)
        target.grant = false
        assertTrue(runCatching { copy() }.exceptionOrNull() is SecurityException)
        assertEquals(0,target.directories)
        target.grant = true
        target.onRead = { target.grant = false }
        assertTrue(runCatching { copy() }.exceptionOrNull() is SecurityException)
        assertEquals(1,target.names.size)
        target.grant = true
        target.onRead = { enabled = false }
        assertTrue(runCatching { copy() }.exceptionOrNull() is ObsoleteCopy)
        assertEquals(1,target.names.size)
        assertEquals(2,store.summary().getInt("pending"))
        store.clear()
        assertNull(store.next())
        assertEquals(0,store.summary().getInt("pending"))
        assertEquals(1,target.files.size)
    }

    @Test fun deletingTheSessionDuringReadbackStopsTheReceipt() {
        store.insert(items,2)
        target.onRead = { Archive.delete(ctx,id) }
        assertTrue(runCatching { copy() }.exceptionOrNull() is ObsoleteCopy)
        assertEquals(1,target.names.size)
        assertEquals(0,store.summary().getInt("verified"))
        assertArrayEquals(packet,target.files["0"])
    }

    @Test fun stalledProviderOpenDoesNotBlockDeletionOrASeparateCapture() {
        store.insert(items,2)
        val entered = CountDownLatch(1)
        val release = CountDownLatch(1)
        val executor = Executors.newFixedThreadPool(2)
        target.onOpen = {
            entered.countDown()
            check(release.await(12,TimeUnit.SECONDS))
        }
        val transfer = executor.submit<Throwable?> { runCatching { copy() }.exceptionOrNull() }
        try {
            check(entered.await(5,TimeUnit.SECONDS))
            val local = executor.submit {
                val other = Journal(ctx,Archive.new(ctx))
                try {
                    Capture.transition("recording")
                    other.append(packet,packet.size,1_750_000_001_000L)
                    check(Capture.command("pause"))
                    other.seal()
                    Capture.transition("paused")
                    Archive.delete(ctx,id)
                    check(Capture.command("resume"))
                    Capture.transition("recording")
                    other.append(packet,packet.size,1_750_000_002_000L)
                    check(Capture.command("stop"))
                    other.finish()
                    Capture.reset()
                    check(AudioIntegrity.audit(ctx,other.id).getString("state") == "verified")
                } finally {
                    Capture.reset()
                    if (Archive.dir(ctx,other.id).exists()) Archive.delete(ctx,other.id)
                }
            }
            local.get(6,TimeUnit.SECONDS)
            assertFalse(transfer.isDone)
            release.countDown()
            assertTrue(transfer.get(3,TimeUnit.SECONDS) is ObsoleteCopy)
            assertTrue(target.files.isEmpty())
            assertEquals(0,store.summary().getInt("verified"))
        } finally {
            release.countDown()
            executor.shutdownNow()
            executor.awaitTermination(3,TimeUnit.SECONDS)
        }
    }

    @Test fun liveSealsGetPriorityWithoutStarvingEitherSideOfTheIndex() {
        val chunks = (0 until 8).map {
            BackupItem("live",it.toLong(),it,"synthetic.aac",expectedBytes=100)
        }
        store.insert(chunks,8)
        store.insert(listOf(chunks.first().copy(session="earlier"),
            chunks.first().copy(session="past")),1)
        assertEquals(1000L,store.summary().getLong("pendingBytes"))
        assertEquals(0,store.summary().getInt("pendingUnknown"))
        val order = mutableListOf<String>()
        repeat(10) {
            val next = checkNotNull(store.next("live"))
            order.add(next.session)
            store.finish(next,next.expectedBytes)
        }
        assertEquals(listOf("live","live","live","earlier","live","live","live","past","live","live"),order)
        assertEquals(0,store.summary().getInt("pendingBytes"))
        assertEquals(1000L,store.summary().getLong("verifiedBytes"))
        assertTrue(store.indexed("live",8))
        assertFalse(store.indexed("live",9))
    }

    @Test fun migratedPendingSizesAreUnknownUntilMeasuredAndPartialHandlesSurvive() {
        store.close()
        ctx.openOrCreateDatabase(dbName,Context.MODE_PRIVATE,null).use { old ->
            old.execSQL("CREATE TABLE folders(alias TEXT PRIMARY KEY, uri TEXT NOT NULL)")
            old.execSQL("""CREATE TABLE jobs(session TEXT NOT NULL, start INTEGER NOT NULL,
                ordinal INTEGER NOT NULL, name TEXT NOT NULL, audio TEXT, receipt TEXT,
                state INTEGER NOT NULL DEFAULT 0, bytes INTEGER NOT NULL DEFAULT 0,
                checked INTEGER NOT NULL DEFAULT 0, PRIMARY KEY(session,start))""")
            old.execSQL("CREATE INDEX next_job ON jobs(state,session,start)")
            old.execSQL("CREATE INDEX last_verified ON jobs(checked)")
            old.execSQL("CREATE TABLE summary(pending INTEGER,verified INTEGER,skipped INTEGER,bytes INTEGER,checked INTEGER)")
            old.execSQL("INSERT INTO summary VALUES(1,1,0,100,42)")
            old.execSQL("INSERT INTO jobs VALUES('a',0,0,'a.aac','a','r',1,100,42)")
            old.execSQL("INSERT INTO jobs VALUES('a',1,1,'b.aac','partial',NULL,0,0,0)")
            old.version = 1
        }
        store = BackupQueue(ctx,dbName)
        val old = store.summary()
        assertEquals(100,old.getInt("verifiedBytes"))
        assertEquals(1,old.getInt("pendingUnknown"))
        assertEquals(0,old.getInt("pendingBytes"))
        assertFalse(store.indexed("a",2))
        val pending = checkNotNull(store.next())
        assertEquals("partial",pending.audio)
        repeat(2) { store.insert(listOf(pending.copy(expectedBytes=120)),2) }
        assertEquals(0,store.summary().getInt("pendingUnknown"))
        assertEquals(120,store.summary().getInt("pendingBytes"))
        assertTrue(store.indexed("a",2))
        store.finish(pending,120L)
        assertEquals(220,store.summary().getInt("verifiedBytes"))
        assertEquals(0,store.summary().getInt("pendingBytes"))
        assertNull(store.next())
        store.remove("a")
        assertEquals(0,store.summary().getInt("verifiedBytes"))
    }

    @Test fun activeCaptureReservesSpaceBeforeAnyProviderWriteAndOffloadCanResume() {
        val current = Archive.new(ctx).getString("id")
        try {
            store.insert(items.map { it.copy(expectedBytes=packet.size.toLong()) },2)
            InputFactory.availableBytes = Capture.RESERVE_BYTES + 1024L
            assertTrue(runCatching { copy() }.exceptionOrNull() is BackupStoragePressure)
            assertEquals(2,store.summary().getInt("pending"))
            assertEquals(packet.size*2,store.summary().getInt("pendingBytes"))
            assertEquals(0,target.directories)
            Capture.reset()
            copy()
            assertEquals(1,store.summary().getInt("verified"))
        } finally {
            InputFactory.availableBytes = null
            Capture.reset()
            Archive.delete(ctx,current)
        }
    }

    @Test fun expiredJobsCannotStartCopyingBeforeColdStartMaintenance() {
        val folder = Archive.dir(ctx,id)
        val row = checkNotNull(Archive.read(folder)).put("retentionDays",1)
            .put("startedAt",System.currentTimeMillis()-86_400_001L)
        Archive.write(folder,row)
        store.insert(items.map { it.copy(expectedBytes=packet.size.toLong()) },2)
        copy()
        assertEquals(packet.size,store.summary().getInt("pendingBytes"))
        assertEquals(1,store.summary().getInt("skipped"))
        assertEquals(0,target.directories)
        assertTrue(folder.exists())
        store.remove(id)
        assertEquals(0,store.summary().getInt("pendingBytes"))
        assertEquals(0,store.summary().getInt("skipped"))
    }

    @Test fun unsealedTailAndTamperedPayloadAreSkippedBeforeAnyProviderMutation() {
        store.insert(items,1)
        val source = File(Archive.dir(ctx,id),items.first().name)
        source.writeBytes(packet.copyOf().also { it[it.lastIndex] = 1 })
        copy()
        assertNull(store.next())
        assertEquals(0,target.directories)
        assertEquals(2,store.summary().getInt("skipped"))
        assertEquals(0,store.summary().getInt("verified"))
    }
}
