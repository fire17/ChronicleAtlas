package org.chronicleatlas.app

import android.Manifest
import android.annotation.SuppressLint
import android.app.Notification
import android.app.NotificationChannel
import android.app.NotificationManager
import android.app.PendingIntent
import android.app.Service
import android.content.Context
import android.content.Intent
import android.content.pm.PackageManager
import android.content.pm.ServiceInfo
import android.media.MediaCodec
import android.media.MediaCodecInfo
import android.media.MediaFormat
import android.os.Build
import android.os.Handler
import android.os.Looper
import android.os.Process
import android.os.SystemClock
import org.json.JSONObject
import java.lang.ref.WeakReference
import java.util.UUID
import kotlin.concurrent.thread
import kotlin.math.abs
import kotlin.math.sqrt

/** Process-local controls. The microphone stays owned by just one service thread. */
internal object Capture {
    const val RESERVE_BYTES = 64L * 1024 * 1024
    @Volatile var screen = WeakReference<MainActivity>(null)
    @Volatile var status = "idle"
    @Volatile var id: String? = null
    @Volatile var recordingGrant: String? = null
        private set
    @Volatile var startedAt = 0L
    @Volatile var elapsedMs = 0L
    @Volatile var savedMs = 0L
    @Volatile var level = 0.0
    @Volatile var muted = false
    @Volatile var pauseRequested = false
    private val signal = Object()
    val stopping get() = status == "stopping"

    fun changed() = screen.get()?.emit(JSONObject().put("type", "changed"))
    fun error(message: String) = screen.get()?.emit(JSONObject().put("type", "error").put("error", message))

    fun begin(): Boolean = synchronized(signal) {
        if (status != "idle") return false
        status = "starting"
        true
    }
    fun reset() = synchronized(signal) {
        LiveCaptions.stop()
        id = null
        recordingGrant = null
        startedAt = 0
        elapsedMs = 0
        savedMs = 0
        level = 0.0
        muted = false
        pauseRequested = false
        status = "idle"
        signal.notifyAll()
        changed()
    }
    fun command(action: String): Boolean = synchronized(signal) {
        if (stopping || status == "idle") return false
        when (action) {
            "pause" -> if (status == "recording") pauseRequested = true else return false
            "resume" -> if (status == "paused") pauseRequested = false else return false
            "stop" -> status = "stopping"
            else -> return false
        }
        if (action!="resume") LiveCaptions.stop()
        signal.notifyAll()
        true
    }
    fun beginRun(journal: Journal) {
        recordingGrant = journal.beginRun()
    }
    fun transition(next: String) = synchronized(signal) {
        if (!stopping) status = next
        changed()
    }
    fun waitForResume() = synchronized(signal) {
        while (pauseRequested && !stopping) signal.wait()
    }
}

private class InputFailed(val reason: String) : Exception()

class RecorderService : Service() {
    private val main = Handler(Looper.getMainLooper())
    private var started = false
    private var controlToken = ""
    private val controls = mutableMapOf<String,PendingIntent>()
    private val notifications get() = getSystemService(NotificationManager::class.java)!!

    override fun onBind(intent: Intent?) = null

    override fun onStartCommand(intent: Intent?, flags: Int, startId: Int): Int {
        if (intent?.action != "start") {
            if (started && intent?.getStringExtra("control") == controlToken) {
                Capture.command(intent?.action.orEmpty())
            } else if (!started) stopSelf()
            return START_NOT_STICKY
        }
        if (started) return START_NOT_STICKY
        if (Capture.status != "starting") {
            stopSelf()
            if (Capture.stopping) Capture.reset()
            return START_NOT_STICKY
        }
        controlToken = UUID.randomUUID().toString()
        started = true
        try {
            notifications.createNotificationChannel(NotificationChannel(
                "capture", getString(R.string.channel), NotificationManager.IMPORTANCE_LOW
            ))
            if (Build.VERSION.SDK_INT >= 29) {
                startForeground(1, notification(), ServiceInfo.FOREGROUND_SERVICE_TYPE_MICROPHONE)
            } else startForeground(1, notification())
            thread(name = "atlas-mic", block = ::capture)
        } catch (_: Exception) {
            finishCapture(getString(R.string.interrupted))
        }
        return START_NOT_STICKY // never start or restart a microphone automatically
    }

    private fun notification(): Notification {
        fun action(command: String, label: Int): Notification.Action {
            // PendingIntent identity ignores extras. Never repoint an older notification's
            // controls to the current session. Reuse each action only within one service run.
            val button = controls.getOrPut(command) {
                val intent = Intent(this, RecorderService::class.java).setAction(command)
                    .putExtra("control",controlToken)
                PendingIntent.getService(this,label,intent,
                    PendingIntent.FLAG_IMMUTABLE or PendingIntent.FLAG_CANCEL_CURRENT)
            }
            return Notification.Action.Builder(null, getString(label), button).build()
        }
        val open = PendingIntent.getActivity(this, 0, Intent(this, MainActivity::class.java),
            PendingIntent.FLAG_IMMUTABLE or PendingIntent.FLAG_UPDATE_CURRENT)
        val paused = Capture.status == "paused"
        val notification = Notification.Builder(this, "capture")
            .setSmallIcon(R.drawable.ic_mic).setContentIntent(open)
            .setContentTitle(getString(R.string.app_name))
            .setContentText(getString(when {
                paused -> R.string.paused
                Capture.muted -> R.string.muted
                else -> R.string.recording
            }))
            .setOngoing(true).setOnlyAlertOnce(true).setVisibility(Notification.VISIBILITY_PRIVATE)
            .setWhen(System.currentTimeMillis() - Capture.elapsedMs).setUsesChronometer(!paused)
        if (Build.VERSION.SDK_INT >= 31) {
            notification.setForegroundServiceBehavior(Notification.FOREGROUND_SERVICE_IMMEDIATE)
        }
        if (Capture.status == "recording") notification.addAction(action("pause", R.string.pause))
        if (paused) notification.addAction(action("resume", R.string.resume))
        return notification.addAction(action("stop", R.string.stop)).build()
    }

    @SuppressLint("MissingPermission")
    private fun updateNotification() {
        main.post { if (started) runCatching { notifications.notify(1, notification()) } }
    }

    private fun finishCapture(error: String?) {
        started = false
        controlToken = ""
        controls.values.forEach { runCatching { it.cancel() } }
        controls.clear()
        stopForeground(STOP_FOREGROUND_REMOVE)
        stopSelf()
        Capture.reset()
        if (error != null) Capture.error(error)
    }

    private fun capture() {
        var error: String? = null
        var journal: Journal? = null
        try {
            Process.setThreadPriority(Process.THREAD_PRIORITY_AUDIO)
            if (InputFactory.freeSpace(filesDir) < Capture.RESERVE_BYTES) throw LowStorage()
            val row = Archive.new(this)
            Capture.startedAt = row.getLong("startedAt")
            journal = Journal(this, row)
            var attempts = 0
            while (!Capture.stopping) {
                val previous = journal.frames
                val failure = try { encode(journal) } catch (ex: Exception) {
                    if (attempts > 0 && ex !is LowStorage) throw InputFailed("audio_route")
                    throw ex
                }
                if (failure != null) journal.warning()
                journal.seal()
                Capture.level = 0.0
                Capture.muted = false
                if (!Capture.stopping && !Capture.pauseRequested && failure != null) {
                    // Only reacquire an input inside the same approved foreground session.
                    // The outage is excluded from media time and visible in segment wall times.
                    if (journal.frames - previous >= Adts.SEGMENT_FRAMES) attempts = 0
                    if (failure != "audio_route" || attempts >= 2) throw InputFailed(failure)
                    attempts++
                    journal.routeChanged()
                    Capture.muted = true
                    Capture.error(getString(R.string.input_retry))
                    updateNotification()
                    for (i in 1..(attempts * 5)) {
                        if (Capture.stopping || Capture.pauseRequested) break
                        Thread.sleep(50)
                    }
                    if (!Capture.pauseRequested) continue
                }
                if (!Capture.stopping) {
                    attempts = 0
                    Capture.muted = false
                    Capture.transition("paused")
                    updateNotification()
                    Capture.waitForResume()
                }
            }
            journal.finish()
        } catch (ex: Exception) {
            journal?.abandon(when (ex) {
                is LowStorage -> "low_storage"
                is InputFailed -> ex.reason
                else -> "capture_error"
            })
            Capture.command("stop")
            error = getString(if (ex is LowStorage) R.string.low_storage else R.string.interrupted)
            Capture.id = null
            runCatching { Archive.maintain(applicationContext) }
        } finally {
            main.post { finishCapture(error) }
        }
    }

    @SuppressLint("MissingPermission")
    private fun encode(journal: Journal): String? {
        check(checkSelfPermission(Manifest.permission.RECORD_AUDIO) == PackageManager.PERMISSION_GRANTED)
        val recorder = InputFactory.open()
        try {
            val codec = MediaCodec.createEncoderByType(MediaFormat.MIMETYPE_AUDIO_AAC)
            try {
                val format = MediaFormat.createAudioFormat(MediaFormat.MIMETYPE_AUDIO_AAC, Adts.RATE, 1)
                format.setInteger(MediaFormat.KEY_AAC_PROFILE, MediaCodecInfo.CodecProfileLevel.AACObjectLC)
                format.setInteger(MediaFormat.KEY_BIT_RATE, journal.profile.bitsPerSecond)
                format.setInteger(MediaFormat.KEY_MAX_INPUT_SIZE, Adts.SAMPLES * 2)
                codec.configure(format, null, null, MediaCodec.CONFIGURE_FLAG_ENCODE)
                codec.start()
                if (Capture.stopping || Capture.pauseRequested) return null
                Capture.beginRun(journal)
                recorder.start()
                Capture.muted = false
                Capture.transition("recording")
                updateNotification()
                return pump(journal, recorder, codec)
            } finally {
                LiveCaptions.stop()
                runCatching { codec.stop() }
                codec.release()
            }
        } finally {
            runCatching { recorder.stop() }
            recorder.release()
        }
    }

    private fun pump(journal: Journal, recorder: AudioInput, codec: MediaCodec): String? {
        val firstFrame = journal.frames
        val boundaries = if (journal.profile.quietCuts) QuietBoundaries(journal.profile.segmentFrames) else null
        val epoch = System.currentTimeMillis()
        val frame = ByteArray(8191)
        val info = MediaCodec.BufferInfo()
        var samples = 0L
        var lastSignal = 0L
        var nextPolicyCheck = 0L
        var policySilenced: Boolean? = null
        var route: Int? = null
        var failure: String? = null
        val pcmBytes = Adts.SAMPLES * 2
        val scratch = java.nio.ByteBuffer.allocateDirect(pcmBytes)
        var eos = false
        var flushing = false
        var remainingFlush = 0
        var lastProgress = SystemClock.elapsedRealtime()
        while (true) {
            if (!eos) {
                val input = codec.dequeueInputBuffer(10_000)
                if (input >= 0) {
                    val buffer = checkNotNull(codec.getInputBuffer(input))
                    buffer.clear()
                    val pts = samples * 1_000_000 / Adts.RATE
                    check(buffer.capacity() >= pcmBytes)
                    val preview = LiveCaptions.frameLease()
                    var count = 0
                    while (!flushing && !Capture.stopping && !Capture.pauseRequested && failure == null && count < pcmBytes) {
                        scratch.clear()
                        val n = recorder.read(scratch, pcmBytes - count)
                        if (n < 0 || (n == 0 && SystemClock.elapsedRealtime() - lastProgress >= 8_000)) {
                            failure = if (n < 0) "audio_route" else "no_input"
                            lastProgress = SystemClock.elapsedRealtime()
                            break
                        }
                        check(n % 2 == 0 && n <= pcmBytes - count)
                        if (n == 0) {
                            // A full AAC access unit represents 42.67 ms. Poll only when empty.
                            Thread.sleep(38)
                        } else {
                            scratch.position(0)
                            scratch.limit(n)
                            buffer.put(scratch)
                            count += n
                        }
                    }
                    if (!flushing && count < pcmBytes && (Capture.stopping || Capture.pauseRequested || failure != null)) {
                        // Flush the short low-pass lookahead without reading the microphone again.
                        scratch.clear()
                        val n = recorder.drain(scratch,pcmBytes-count)
                        check(n in 0..pcmBytes-count && n%2 == 0)
                        if (n > 0) {
                            scratch.position(0)
                            scratch.limit(n)
                            buffer.put(scratch)
                            count += n
                        }
                    }
                    if (count == 0) {
                        if (!flushing) {
                            flushing = true
                            runCatching { recorder.stop() }
                            val delay = runCatching {
                                codec.outputFormat.getInteger(MediaFormat.KEY_ENCODER_DELAY)
                            }.getOrNull()
                            remainingFlush = Adts.flushFrames(samples,delay)
                        }
                        // Drain the transform delay after the microphone has stopped. These zeros
                        // never go to captions, the meter, mute detection or accepted sample counts.
                        if (remainingFlush > 0) {
                            repeat(Adts.SAMPLES) { buffer.putShort(0) }
                            codec.queueInputBuffer(input,0,pcmBytes,pts,0)
                            boundaries?.submit(0)
                            journal.input.encoderFlush()
                            samples += Adts.SAMPLES
                            remainingFlush--
                        } else {
                            codec.queueInputBuffer(input,0,0,pts,MediaCodec.BUFFER_FLAG_END_OF_STREAM)
                            eos = true
                        }
                    } else {
                        // Some encoders discard an incomplete final access unit on EOS.
                        // Deliver a single full frame, including when input reads were short.
                        val padding = Adts.paddingSamples(count / 2L)
                        repeat(padding) { buffer.putShort(0) }
                        var peak = 0
                        buffer.order(java.nio.ByteOrder.LITTLE_ENDIAN)
                        for (i in 0 until count step 2) peak = maxOf(peak, abs(buffer.getShort(i).toInt()))
                        Capture.level = sqrt(peak / 32768.0)
                        if (peak > 0) lastSignal = samples
                        if (samples >= nextPolicyCheck) {
                            val current = recorder.routeId()
                            if (current != null) {
                                if (route != null && current != route) journal.routeChanged()
                                route = current
                            }
                            policySilenced = recorder.isSilenced()
                            nextPolicyCheck = samples + Adts.RATE
                        }
                        val muted = policySilenced == true || (samples - lastSignal) >= 10L * Adts.RATE
                        if (muted != Capture.muted) {
                            Capture.muted = muted
                            if (muted) {
                                journal.warning()
                                Capture.error(getString(R.string.muted))
                            }
                            updateNotification()
                        }
                        if (preview!=null && !muted && count==pcmBytes && !Capture.pauseRequested && !Capture.stopping)
                            LiveCaptions.offer(preview,buffer)
                        codec.queueInputBuffer(input, 0, pcmBytes, pts, 0)
                        boundaries?.submit(peak)
                        if (padding > 0) journal.input.partialPadding(padding)
                        journal.input.submit(count/2,peak == 0,policySilenced,samples == 0L,recorder.sourceRate)
                        samples += Adts.SAMPLES
                    }
                }
            }
            while (true) {
                val output = codec.dequeueOutputBuffer(info, if (eos) 10_000L else 0L)
                if (output < 0) break
                try {
                    if ((info.flags and MediaCodec.BUFFER_FLAG_CODEC_CONFIG) == 0 && info.size > 0) {
                        val data = checkNotNull(codec.getOutputBuffer(output))
                        Adts.header(frame, info.size)
                        data.position(info.offset)
                        data.get(frame, Adts.HEADER, info.size)
                        val wall = epoch + Adts.ms(journal.frames - firstFrame)
                        journal.append(frame, Adts.HEADER + info.size, wall,boundaries?.output() == true)
                        lastProgress = SystemClock.elapsedRealtime()
                    }
                    if ((info.flags and MediaCodec.BUFFER_FLAG_END_OF_STREAM) != 0) return failure
                } finally {
                    codec.releaseOutputBuffer(output, false)
                }
            }
            check(SystemClock.elapsedRealtime() - lastProgress < 8_000)
        }
    }

    override fun onDestroy() {
        if (started) Capture.command("stop")
        super.onDestroy()
    }
}
