package org.chronicleatlas.app

import android.app.Service
import android.content.Intent
import android.os.*
import android.os.Process

internal const val CAPTION_PUSH=320
internal const val CAPTION_CLEAR=321

/**
 * Disposable local preview process. No microphone, database, files containing
 * speech, network, notifications, foreground lifecycle or persistent text here.
 * Only messages from our UID are accepted. Reply text is capped at 240 chars.
 */
class CaptionService:Service() {
    private lateinit var worker:HandlerThread
    private lateinit var handler:Handler
    private var owner:Messenger?=null
    private var decoder:HebrewRecognizer?=null

    override fun onCreate() {
        super.onCreate()
        worker=HandlerThread("hebrew-draft",Process.THREAD_PRIORITY_BACKGROUND).apply { start() }
        handler=Handler(worker.looper) { msg ->
            if (msg.sendingUid!=Process.myUid()) return@Handler true
            val client=msg.replyTo ?: return@Handler true
            if (msg.what==CAPTION_CLEAR && client==owner) clear()
            if (msg.what==CAPTION_PUSH) {
                val reply=Message.obtain(null,CAPTION_PUSH,msg.arg1,0)
                try {
                    val input=checkNotNull(msg.data.getShortArray("audio"))
                    require(input.size==CaptionRing.BATCH*CaptionRing.BLOCK)
                    try {
                        if (client!=owner || decoder==null) {
                            clear()
                            val pack=VoicePack(this,hebrew=true)
                            require(pack.ready())
                            decoder=HebrewRecognizer(pack.dir,preview=true)
                            owner=client
                        }
                        val engine=checkNotNull(decoder)
                        if (msg.arg2!=0) engine.reset()
                        val output=engine.advance(input)
                        if (output!=null) reply.data=Bundle().apply { putString("partial",output) }
                        reply.arg2=1
                    } finally { input.fill(0) }
                } catch (_:Exception) { clear() }
                  catch (_:LinkageError) { clear() }
                try { client.send(reply) } catch (_:RemoteException) { clear() }
            }
            true
        }
    }
    private fun clear() {
        decoder?.close()
        decoder=null
        owner=null
    }
    override fun onBind(intent:Intent):IBinder=Messenger(handler).binder
    override fun onDestroy() {
        handler.removeCallbacksAndMessages(null)
        handler.post { clear() }
        worker.quitSafely()
        super.onDestroy()
    }
}
