package org.chronicleatlas.app

import android.content.Context
import android.media.AudioAttributes
import android.media.AudioFocusRequest
import android.media.AudioFormat
import android.media.AudioManager
import android.media.AudioTrack
import android.media.MediaCodec
import android.media.MediaFormat
import android.os.Build
import android.os.SystemClock
import org.json.JSONObject
import java.nio.ByteBuffer
import java.util.concurrent.Executors
import java.util.concurrent.atomic.AtomicLong

/** Stream raw AAC access units across segment boundaries using a single decoder. */
internal class Playback(private val context: Context) {
    private val audio = context.getSystemService(AudioManager::class.java)!!
    private val generation = AtomicLong()
    private class Trace {
        @Volatile var phase = "queued"
        @Volatile var boundaries = 0
        @Volatile var written = 0L
        @Volatile var presented = 0L
        @Volatile var reason = ""
    }
    @Volatile private var trace = Trace()
    private val errors = AtomicLong()
    internal fun progress(): JSONObject {
        val current = trace
        return JSONObject().put("phase",current.phase).put("reason",current.reason)
            .put("boundaries",current.boundaries).put("submitted",current.written)
            .put("presented",current.presented).put("failures",errors.get())
    }
    private val executor = Executors.newSingleThreadExecutor()
    @Volatile private var playing = false
    @Volatile var id: String? = null
        private set
    @Volatile private var offset = 0L
    // Only one completed session's file index is retained. Audio stays bounded to a segment.
    @Volatile private var index: Pair<String,List<Segment>>? = null

    @Synchronized
    fun state(): Any = id?.let { JSONObject().put("id", it).put("offsetMs", offset).put("playing", playing) }
        ?: JSONObject.NULL

    @Synchronized
    fun play(session: String, offsetMs: Long, endMs: Long? = null) {
        require(Capture.status == "idle" && Archive.dir(context, session).isDirectory)
        if (endMs != null) require(offsetMs >= 0L && endMs > offsetMs && endMs-offsetMs <= 22_000L &&
            endMs <= Long.MAX_VALUE / Adts.RATE)
        val token = generation.incrementAndGet()
        val current = Trace()
        trace = current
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
                    if (gain < 0) synchronized(this@Playback) {
                        if (token == generation.get()) {
                            current.reason = "focus-lost"
                            pause()
                        }
                    }
                }.build()
            try {
                current.phase = "focus"
                check(audio.requestAudioFocus(focus) == AudioManager.AUDIOFOCUS_REQUEST_GRANTED)
                current.phase = "index"
                val chunks = index?.takeIf { it.first == session }?.second
                    ?: Archive.segments(context,session).also {
                        synchronized(this@Playback) {
                            if (token == generation.get()) index = session to it
                        }
                    }
                if (token != generation.get()) return@execute
                val tail = chunks.last()
                val seek = Adts.seek(offsetMs,tail.startFrame+tail.frames)
                val limit = if (endMs == null) Long.MAX_VALUE else {
                    // A published frame time is rounded down to a millisecond.
                    // Use the actual first delivered sample, including seek skip.
                    check(seek.positionMs == offsetMs)
                    val first = seek.firstFrame * Adts.SAMPLES + seek.skipSamples
                    (endMs * Adts.RATE / 1000 - first).also { check(it > 0) }
                }
                current.phase = "decoder"
                decode(chunks,seek,token,attributes,current,limit)
                synchronized(this@Playback) {
                    if (token == generation.get()) {
                        current.phase = "ended"
                        pause(clear = true)
                    }
                }
            } catch (failure: Exception) {
                synchronized(this@Playback) {
                    if (token == generation.get()) {
                        errors.incrementAndGet()
                        current.reason = failure.javaClass.simpleName
                        pause(clear = true)
                        Capture.error(context.getString(R.string.play_error))
                    }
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
            index = null
            offset = 0
            id = null
        }
        Capture.changed()
    }

    fun release() {
        pause(clear = true)
        executor.shutdown()
    }

    private fun decode(chunks: List<Segment>, seek: Adts.Seek, token: Long,
                       attributes: AudioAttributes, current: Trace, limit: Long) {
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
                pump(codec, track, chunks, seek, token, current, limit)
            } finally {
                runCatching { codec.stop() }
                codec.release()
            }
        } finally {
            runCatching { track.pause(); track.flush() }
            track.release()
        }
    }

    private fun pump(codec: MediaCodec, track: AudioTrack, chunks: List<Segment>, seek: Adts.Seek,
                     token: Long, current: Trace, limit: Long) {
        current.phase = "seek"
        val point = chunks.binarySearch { it.startFrame.compareTo(seek.firstFrame) }
        var index = if (point >= 0) point else -point-2
        var data = chunks[index].audio()
        var cursor = 0
        var discard = seek.skipSamples
        repeat((seek.firstFrame - chunks[index].startFrame).toInt()) {
            cursor += Adts.size(data, cursor).also { check(it > 0) }
        }
        val info = MediaCodec.BufferInfo()
        var sent = 0L
        var written = 0L
        var eof = false
        var progress = SystemClock.elapsedRealtime()
        var started = false
        val capacity = track.bufferSizeInFrames
        check(capacity > 0)
        // Android recommends filling a streaming AudioTrack until its first short write before
        // play(). Starting it empty can leave a short final seek permanently below the threshold.
        fun startOutput() {
            if (started || written == 0L || token != generation.get()) return
            if (written < capacity) {
                if (Build.VERSION.SDK_INT >= 31) {
                    check(track.setStartThresholdInFrames(written.toInt()) > 0)
                } else {
                    track.setBufferSizeInFrames(written.toInt())
                }
            }
            synchronized(this@Playback) {
                if (token != generation.get()) return
                track.play()
                started = true
                current.phase = "playing"
            }
        }
        current.phase = "priming"
        // AudioTrack wraps after ~49.7h at 24 kHz.
        var previous = 0L
        var wraps = 0L
        fun head(): Long {
            val now = track.playbackHeadPosition.toLong() and 0xffffffffL
            if (previous-now > 0x7fffffffL) wraps += 1L shl 32
            previous = now
            return minOf(written,wraps+now)
        }
        fun position(): Long {
            if (!started) return 0L
            val played = maxOf(current.presented,head())
            current.presented = played
            synchronized(this@Playback) {
                if (token == generation.get()) offset = seek.positionMs + played * 1000 / Adts.RATE
            }
            return played
        }
        while (generation.get() == token) {
            if (!eof) {
                val input = codec.dequeueInputBuffer(5_000)
                if (input >= 0) {
                    val pts = sent * Adts.SAMPLES * 1_000_000 / Adts.RATE
                    val pastEnd = sent * Adts.SAMPLES - seek.skipSamples >= limit
                    if (!pastEnd && cursor == data.size && ++index < chunks.size) {
                        data = chunks[index].audio()
                        current.boundaries++
                        cursor = 0
                    }
                    if (pastEnd || cursor == data.size) {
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
                        val skip = minOf(discard,info.size/2)
                        discard -= skip
                        buffer.position(info.offset+skip*2)
                        val deliver = minOf((info.size/2 - skip).toLong(), limit-written).toInt()
                        buffer.limit(info.offset + (skip+deliver)*2)
                        while (buffer.hasRemaining() && token == generation.get()) {
                            val requested = buffer.remaining()
                            val count = track.write(buffer,requested,AudioTrack.WRITE_NON_BLOCKING)
                            check(count >= 0 && count % 2 == 0)
                            if (count > 0) {
                                written += count / 2
                                current.written = written
                                progress = SystemClock.elapsedRealtime()
                            }
                            if (!started && (count < requested || written >= capacity)) startOutput()
                            position()
                            if (count == 0) {
                                // An interrupted output route cannot monopolize the playback queue.
                                check(SystemClock.elapsedRealtime() - progress < 5000)
                                Thread.sleep(12)
                            }
                        }
                        progress = SystemClock.elapsedRealtime()
                    }
                    if (written == limit || info.flags and MediaCodec.BUFFER_FLAG_END_OF_STREAM != 0) {
                        startOutput()
                        current.phase = "draining"
                        val deadline = SystemClock.elapsedRealtime() + 2000 +
                            (written-current.presented)*1000L/Adts.RATE
                        while (token == generation.get() && position() < written) {
                            check(SystemClock.elapsedRealtime() < deadline)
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
