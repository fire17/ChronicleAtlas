package org.chronicleatlas.app

import android.content.Context
import android.media.AudioAttributes
import android.media.AudioFocusRequest
import android.media.AudioFormat
import android.media.AudioManager
import android.media.AudioTrack
import android.media.MediaCodec
import android.media.MediaFormat
import android.os.SystemClock
import org.json.JSONObject
import java.nio.ByteBuffer
import java.util.concurrent.Executors
import java.util.concurrent.atomic.AtomicLong

/** Stream raw AAC access units across segment boundaries using a single decoder. */
internal class Playback(private val context: Context) {
    private val audio = context.getSystemService(AudioManager::class.java)!!
    private val generation = AtomicLong()
    private val executor = Executors.newSingleThreadExecutor()
    @Volatile private var playing = false
    @Volatile var id: String? = null
        private set
    @Volatile private var offset = 0L

    fun state(): Any = id?.let { JSONObject().put("id", it).put("offsetMs", offset).put("playing", playing) }
        ?: JSONObject.NULL

    @Synchronized
    fun play(session: String, offsetMs: Long) {
        require(Capture.status == "idle" && Archive.dir(context, session).isDirectory)
        val token = generation.incrementAndGet()
        playing = true
        offset = offsetMs.coerceAtLeast(0)
        id = session
        executor.execute {
            if (token != generation.get()) return@execute
            val attributes = AudioAttributes.Builder().setUsage(AudioAttributes.USAGE_MEDIA)
                .setContentType(AudioAttributes.CONTENT_TYPE_SPEECH).build()
            val focus = AudioFocusRequest.Builder(AudioManager.AUDIOFOCUS_GAIN)
                .setAudioAttributes(attributes)
                .setOnAudioFocusChangeListener { gain ->
                    if (gain < 0 && token == generation.get()) pause()
                }.build()
            try {
                check(audio.requestAudioFocus(focus) == AudioManager.AUDIOFOCUS_REQUEST_GRANTED)
                val chunks = Archive.segments(context, session)
                val tail = chunks.last()
                val start = Adts.frameAt(offset.coerceAtMost(tail.offsetMs + tail.durationMs))
                    .coerceAtMost(tail.startFrame + tail.frames - 1)
                decode(chunks, start, token, attributes)
                if (token == generation.get()) pause(clear = true)
            } catch (_: Exception) {
                if (token == generation.get()) {
                    pause(clear = true)
                    Capture.error(context.getString(R.string.play_error))
                }
            } finally {
                audio.abandonAudioFocusRequest(focus)
            }
        }
    }

    @Synchronized
    fun pause(clear: Boolean = false) {
        if (!playing && (!clear || id == null)) return
        generation.incrementAndGet()
        playing = false
        if (clear) {
            offset = 0
            id = null
        }
        Capture.changed()
    }

    fun release() {
        pause(clear = true)
        executor.shutdown()
    }

    private fun decode(chunks: List<Segment>, start: Long, token: Long, attributes: AudioAttributes) {
        val format = MediaFormat.createAudioFormat(MediaFormat.MIMETYPE_AUDIO_AAC, Adts.RATE, 1)
        format.setByteBuffer("csd-0", ByteBuffer.wrap(byteArrayOf(0x13, 0x08))) // AAC-LC, 24k mono
        val track = AudioTrack.Builder().setAudioAttributes(attributes)
            .setAudioFormat(AudioFormat.Builder().setSampleRate(Adts.RATE)
                .setChannelMask(AudioFormat.CHANNEL_OUT_MONO).setEncoding(AudioFormat.ENCODING_PCM_16BIT).build())
            .setBufferSizeInBytes(maxOf(Adts.RATE / 2, AudioTrack.getMinBufferSize(
                Adts.RATE, AudioFormat.CHANNEL_OUT_MONO, AudioFormat.ENCODING_PCM_16BIT)))
            .setTransferMode(AudioTrack.MODE_STREAM).build()
        try {
            val codec = MediaCodec.createDecoderByType(MediaFormat.MIMETYPE_AUDIO_AAC)
            try {
                codec.configure(format, null, null, 0)
                codec.start()
                track.play()
                pump(codec, track, chunks, start, token)
            } finally {
                runCatching { codec.stop() }
                codec.release()
            }
        } finally {
            runCatching { track.pause(); track.flush() }
            track.release()
        }
    }

    private fun pump(codec: MediaCodec, track: AudioTrack, chunks: List<Segment>, start: Long, token: Long) {
        var index = chunks.indexOfLast { it.startFrame <= start }
        var data = chunks[index].file.readBytes()
        var cursor = 0
        repeat((start - chunks[index].startFrame).toInt()) {
            cursor += Adts.size(data, cursor).also { check(it > 0) }
        }
        val info = MediaCodec.BufferInfo()
        var sent = 0L
        var written = 0L
        var eof = false
        var progress = SystemClock.elapsedRealtime()
        // AudioTrack wraps after ~49.7h at 24 kHz.
        var previous = 0L
        var wraps = 0L
        fun head(): Long {
            val now = track.playbackHeadPosition.toLong() and 0xffffffffL
            if (now < previous) wraps += 1L shl 32
            previous = now
            return wraps + now
        }
        fun position() {
            if (token == generation.get()) offset = Adts.ms(start) + head() * 1000 / Adts.RATE
        }
        while (generation.get() == token) {
            if (!eof) {
                val input = codec.dequeueInputBuffer(5_000)
                if (input >= 0) {
                    val pts = sent * Adts.SAMPLES * 1_000_000 / Adts.RATE
                    if (cursor == data.size && ++index < chunks.size) {
                        data = chunks[index].file.readBytes()
                        cursor = 0
                    }
                    if (cursor == data.size) {
                        codec.queueInputBuffer(input, 0, 0, pts, MediaCodec.BUFFER_FLAG_END_OF_STREAM)
                        eof = true
                    } else {
                        val size = Adts.size(data, cursor)
                        check(size > Adts.HEADER)
                        val inputBuffer = checkNotNull(codec.getInputBuffer(input))
                        inputBuffer.clear()
                        inputBuffer.put(data, cursor + Adts.HEADER, size - Adts.HEADER)
                        codec.queueInputBuffer(input, 0, size - Adts.HEADER, pts, 0)
                        cursor += size
                        sent++
                    }
                }
            }
            val output = codec.dequeueOutputBuffer(info, 5_000)
            if (output >= 0) {
                try {
                    if (info.size > 0) {
                        val buffer = checkNotNull(codec.getOutputBuffer(output))
                        buffer.position(info.offset)
                        buffer.limit(info.offset + info.size)
                        while (buffer.hasRemaining() && token == generation.get()) {
                            val count = track.write(buffer, buffer.remaining(), AudioTrack.WRITE_BLOCKING)
                            check(count > 0)
                            written += count / 2
                            position()
                        }
                        progress = SystemClock.elapsedRealtime()
                    }
                    if (info.flags and MediaCodec.BUFFER_FLAG_END_OF_STREAM != 0) {
                        val deadline = SystemClock.elapsedRealtime() + 2000
                        while (token == generation.get() && head() < written &&
                            SystemClock.elapsedRealtime() < deadline) {
                            position()
                            Thread.sleep(20)
                        }
                        return
                    }
                } finally {
                    codec.releaseOutputBuffer(output, false)
                }
            }
            check(SystemClock.elapsedRealtime() - progress < 5000)
        }
    }
}
