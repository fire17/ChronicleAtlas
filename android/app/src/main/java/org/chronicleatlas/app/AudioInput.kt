package org.chronicleatlas.app

import android.annotation.SuppressLint
import android.media.AudioFormat
import android.media.AudioRecord
import android.media.MediaRecorder
import android.os.Build
import java.nio.ByteBuffer

internal interface AudioInput {
    fun start()
    fun isSilenced(): Boolean = false
    fun routeId(): Int? = null
    fun read(buffer: ByteBuffer, length: Int): Int
    fun stop()
    fun release()
}

@SuppressLint("MissingPermission") // Service verifies RECORD_AUDIO immediately before opening.
internal class Microphone : AudioInput {
    private val recorder: AudioRecord
    init {
        val minBuffer = AudioRecord.getMinBufferSize(Adts.RATE,
            AudioFormat.CHANNEL_IN_MONO, AudioFormat.ENCODING_PCM_16BIT)
        check(minBuffer > 0)
        recorder = AudioRecord.Builder()
            .setAudioSource(MediaRecorder.AudioSource.MIC)
            .apply { if (Build.VERSION.SDK_INT >= 30) setPrivacySensitive(true) }
            .setAudioFormat(AudioFormat.Builder().setSampleRate(Adts.RATE)
                .setChannelMask(AudioFormat.CHANNEL_IN_MONO)
                .setEncoding(AudioFormat.ENCODING_PCM_16BIT).build())
            .setBufferSizeInBytes(maxOf(minBuffer * 2, Adts.RATE * 2))
            .build()
    }
    override fun start() {
        recorder.startRecording()
        check(recorder.recordingState == AudioRecord.RECORDSTATE_RECORDING)
    }
    override fun routeId(): Int? = runCatching { recorder.routedDevice?.id }.getOrNull()

    override fun isSilenced(): Boolean = Build.VERSION.SDK_INT >= 29 &&
        runCatching { recorder.activeRecordingConfiguration?.isClientSilenced == true }.getOrDefault(false)

    override fun read(buffer: ByteBuffer, length: Int): Int {
        // A stalled input route must never prevent the user from stopping.
        return recorder.read(buffer, length, AudioRecord.READ_NON_BLOCKING)
    }
    override fun stop() = recorder.stop()
    override fun release() = recorder.release()
}
