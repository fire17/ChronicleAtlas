package org.chronicleatlas.app

import android.annotation.SuppressLint
import android.media.AudioFormat
import android.media.AudioRecord
import android.media.MediaRecorder
import java.nio.ByteBuffer

internal interface AudioInput {
    fun start()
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
    override fun read(buffer: ByteBuffer, length: Int) =
        recorder.read(buffer, length, AudioRecord.READ_BLOCKING)
    override fun stop() = recorder.stop()
    override fun release() = recorder.release()
}
