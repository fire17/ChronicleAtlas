package org.chronicleatlas.app

import android.content.Context
import androidx.work.Constraints
import androidx.work.ExistingWorkPolicy
import androidx.work.NetworkType
import androidx.work.OneTimeWorkRequest
import androidx.work.WorkManager
import androidx.work.Worker
import androidx.work.WorkerParameters
import org.json.JSONObject
import java.io.File
import java.util.concurrent.Executors

/** Experimental second pass. Always off until an explicit model download. */
internal object ReviewPack {
    private const val NAME="review-pack"
    private val io=Executors.newSingleThreadExecutor()
    internal val lock=Any()

    fun supported(ctx:Context):Boolean =
        File(ctx.applicationInfo.nativeLibraryDir,"libchronicle_nemo.so").isFile

    fun requested(ctx:Context)=Integration.enabled(ctx) &&
        Integration.prefs(ctx).getBoolean("review",false)

    fun available(ctx:Context)=requested(ctx) && supported(ctx) && VoicePack(ctx,true).ready()
    fun decorate(ctx:Context,out:JSONObject):JSONObject {
        val prefs=Integration.prefs(ctx)
        val support=supported(ctx)
        val status=when {
            !support || !requested(ctx) -> "absent"
            prefs.getBoolean("reviewError",false) -> "error"
            VoicePack(ctx,true).ready() -> "ready"
            else -> "loading"
        }
        return out.put("reviewAvailable",support).put("reviewState",status)
            .put("reviewFallback",prefs.getBoolean("reviewFallback",false))
    }

    fun install(ctx:Context,consent:Boolean) {
        require(consent && supported(ctx) && Integration.enabled(ctx) && VoicePack(ctx).ready())
        Integration.prefs(ctx).edit().putBoolean("review",true)
            .remove("reviewError").remove("reviewFallback").apply()
        ensure(ctx)
    }
    fun ensure(ctx:Context) {
        if (!requested(ctx) || !supported(ctx) || VoicePack(ctx,true).ready()) return
        val request=OneTimeWorkRequest.Builder(ReviewPackWorker::class.java)
            .setConstraints(Constraints.Builder().setRequiredNetworkType(NetworkType.CONNECTED).build()).build()
        WorkManager.getInstance(ctx).enqueueUniqueWork(NAME,ExistingWorkPolicy.KEEP,request)
    }
    fun remove(ctx:Context) {
        Integration.prefs(ctx).edit().remove("review").remove("reviewError").remove("reviewFallback").apply()
        WorkManager.getInstance(ctx).cancelUniqueWork(NAME)
        io.execute {
            synchronized(lock) { if (!requested(ctx)) VoicePack(ctx,true).dir.deleteRecursively() }
            Capture.changed()
        }
    }
}

class ReviewPackWorker(ctx:Context,args:WorkerParameters):Worker(ctx,args) {
    override fun doWork():Result {
        val ctx=applicationContext
        if (!ReviewPack.requested(ctx) || !ReviewPack.supported(ctx)) return Result.success()
        return try {
            synchronized(ReviewPack.lock) {
                VoicePack(ctx,true).install { !isStopped && ReviewPack.requested(ctx) }
            }
            Integration.prefs(ctx).edit().remove("reviewError").apply()
            Result.success()
        } catch (_:Exception) {
            when {
                isStopped || !ReviewPack.requested(ctx) -> Result.success()
                runAttemptCount<2 -> Result.retry()
                else -> {
                    Integration.prefs(ctx).edit().putBoolean("reviewError",true).apply()
                    Result.failure()
                }
            }
        } finally { Capture.changed() }
    }
}
