package org.chronicleatlas.app

import android.annotation.SuppressLint
import android.media.AudioFormat
import android.media.AudioRecord
import android.media.MediaRecorder
import android.os.Build
import java.nio.ByteBuffer

internal interface AudioInput {
    fun start()
    val sourceRate: Int get() = Adts.RATE
    fun isSilenced(): Boolean? = null
    fun routeId(): Int? = null
    fun read(buffer: ByteBuffer, length: Int): Int
    // Finish only samples already accepted before a stop, pause or route failure.
    fun drain(buffer: ByteBuffer, length: Int): Int = 0
    fun stop()
    fun release()
}

@SuppressLint("MissingPermission") // Service verifies RECORD_AUDIO immediately before opening.
internal class HardwareInput(private val recorder: AudioRecord) : AudioInput {
    constructor(rate: Int) : this(configure(rate).build())
    override val sourceRate get() = recorder.sampleRate

    companion object {
        fun configure(rate: Int): AudioRecord.Builder {
            val minBuffer = AudioRecord.getMinBufferSize(rate,
                AudioFormat.CHANNEL_IN_MONO, AudioFormat.ENCODING_PCM_16BIT)
            check(minBuffer > 0)
            return AudioRecord.Builder()
                .setAudioSource(MediaRecorder.AudioSource.MIC)
                .apply { if (Build.VERSION.SDK_INT >= 30) setPrivacySensitive(true) }
                .setAudioFormat(AudioFormat.Builder().setSampleRate(rate)
                    .setChannelMask(AudioFormat.CHANNEL_IN_MONO)
                    .setEncoding(AudioFormat.ENCODING_PCM_16BIT).build())
                .setBufferSizeInBytes(maxOf(minBuffer * 2, rate * 2))
        }
    }

    override fun start() {
        recorder.startRecording()
        check(recorder.recordingState == AudioRecord.RECORDSTATE_RECORDING)
    }
    override fun routeId(): Int? = runCatching { recorder.routedDevice?.id }.getOrNull()

    override fun isSilenced(): Boolean? = if (Build.VERSION.SDK_INT < 29) null else
        runCatching { recorder.activeRecordingConfiguration?.isClientSilenced }.getOrNull()

    override fun read(buffer: ByteBuffer, length: Int): Int {
        // A stalled input route must never prevent the user from stopping.
        return recorder.read(buffer, length, AudioRecord.READ_NON_BLOCKING)
    }
    override fun stop() = recorder.stop()
    override fun release() = recorder.release()
}

/** Android guarantees 44.1 kHz. Prefer an exact 24 kHz path and then a simple 2:1 conversion. */
internal class Microphone(private val create: (Int) -> AudioInput = { HardwareInput(it) }) : AudioInput {
    private var current: AudioInput? = null
    private var converter: PcmRate? = null
    private var scratch: ByteBuffer? = null
    private var running = false
    override val sourceRate get() = current?.sourceRate ?: Adts.RATE

    override fun start() {
        check(current == null)
        for (rate in intArrayOf(Adts.RATE,48_000,44_100)) {
            if (Capture.stopping || Capture.pauseRequested) return
            var candidate: AudioInput? = null
            try {
                candidate = create(rate)
                val adapter = if (candidate.sourceRate == Adts.RATE) null else PcmRate(candidate.sourceRate)
                candidate.start()
                converter = adapter
                scratch = if (adapter == null) null else ByteBuffer.allocateDirect(PcmRate.SCRATCH_BYTES)
                current = candidate
                running = true
                return
            } catch (failure: RuntimeException) {
                // Never retry permission denials, even when a platform rejects a later operation.
                if (failure !is IllegalArgumentException && failure !is IllegalStateException &&
                    failure !is UnsupportedOperationException) throw failure
            } finally {
                val rejected = candidate
                if (current == null && rejected != null) {
                    runCatching { rejected.stop() }
                    rejected.release()
                }
            }
        }
        error("No supported microphone sample rate")
    }
    override fun isSilenced() = current?.isSilenced()
    override fun routeId() = current?.routeId()
    override fun read(buffer: ByteBuffer, length: Int): Int {
        val active = current ?: return -1
        val adapter = converter ?: return active.read(buffer,length)
        val requested = adapter.requestBytes(length)
        if (requested > 0) {
            val input = checkNotNull(scratch)
            input.clear()
            val n = active.read(input,requested)
            if (n < 0) return n
            check(n <= requested)
            if (n > 0) adapter.offer(input,n)
        }
        return adapter.read(buffer,length)
    }
    override fun drain(buffer: ByteBuffer, length: Int) = converter?.read(buffer,length,finish=true) ?: 0
    override fun stop() {
        if (running) {
            running = false
            current?.stop()
        }
    }
    override fun release() {
        current?.release()
        current = null
        converter = null
        scratch = null
        running = false
    }
}
