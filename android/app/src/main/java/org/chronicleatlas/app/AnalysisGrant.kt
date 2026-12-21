package org.chronicleatlas.app

import android.content.Context
import org.json.JSONObject
import java.util.UUID

/** Consent generations prevent delayed callbacks from replaying media after model removal. */
internal object AnalysisGrant {
    private const val TOKEN = "analysisGrant"
    private const val FRAME = "analysisFromFrame"
    private val lock = Any()

    // The recorder reads preferences that were loaded at startup. It never takes the ledger lock.
    fun active(ctx: Context): String? {
        val prefs = Integration.prefs(ctx)
        if (!prefs.getBoolean("enabled",false)) return null
        return prefs.getString(TOKEN,null)
    }

    /** Only the permission observed before this encoder opened applies to its PCM. */
    fun forRecording(ctx: Context): String? =
        Capture.recordingGrant?.takeIf { it == active(ctx) }

    /** A pre-generation installation can retain its existing opt-in and pending rows once. */
    fun migrate(ctx: Context): Long? = synchronized(lock) {
        val prefs = Integration.prefs(ctx)
        if (!Integration.enabled(ctx) || prefs.contains(TOKEN) || !prefs.contains("since"))
            return@synchronized null
        check(prefs.edit().putString(TOKEN,UUID.randomUUID().toString()).commit())
        prefs.getLong("since",Long.MAX_VALUE)
    }

    fun enable(ctx: Context) = synchronized(lock) {
        val prefs = Integration.prefs(ctx)
        val edit = prefs.edit().putBoolean("enabled",true).remove("failure")
        if (!Integration.enabled(ctx)) {
            // A new opt-in cannot authorize work from the prior opt-in. Finished evidence and
            // human edits remain in the ledger. Existing audio stays eligible for manual processing.
            Integration.db(ctx).transaction { db ->
                db.delete("segments","done=0",null)
                db.delete("centroid",null,null)
            }
            edit.putLong("since",System.currentTimeMillis())
            edit.putString(TOKEN,UUID.randomUUID().toString())
        } else if (!prefs.contains(TOKEN)) edit.putString(TOKEN,UUID.randomUUID().toString())
        check(edit.commit())
    }

    fun disable(ctx: Context): Boolean = synchronized(lock) {
        val saved = Integration.prefs(ctx).edit().putBoolean("enabled",false).remove(TOKEN).remove("failure").commit()
        // Also invalidate a poll that raced the initial stop while the preference was changing.
        LiveCaptions.stop()
        saved
    }

    /** User-requested selection changes cannot cross the last check before a ledger commit. */
    fun select(action: () -> Unit) = synchronized(lock) { action() }

    /** Serialize short ledger writes with permission changes. Model inference stays outside. */
    fun commit(ctx: Context, grant: String, action: () -> Unit): Boolean = synchronized(lock) {
        if (grant != active(ctx)) return@synchronized false
        action()
        true
    }

    fun save(row: JSONObject, pending: AnalysisDelivery.Pending?) {
        if (pending == null) {
            row.remove(TOKEN)
            row.remove(FRAME)
        } else row.put(TOKEN,pending.grant).put(FRAME,pending.frame)
    }

    fun pending(row: JSONObject, grant: String, legacySince: Long?): Long? {
        if (row.optString("origin") == "timeline" || row.optString("status") !in setOf("completed","interrupted"))
            return null
        if (row.has(TOKEN)) {
            if (row.opt(TOKEN) != grant) return null
            val frame = row.opt(FRAME)
            if (frame !is Long && frame !is Int) return null
            return (frame as Number).toLong().takeIf { it >= 0 }
        }
        // Only the first startup of a previously enabled installation can supply this cutoff.
        if (!row.has(FRAME) && legacySince != null && row.opt("recovered") == true && row.optLong("startedAt") >= legacySince)
            return 0L
        return null
    }
}
