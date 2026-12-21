package org.chronicleatlas.app

import android.app.Activity
import android.content.Context
import android.content.Intent
import androidx.work.*
import org.json.JSONArray
import org.json.JSONObject
import java.io.File
import java.util.concurrent.Executors

internal object Integration {
    private const val IMPORT = 1611
    private const val EXPORT = 1612
    private val io = Executors.newSingleThreadExecutor()
    @Volatile private var pickerId: String? = null
    @Volatile private var ledger: Ledger? = null
    @Synchronized fun db(ctx:Context):Ledger = ledger ?: Ledger(ctx.applicationContext).also { ledger=it }
    fun prefs(ctx: Context) = ctx.getSharedPreferences("models",Context.MODE_PRIVATE)
    fun enabled(ctx: Context) = prefs(ctx).getBoolean("enabled",false)
    fun onStartup(context:Context) {
        ReviewPack.ensure(context)
        HebrewPack.ensure(context)
        if (enabled(context)) {
            val legacySince = AnalysisGrant.migrate(context)
            val grant = AnalysisGrant.active(context) ?: return
            if (!VoicePack(context).ready()) install(context) else schedule(context)
            val ctx = context.applicationContext
            io.execute {
                if (AnalysisGrant.active(ctx) != grant) return@execute
                for ((id,from) in Archive.pendingAnalysis(ctx,grant,legacySince)) {
                    if (AnalysisGrant.active(ctx) != grant) break
                    recoverPending(ctx,id,grant,from,legacySince)
                }
            }
        }
    }
    fun onDelete(context:Context,id:String) {
        db(context).delete(id)
    }
    private fun install(ctx:Context) {
        val request = OneTimeWorkRequest.Builder(PackWorker::class.java)
            .setConstraints(Constraints.Builder().setRequiredNetworkType(NetworkType.CONNECTED).build()).build()
        WorkManager.getInstance(ctx).enqueueUniqueWork("voicepack",ExistingWorkPolicy.KEEP,request)
    }
    fun schedule(ctx:Context) = InferenceSchedule.request(ctx)
    fun onSegment(context: Context, chunk: Chunk, ticket: AnalysisDelivery.Receipt) {
        val ctx = context.applicationContext
        io.execute {
            runCatching {
                if (!AnalysisGrant.commit(ctx,ticket.grant) { db(ctx).schedule(chunk) }) return@runCatching
                ticket.committed()
                if (VoicePack(ctx).ready()) schedule(ctx)
            }.onFailure { Capture.error("Audio saved. Retry transcription in Library.") }
        }
    }

    fun recover(context: Context, row: JSONObject) {
        val ctx = context.applicationContext
        val grant = AnalysisGrant.active(ctx) ?: return
        val from = AnalysisGrant.pending(row,grant,null) ?: return
        val id = row.getString("id")
        io.execute { recoverPending(ctx,id,grant,from) }
    }

    private fun recoverPending(ctx: Context, id: String, grant: String, from: Long, legacySince: Long? = null) {
        runCatching {
            val folder = Archive.dir(ctx,id)
            if (id == Capture.id || File(folder,".imported").exists()) return
            val row = Archive.read(folder) ?: return
            if (Archive.expired(row) || AnalysisGrant.pending(row,grant,legacySince) != from) return
            if (queue(ctx,id,grant,from,retryFailed=false)) Archive.delivered(ctx,id,grant,from)
        }.onFailure { Capture.error("Audio saved. Retry transcription in Library.") }
    }

    private fun queue(ctx: Context, id: String, grant: String, from: Long, retryFailed: Boolean): Boolean {
        if (grant != AnalysisGrant.active(ctx)) return false
        val store = db(ctx)
        if (retryFailed && !AnalysisGrant.commit(ctx,grant) {
            store.writableDatabase.execSQL("UPDATE segments SET done=0 WHERE s=? AND done=2",arrayOf(id))
        }) return false
        val parts = Archive.segments(ctx,id)
        val last = parts.lastOrNull() ?: return false
        if (from != last.startFrame+last.frames && parts.none { it.startFrame == from }) return false
        for (s in parts) {
            if (s.startFrame < from) continue
            if (!AnalysisGrant.commit(ctx,grant) {
                store.schedule(Chunk(id,s.file,s.offsetMs,s.durationMs,s.startedAt))
            }) return false
        }
        schedule(ctx)
        return true
    }
    fun call(activity: MainActivity,request:JSONObject):JSONObject? {
        val ctx = activity.applicationContext
        val ok = JSONObject().put("ok",true)
        val prefs = prefs(ctx)
        when(val action = request.getString("action")) {
            "engine" -> {
                val error = prefs.getString("failure",null)
                val state = when {
                    !enabled(ctx) -> "absent"
                    error != null -> "error"
                    VoicePack(ctx).ready() -> "ready"
                    else -> "loading"
                }
                ReviewPack.decorate(ctx,ok)
                HebrewPack.decorate(ctx,ok)
                return ok.put("state",state).put("pending",db(ctx).pending()).put("message",error)
            }
            "installEngine" -> {
                AnalysisGrant.enable(ctx)
                if (VoicePack(ctx).ready()) schedule(ctx) else install(ctx)
            }
            "installReview" -> AnalysisGrant.select { ReviewPack.install(ctx,request.opt("consent")==true) }
            "removeReview" -> AnalysisGrant.select { ReviewPack.remove(ctx) }
            "installHebrew" -> AnalysisGrant.select { HebrewPack.install(ctx,request.opt("consent")==true) }
            "selectHebrew" -> AnalysisGrant.select { HebrewPack.select(ctx,request.get("enabled") as Boolean) }
            "removeHebrew" -> AnalysisGrant.select { HebrewPack.remove(ctx) }
            "removeEngine" -> {
                LiveCaptions.stop()
                val saved = AnalysisGrant.disable(ctx)
                ReviewPack.remove(ctx)
                HebrewPack.remove(ctx)
                val wm = WorkManager.getInstance(ctx)
                wm.cancelUniqueWork("voicepack")
                InferenceSchedule.disable(ctx)
                io.execute {
                    synchronized(PackWorker.lock) {
                        if (!enabled(ctx)) {
                            VoicePack(ctx).dir.deleteRecursively()
                            db(ctx).writableDatabase.delete("centroid",null,null)
                        }
                    }
                    Capture.changed()
                }
                check(saved)
            }
            "process" -> {
                val id=request.getString("id")
                require(enabled(ctx) && VoicePack(ctx).ready() && Archive.dir(ctx,id).isDirectory)
                val grant = checkNotNull(AnalysisGrant.active(ctx))
                prefs.edit().remove("failure").apply()
                io.execute { runCatching { queue(ctx,id,grant,0,retryFailed=true) }.onFailure { Capture.error("Cannot process recording") } }
            }
            "sessionSpeakers","speakerRows","labelSpeaker" -> return db(ctx).speakerReview(request)
            "archiveSearch" -> return ArchiveSearch(ctx,db(ctx).readableDatabase).run(request)
            "rollup" -> return db(ctx).query(request,rollup=true)
            "query","replayIndex" -> return db(ctx).query(request)
            "review" -> return db(ctx).review(request)
            "history" -> return db(ctx).history(request)
            "exportEvidence","importEvidence" -> {
                val id = request.getString("id")
                require(Archive.dir(ctx,id).isDirectory && pickerId==null)
                pickerId=id
                val input = action=="importEvidence"
                val intent = Intent(if (input) Intent.ACTION_OPEN_DOCUMENT else Intent.ACTION_CREATE_DOCUMENT)
                    .addCategory(Intent.CATEGORY_OPENABLE)
                intent.type=if(input) "*/*" else "application/octet-stream"
                if (!input) intent.putExtra(Intent.EXTRA_TITLE,"atlas-$id.jsonl")
                activity.runOnUiThread {
                    runCatching { activity.startActivityForResult(intent,if(input) IMPORT else EXPORT) }
                        .onFailure { pickerId=null; Capture.error("File picker unavailable") }
                }
            }
            else -> return null
        }
        return ok
    }
    fun onActivityResult(activity:MainActivity,requestCode:Int,resultCode:Int,data:Intent?):Boolean {
        if (requestCode!=IMPORT && requestCode!=EXPORT) return false
        val id=pickerId
        pickerId=null
        val uri=data?.data
        if (resultCode!=Activity.RESULT_OK || uri==null || id==null) return true
        val ctx=activity.applicationContext
        io.execute {
            runCatching {
                val store=db(ctx)
                val resolver=ctx.contentResolver
                require(Archive.dir(ctx,id).isDirectory)
                if (requestCode==EXPORT) {
                    resolver.openOutputStream(uri,"wt")!!.bufferedWriter().use { out ->
                        store.readableDatabase.rawQuery("SELECT payload FROM evidence WHERE s=? ORDER BY pos",arrayOf(id)).use { cursor ->
                            while (cursor.moveToNext()) { out.write(cursor.getString(0)); out.newLine() }
                        }
                    }
                    activity.emit(JSONObject().put("type","exported").put("id",id))
                } else {
                    val chunks=Archive.segments(ctx,id)
                    val duration=chunks.last().let { it.offsetMs+it.durationMs }
                    resolver.openInputStream(uri)!!.bufferedReader().use { reader ->
                        store.transaction { sql ->
                            require(Archive.dir(ctx,id).isDirectory)
                            val line=StringBuilder()
                            var count=0
                            while (true) {
                                val c=reader.read()
                                if (c<0 || c==10) {
                                    if (line.isNotBlank()) {
                                        require(++count<=200000)
                                        val src=JSONObject(line.toString())
                                        val start=src.getLong("start_ms")
                                        val end=src.getLong("end_ms")
                                        val text=src.getString("text")
                                        require(start>=0 && end>start && end<=duration+1000 && text.length<=8192)
                                        val j=chunks.binarySearchBy(start) { it.offsetMs }
                                        val chunk=chunks[if(j>=0) j else -j-2]
                                        val row=evidence(id,start,end,chunk.startedAt+start-chunk.offsetMs,
                                            src.optString("speaker","unknown").take(100),text,"import")
                                        row.put("overlap",src.optBoolean("overlap"))
                                            .put("attribution",if (src.optBoolean("overlap")) "overlap" else "insufficient")
                                        src.optJSONArray("words")?.let { row.put("words",it) }
                                        SpeakerTurns.attachImported(src,row)
                                        store.put(sql,row)
                                    }
                                    line.clear()
                                    if (c<0) break
                                } else {
                                    require(line.length<65536)
                                    line.append(c.toChar())
                                }
                            }
                            require(count>0)
                        }
                    }
                    Capture.changed()
                }
            }.onFailure { Capture.error("Could not read or write transcript. Check JSONL and recording length.") }
        }
        return true
    }
}

class PackWorker(ctx:Context, parameters:WorkerParameters):Worker(ctx,parameters) {
    companion object { internal val lock=Any() }
    override fun doWork():Result {
        val ctx=applicationContext
        val grant=AnalysisGrant.active(ctx) ?: return Result.success()
        return try {
            synchronized(lock) { VoicePack(ctx).install { !isStopped && grant==AnalysisGrant.active(ctx) } }
            if (!isStopped) AnalysisGrant.commit(ctx,grant) {
                Integration.prefs(ctx).edit().remove("failure").apply()
                Integration.schedule(ctx)
            }
            Result.success()
        } catch (_:Exception) {
            if (isStopped || grant!=AnalysisGrant.active(ctx)) Result.success()
            else if (runAttemptCount<2) Result.retry() else {
                AnalysisGrant.commit(ctx,grant) {
                    Integration.prefs(ctx).edit().putString("failure","Download failed. Check network and storage.").apply()
                }
                Result.failure()
            }
        } finally { Capture.changed() }
    }
}

class SegmentWorker(ctx:Context, parameters:WorkerParameters):Worker(ctx,parameters) {
    // A pack initialization failure leaves the segment pending for a retry.
    private class ModelStartup(cause:Exception):Exception(cause)

    override fun doWork():Result = InferenceSchedule.work(applicationContext) { drain() }

    private fun drain():Result {
        val ctx=applicationContext
        val store=Integration.db(ctx)
        val pack=VoicePack(ctx)
        val grant=AnalysisGrant.active(ctx) ?: return Result.success()
        if (!pack.ready() || store.pending()==0) return Result.success()
        val until=android.os.SystemClock.elapsedRealtime()+180000
        try {
            synchronized(PackWorker.lock) {
                if (isStopped || grant!=AnalysisGrant.active(ctx)) return Result.success()
                val review=if (ReviewPack.available(ctx)) AcousticClient(ctx) else null
                review.use { client ->
                  val language=HebrewPack.activeDir(ctx)
                  // A drain containing only excluded windows needs the AAC decoder alone.
                  // Keep one model for later eligible windows in the same worker.
                  val model=lazy(LazyThreadSafetyMode.NONE) {
                      try { Inference(pack.dir,language) }
                      catch (e:Exception) { throw ModelStartup(e) }
                  }
                  try {
                    while (!isStopped && grant==AnalysisGrant.active(ctx) && android.os.SystemClock.elapsedRealtime()<until) {
                        if (!HebrewPack.sameSelection(ctx, language)) break
                        val c=store.next() ?: break
                        val index=store.load(c.session)
                        try {
                            if (isStopped || grant!=AnalysisGrant.active(ctx)) break
                            val samples=pcm16k(c.file)
                            try {
                                val eligible=speechInputEligible(samples)
                                val requested=eligible && client!=null && ReviewPack.available(ctx)
                                fun allowed() = !isStopped && grant==AnalysisGrant.active(ctx) &&
                                    HebrewPack.sameSelection(ctx,language) &&
                                    (!requested || ReviewPack.requested(ctx)) && c.file.isFile
                                if (!allowed()) continue
                                val engine=if (eligible) model.value else null
                                if (!allowed()) continue
                                val additional=if (requested) client?.check(c,::allowed) else null
                                if (!allowed()) continue
                                val decision=AcousticDecision(requested,additional)
                                // Any neighboring context must share this segment's consent and clock interval.
                                val rows=if (engine!=null) {
                                    engine.infer(c,index,samples,decision.review,decision.fallback,::allowed)
                                        ?: continue
                                } else emptyList()
                                if (!allowed()) continue
                                AnalysisGrant.commit(ctx,grant) {
                                    if (!allowed()) return@commit
                                    store.complete(c,rows,index)
                                    if (decision.warn(rows.isNotEmpty()) && ReviewPack.requested(ctx))
                                        Integration.prefs(ctx).edit().putBoolean("reviewFallback",true).apply()
                                }
                            } finally { samples.fill(0f) }
                        } catch (startup:ModelStartup) {
                            throw startup
                        } catch (_: Exception) {
                            if (!isStopped) AnalysisGrant.commit(ctx,grant) {
                                if (!HebrewPack.sameSelection(ctx,language)) return@commit
                                store.complete(c,emptyList(),store.load(c.session),2)
                                Capture.error("Audio saved. Retry the skipped segment in Library.")
                            }
                        }
                        Capture.changed()
                    }
                  } finally {
                      if (model.isInitialized()) model.value.close()
                  }
                }
            }
            if (!isStopped && Integration.enabled(ctx) && store.pending()>0) Integration.schedule(ctx)
        } catch (_: Exception) {
            if (!isStopped) AnalysisGrant.commit(ctx,grant) {
                Integration.prefs(ctx).edit().putString("failure","Engine could not start. Check memory and model files.").apply()
            }
            Capture.changed()
        } catch (_: UnsatisfiedLinkError) {
            if (!isStopped) AnalysisGrant.commit(ctx,grant) {
                Integration.prefs(ctx).edit().putString("failure","Unsupported CPU for speech processing.").apply()
            }
            Capture.changed()
        }
        return Result.success()
    }
}
