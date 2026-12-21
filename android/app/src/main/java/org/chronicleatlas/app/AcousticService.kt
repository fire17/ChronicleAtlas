package org.chronicleatlas.app

import android.app.Service
import android.content.ComponentName
import android.content.Context
import android.content.Intent
import android.content.ServiceConnection
import android.os.*
import org.chronicleatlas.speech.SessionWindowReviewer
import org.chronicleatlas.speech.WindowReview
import java.io.Closeable
import java.io.File
import java.util.concurrent.ArrayBlockingQueue
import java.util.concurrent.TimeUnit
import java.util.concurrent.atomic.AtomicInteger

private const val CHECK_WINDOW = 110
private const val MAX_SPANS = 4096
private const val MODEL = "review-q8.gguf"

/**
 * A private process containing the optional native runtime. Only sealed app recordings
 * are eligible. No Binder message contains PCM, transcript text or voice embeddings.
 */
class AcousticService:Service() {
    private lateinit var thread:HandlerThread
    private lateinit var inbox:Handler
    private var owner:String?=null
    private var reviewer:SessionWindowReviewer?=null

    override fun onCreate() {
        super.onCreate()
        thread=HandlerThread("acoustic-worker",android.os.Process.THREAD_PRIORITY_BACKGROUND).apply { start() }
        inbox=Handler(thread.looper) { request ->
            if (request.what!=CHECK_WINDOW || request.sendingUid!=android.os.Process.myUid()) return@Handler true
            val reply=Message.obtain(null,CHECK_WINDOW,request.arg1,android.os.Process.myPid())
            try {
                evaluate(request.data)?.let { result -> reply.data=Bundle().apply { putIntArray("spans",result) } }
            } catch (_:Exception) {
                release()
            } catch (_:LinkageError) {
                release()
            }
            try { request.replyTo?.send(reply) } catch (_:RemoteException) { release() }
            true
        }
    }
    override fun onBind(intent:Intent):IBinder=Messenger(inbox).binder
    private fun release() {
        reviewer?.close()
        reviewer=null
        owner=null
    }
    private fun evaluate(data:Bundle):IntArray? {
        val id=checkNotNull(data.getString("session"))
        val name=checkNotNull(data.getString("name"))
        val dir=Archive.dir(this,id).canonicalFile
        val audio=File(dir,name)
        require(name==audio.name && name.endsWith(".aac") && audio.isFile && audio==audio.canonicalFile)
        val model=File(VoicePack(this,review=true).dir,MODEL)
        if (!model.isFile) return null
        if (owner!=id) {
            release()
            owner=id
            reviewer=SessionWindowReviewer(model.absolutePath,id)
        }
        val pcm=pcm16k(audio)
        try {
            for (i in pcm.indices) pcm[i]=pcm[i].coerceIn(-1f,1f)
            val frames=reviewer?.reviewWindow(id,pcm,0L)
            if (frames !is WindowReview.Ready || frames.spans.size>MAX_SPANS) {
                release()
                return null
            }
            val out=IntArray(frames.spans.size*4)
            for ((n,item) in frames.spans.withIndex()) {
                out[n*4]=item.startMs.toInt()
                out[n*4+1]=item.endMs.toInt()
                out[n*4+2]=item.slots.fold(0) { m,v -> m or (1 shl v) }
                out[n*4+3]=if (item.overlapRisk) 1 else 0
            }
            return out
        } finally {
            pcm.fill(0f)
        }
    }
    override fun onDestroy() {
        inbox.removeCallbacksAndMessages(null)
        inbox.post { release() }
        thread.quitSafely()
        super.onDestroy()
    }
}

internal data class ReviewSpan(val start:Int,val end:Int,val mask:Int,val risk:Boolean)

internal fun unpackSpans(data:IntArray,limit:Long):List<ReviewSpan> {
    require(data.size%4==0 && data.size<=MAX_SPANS*4)
    var prev=0
    return List(data.size/4) { i ->
        val a=data[4*i]
        val b=data[4*i+1]
        val mask=data[4*i+2]
        val flag=data[4*i+3]
        require(a>=prev && b>a && b<=limit+100 && mask in 0..255 && flag in 0..1)
        require(mask.countOneBits()==1 || flag==1)
        prev=b
        ReviewSpan(a,b,mask,flag==1)
    }
}

/** One serialized client per work pass. Preserve fallback on binder death, timeout or removal. */
internal class AcousticClient(private val ctx:Context):ServiceConnection,Closeable {
    private val serial=AtomicInteger()
    private val replies=ArrayBlockingQueue<IntArray>(1)
    private val connected=ArrayBlockingQueue<Messenger>(1)
    @Volatile private var lost=false
    private var bound=false
    private var remote:Messenger?=null
    internal var workerPid=-1
        private set
    private val incoming=Messenger(Handler(Looper.getMainLooper()) { reply ->
        if (reply.what==CHECK_WINDOW && reply.arg1==serial.get() && reply.sendingUid==android.os.Process.myUid()) {
            workerPid=reply.arg2
            val spans=reply.data.getIntArray("spans")
            if (spans==null || reply.arg2==android.os.Process.myPid()) lost=true else replies.offer(spans)
        }
        true
    })
    override fun onServiceConnected(name:ComponentName,binder:IBinder) { connected.offer(Messenger(binder)) }
    override fun onServiceDisconnected(name:ComponentName) { lost=true }
    override fun onBindingDied(name:ComponentName) { lost=true }
    override fun onNullBinding(name:ComponentName) { lost=true }

    fun check(chunk:Chunk,keepGoing:()->Boolean):List<ReviewSpan>? {
        check(Looper.myLooper()!=Looper.getMainLooper())
        if (lost || !keepGoing()) return null
        try {
            if (!bound) {
                bound=ctx.bindService(Intent(ctx,AcousticService::class.java),this,Context.BIND_AUTO_CREATE)
                if (!bound) return null
                val until=SystemClock.elapsedRealtime()+15_000
                while (!lost && keepGoing() && SystemClock.elapsedRealtime()<until && remote==null)
                    remote=connected.poll(150,TimeUnit.MILLISECONDS)
            }
            val endpoint=remote ?: return null
            val seq=serial.incrementAndGet()
            replies.clear()
            val msg=Message.obtain(null,CHECK_WINDOW,seq,0).apply {
                data=Bundle().apply {
                    putString("session",chunk.session)
                    putString("name",chunk.file.name)
                }
                replyTo=incoming
            }
            endpoint.send(msg)
            val deadline=SystemClock.elapsedRealtime()+100_000
            while (!lost && keepGoing() && SystemClock.elapsedRealtime()<deadline) {
                val data=replies.poll(200,TimeUnit.MILLISECONDS) ?: continue
                return if (keepGoing()) unpackSpans(data,chunk.duration) else null
            }
        } catch (_:InterruptedException) {
            Thread.currentThread().interrupt()
        } catch (_:Exception) {
            // Keep the regular offline path available even if this optional pass cannot run.
        }
        close()
        return null
    }

    override fun close() {
        lost=true
        if (bound) runCatching { ctx.unbindService(this) }
        bound=false
        remote=null
        replies.clear()
        connected.clear()
    }
}
