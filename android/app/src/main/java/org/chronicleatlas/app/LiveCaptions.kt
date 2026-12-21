package org.chronicleatlas.app

import android.content.ComponentName
import android.content.Context
import android.content.Intent
import android.content.ServiceConnection
import android.os.*
import org.json.JSONObject
import java.nio.ByteBuffer
import java.util.concurrent.atomic.AtomicReference

/** Zero storage. Active only for an explicitly opened live text view. */
internal object LiveCaptions {
    private val current=AtomicReference<CaptionLink?>()
    /** Lifecycle probe. Never starts a link, extends its deadline or reads text. */
    internal fun activeFor(id:String):Boolean = current.get()?.let { it.id==id && it.alive() } == true
    fun poll(ctx:Context,id:String,show:Boolean):JSONObject {
        val result=JSONObject().put("ok",true).put("text","").put("interrupted",false)
        val app=ctx.applicationContext
        val grant=AnalysisGrant.forRecording(app)
        // The worker rechecks at dispatch. No preferences, files or locks on the audio thread.
        fun permitted() = grant!=null && grant==AnalysisGrant.forRecording(app) &&
            id.isNotBlank() && id==Capture.id && Capture.status=="recording" &&
            !Capture.muted && !Capture.pauseRequested && HebrewPack.activeDir(app)!=null
        if (!show || !permitted()) {
            stop()
            return result
        }
        var link=current.get()
        // A failed preview stays visibly interrupted until the reader explicitly
        // closes and reopens it. Never spawn a crash loop from a UI heartbeat.
        if (link!=null && link.id==id && link.failed) return result.put("interrupted",true)
        if (link==null || link.id!=id || !link.alive()) {
            val next=CaptionLink(app,id,::permitted)
            current.getAndSet(next)?.close()
            link=next
        }
        link.beat()
        if (!permitted() || current.get()!==link) {
            if (current.compareAndSet(link,null)) link.close()
            return result
        }
        return result.put("text",link.text).put("interrupted",link.interrupted)
    }
    fun stop() { current.getAndSet(null)?.close() }
    /** A preview opened partway through an input packet starts with the next complete packet. */
    fun frameLease():CaptionLink? = current.get()?.takeIf { it.alive() && it.id==Capture.id }
    fun offer(lease:CaptionLink,pcm:ByteBuffer) {
        if (lease===frameLease()) lease.ring.offer(pcm)
    }
}

/** Only a single 171 ms batch may be in flight. The recording thread never
 * waits on a Binder, lock, model or scheduler. A stalled child cannot hold
 * the capture loop. The three-second lease also covers a lost WebView. */
internal class CaptionLink(private val ctx:Context,val id:String,
                           private val permitted:()->Boolean = { true }):ServiceConnection {
    val ring=CaptionRing()
    @Volatile var text=""
        private set
    @Volatile var interrupted=false
        private set
    @Volatile var failed=false
        private set
    @Volatile private var deadline=SystemClock.elapsedRealtime()+3000
    @Volatile private var done=false
    private val block=ShortArray(CaptionRing.BLOCK*CaptionRing.BATCH)
    private val worker=HandlerThread("draft-client",android.os.Process.THREAD_PRIORITY_BACKGROUND).apply { start() }
    private val handler=Handler(worker.looper)
    private var attached=false
    private var remote:Messenger?=null
    private var reset=false
    private var sequence=0
    private var waiting=0L
    private var lastText=0L
    private var started=SystemClock.elapsedRealtime()
    private val replies=Messenger(Handler(worker.looper) { reply ->
        if (!done && reply.what==CAPTION_PUSH && reply.sendingUid==android.os.Process.myUid() &&
            reply.arg1==sequence && waiting!=0L) {
            waiting=0
            if (reply.arg2==1 && alive()) {
                reply.data.getString("partial")?.let {
                    text=it.takeLast(240)
                    lastText=SystemClock.elapsedRealtime()
                }
            } else fail()
        }
        true
    })
    init {
        handler.post {
            if (!done) {
                attached=runCatching {
                    ctx.bindService(Intent(ctx,CaptionService::class.java),this,Context.BIND_AUTO_CREATE)
                }.getOrDefault(false)
                if (attached) tick() else fail()
            }
        }
    }
    override fun onServiceConnected(name:ComponentName,service:IBinder) {
        handler.post { if (!done) remote=Messenger(service) }
    }
    override fun onServiceDisconnected(name:ComponentName) { handler.post { fail() } }
    override fun onBindingDied(name:ComponentName) { handler.post { fail() } }
    override fun onNullBinding(name:ComponentName) { handler.post { fail() } }

    fun alive()=!done && SystemClock.elapsedRealtime()<deadline
    fun beat() { deadline=SystemClock.elapsedRealtime()+3000 }
    fun close() {
        done=true
        text=""
        handler.post { release() }
    }
    private fun fail() {
        failed=true
        interrupted=true
        done=true
        text=""
        release()
    }
    private fun release() {
        handler.removeCallbacksAndMessages(null)
        ring.close()
        text=""
        block.fill(0)
        runCatching { remote?.send(Message.obtain(null,CAPTION_CLEAR).apply { replyTo=replies }) }
        if (attached) runCatching { ctx.unbindService(this) }
        attached=false
        remote=null
        worker.quitSafely()
    }
    private fun tick() {
        if (!alive()) { close(); return }
        val now=SystemClock.elapsedRealtime()
        if (now-lastText>4500) text=""
        val service=remote
        if ((service==null && now-started>6000) || (waiting>0 && now-waiting>6000)) {
            fail()
            return
        }
        if (service!=null && waiting==0L) {
            when (ring.take(block)) {
                -1 -> { interrupted=true; reset=true; text="" }
                1 -> {
                    if (!permitted() || !alive()) {
                        block.fill(0)
                        close()
                        return
                    }
                    waiting=now
                    val message=Message.obtain(null,CAPTION_PUSH,++sequence,if (reset) 1 else 0)
                    message.replyTo=replies
                    message.data=Bundle().apply { putShortArray("audio",block) }
                    // A different process consumes a copy marshalled by Binder.
                    try { service.send(message) } catch (_:RemoteException) { fail(); return }
                    finally { block.fill(0) }
                    reset=false
                }
            }
        }
        if (!done) handler.postDelayed({ tick() },45L)
    }
}
