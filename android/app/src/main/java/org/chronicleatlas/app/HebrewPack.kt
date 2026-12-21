package org.chronicleatlas.app

import android.content.Context
import androidx.work.Constraints
import androidx.work.ExistingWorkPolicy
import androidx.work.NetworkType
import androidx.work.OneTimeWorkRequest
import androidx.work.WorkManager
import androidx.work.Worker
import androidx.work.WorkerParameters
import java.io.File
import java.util.concurrent.Executors
import org.json.JSONObject

/** Explicit Hebrew mode. The device language and speaker profile never select it. */
internal object HebrewPack {
    private const val WORK="hebrew-zipformer-v1"
    private val io=Executors.newSingleThreadExecutor()
    internal val lock=Any()
    fun requested(ctx:Context)=Integration.enabled(ctx) && Integration.prefs(ctx).getBoolean("hebrew",false)
    private fun available(ctx:Context)=requested(ctx) && VoicePack(ctx,hebrew=true).ready()
    fun activeDir(ctx:Context):File? {
        if (!Integration.prefs(ctx).getBoolean("useHebrew",false) || !available(ctx)) return null
        return VoicePack(ctx,hebrew=true).dir
    }
    fun sameSelection(ctx:Context,dir:File?)=activeDir(ctx)==dir

    fun decorate(ctx:Context,out:JSONObject) {
        val state=when {
            !requested(ctx) -> "absent"
            available(ctx) -> "ready"
            Integration.prefs(ctx).getBoolean("hebrewError",false) -> "error"
            else -> "loading"
        }
        out.put("hebrewState",state).put("hebrewEnabled",activeDir(ctx)!=null).put("captionAvailable",true)
    }

    fun ensure(ctx:Context) {
        if (!requested(ctx) || available(ctx) || Integration.prefs(ctx).getBoolean("hebrewError",false)) return
        val job=OneTimeWorkRequest.Builder(HebrewPackWorker::class.java)
            .setConstraints(Constraints.Builder().setRequiredNetworkType(NetworkType.CONNECTED).build()).build()
        WorkManager.getInstance(ctx).enqueueUniqueWork(WORK,ExistingWorkPolicy.KEEP,job)
    }
    fun install(ctx:Context, consent:Boolean) {
        require(consent && Integration.enabled(ctx) && VoicePack(ctx).ready())
        Integration.prefs(ctx).edit().putBoolean("hebrew",true).putBoolean("useHebrew",true)
            .remove("hebrewError").apply()
        ensure(ctx)
        if (available(ctx)) Integration.schedule(ctx)
    }
    fun select(ctx:Context, enabled:Boolean) {
        require(available(ctx))
        Integration.prefs(ctx).edit().putBoolean("useHebrew",enabled).apply()
        if (!enabled) LiveCaptions.stop()
        Integration.schedule(ctx)
    }
    fun remove(ctx:Context) {
        Integration.prefs(ctx).edit().remove("hebrew").remove("useHebrew").remove("hebrewError").apply()
        LiveCaptions.stop()
        WorkManager.getInstance(ctx).cancelUniqueWork(WORK)
        io.execute {
            // Never unlink a model during native initialization or an active download.
            synchronized(lock) {
                synchronized(PackWorker.lock) {
                    if (!requested(ctx)) VoicePack(ctx,hebrew=true).dir.deleteRecursively()
                }
            }
            Capture.changed()
        }
    }
}

class HebrewPackWorker(ctx:Context,args:WorkerParameters):Worker(ctx,args) {
    override fun doWork():Result {
        val ctx=applicationContext
        if (!HebrewPack.requested(ctx)) return Result.success()
        return try {
            synchronized(HebrewPack.lock) {
                VoicePack(ctx,hebrew=true).install { !isStopped && HebrewPack.requested(ctx) }
            }
            Integration.prefs(ctx).edit().remove("hebrewError").apply()
            Integration.schedule(ctx)
            Result.success()
        } catch (_:Exception) {
            when {
                isStopped || !HebrewPack.requested(ctx) -> Result.success()
                runAttemptCount<2 -> Result.retry()
                else -> {
                    Integration.prefs(ctx).edit().putBoolean("hebrewError",true).apply()
                    Result.failure()
                }
            }
        } finally { Capture.changed() }
    }
}
