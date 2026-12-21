package org.chronicleatlas.app

import android.media.MediaCodec
import android.media.MediaFormat
import android.os.SystemClock
import com.k2fsa.sherpa.onnx.*
import org.json.JSONArray
import org.json.JSONObject
import java.io.File
import java.nio.ByteBuffer
import java.nio.ByteOrder
import kotlin.math.*

internal data class Chunk(val session:String, val file:File, val offset:Long, val duration:Long, val wall:Long)

/** The existing primary-engine cutoff. Apply it once before requesting any optional review. */
internal fun speechInputEligible(samples: FloatArray) =
    samples.size >= 3200 && samples.any { abs(it) > .001f }

/** Decodes at most one rolling segment. AAC packets are kept separate during decode. */
internal fun pcm16k(file: File): FloatArray {
    require(file.length() in 1..(8191L*Adts.SEGMENT_FRAMES))
    val input = file.readBytes()
    val format = MediaFormat.createAudioFormat(MediaFormat.MIMETYPE_AUDIO_AAC, Adts.RATE, 1)
    format.setByteBuffer("csd-0", ByteBuffer.wrap(byteArrayOf(0x13,0x08)))
    val codec = MediaCodec.createDecoderByType(MediaFormat.MIMETYPE_AUDIO_AAC)
    val audio = FloatArray((Adts.SEGMENT_FRAMES+2)*Adts.SAMPLES)
    var total = 0
    try {
        codec.configure(format,null,null,0)
        codec.start()
        val info = MediaCodec.BufferInfo()
        var cursor = 0
        var eos = false
        var frame = 0L
        val until = SystemClock.elapsedRealtime()+60_000
        while (true) {
            check(SystemClock.elapsedRealtime()<until)
            if (!eos) {
                val index = codec.dequeueInputBuffer(2000)
                if (index>=0) {
                    val length = Adts.size(input,cursor)
                    eos = length == 0
                    if (!eos) codec.getInputBuffer(index)!!.apply {
                        clear()
                        put(input,cursor+Adts.HEADER,length-Adts.HEADER)
                    }
                    codec.queueInputBuffer(index,0,if (eos) 0 else length-Adts.HEADER,
                        frame++*Adts.SAMPLES*1_000_000L/Adts.RATE,if(eos) MediaCodec.BUFFER_FLAG_END_OF_STREAM else 0)
                    cursor += length
                }
            }
            val index = codec.dequeueOutputBuffer(info,2000)
            if (index>=0) {
                if (info.size>0) {
                    val b = codec.getOutputBuffer(index)!!.order(ByteOrder.nativeOrder())
                    b.position(info.offset)
                    repeat(info.size/2) { audio[total++] = b.short / 32768f }
                }
                codec.releaseOutputBuffer(index,false)
                if ((info.flags and MediaCodec.BUFFER_FLAG_END_OF_STREAM) != 0) break
            }
        }
    } finally {
        runCatching { codec.stop() }
        codec.release()
    }
    check(total > 0)
    // Low-pass 24 kHz PCM before 3:2 decimation. Two polyphase kernels.
    val kernels = Array(2) { phase ->
        val coeff = DoubleArray(31) {
            val x = it - 15 - phase*.5
            val y = if (x == 0.0) .62 else sin(PI*.62*x)/(PI*x)
            y * (.54 - .46*cos(2*PI*it/30))
        }
        val sum = coeff.sum()
        FloatArray(31) { (coeff[it]/sum).toFloat() }
    }
    return FloatArray(total*2/3) { i ->
        val a = i*3/2 - 15
        val c = kernels[i%2]
        var value = 0f
        for (j in c.indices) if (a+j in 0 until total) value += audio[a+j] * c[j]
        value
    }
}

internal class Inference(dir: File,val hebrewDir:File?=null): AutoCloseable {
    private fun File.pathOf(name: String) = File(this,name).absolutePath
    private val speakerConfig = SpeakerEmbeddingExtractorConfig(model=dir.pathOf("speaker.onnx"))
    private val diar = OfflineSpeakerDiarization(config=OfflineSpeakerDiarizationConfig(
        segmentation=OfflineSpeakerSegmentationModelConfig(
            pyannote=OfflineSpeakerSegmentationPyannoteModelConfig(model=dir.pathOf("segments.onnx"))),
        embedding=speakerConfig, clustering=FastClusteringConfig(threshold=.5f)))
    private val embed = SpeakerEmbeddingExtractor(config=speakerConfig)
    private val hebrew=hebrewDir?.let { HebrewRecognizer(it) }
    private val timing=hebrew==null && DecoderTiming.prepare(dir)
    private val asr = if (hebrew!=null) null else OfflineRecognizer(config=OfflineRecognizerConfig(
        modelConfig=OfflineModelConfig(whisper=OfflineWhisperModelConfig(
            encoder=dir.pathOf("encoder.onnx"),decoder=dir.pathOf("decoder.onnx"),language="",task="transcribe",
            enableTokenTimestamps=timing),
            tokens=dir.pathOf("tokens.txt"),modelType="whisper",numThreads=2)))
    private fun vector(audio: FloatArray): FloatArray? {
        val stream = embed.createStream()
        return try {
            stream.acceptWaveform(audio,16000)
            stream.inputFinished()
            if (embed.isReady(stream)) embed.compute(stream) else null
        } finally { stream.release() }
    }
    private fun decode(audio: FloatArray): OfflineRecognizerResult {
        val engine=checkNotNull(asr)
        val stream = engine.createStream()
        return try {
            stream.acceptWaveform(audio,16000)
            engine.decode(stream)
            engine.getResult(stream)
        } finally { stream.release() }
    }

    /** The caller owns and clears the decoded PCM. A withdrawn request has no result. */
    fun infer(chunk:Chunk,index:VoiceIndex,samples:FloatArray,review:List<ReviewSpan>?,
              fallback:Boolean,allowed:()->Boolean):List<JSONObject>? {
        if (!allowed()) return null
        val turns = diar.process(samples).map {
            Span((it.start*16000).toInt().coerceIn(0,samples.size),
                (it.end*16000).toInt().coerceIn(0,samples.size),setOf(it.speaker))
        }
        if (!allowed()) return null
        val baseline=disjoint(turns)
        val spans=if (review==null) baseline else reviewSpans(baseline,review,samples.size)
        val recognizer=if (hebrew!=null) "zipformer2-he-66m-int8" else "whisper-base-int8"
        val model=recognizer+if (review==null) "/pyannote3/wespeaker-v1"
            else "/nemotron-3-q8/pyannote3/wespeaker-v1"
        val identities = mutableMapOf<Int,Int>()
        // Estimate session continuity only from clean, long, non-overlapping speech.
        for ((key,group) in spans.filter { !it.risk && it.labels.size==1 }.groupBy { it.labels.first() }
            .entries.sortedByDescending { it.value.sumOf { s -> s.last-s.first } }) {
            val voiced = FloatArray(min(8*16000,group.sumOf { it.last-it.first }))
            if (voiced.size < 16000) continue
            var at = 0
            for (s in group.sortedByDescending { it.last-it.first }) {
                val n = min(voiced.size-at,s.last-s.first)
                samples.copyInto(voiced,at,s.first,s.first+n)
                at += n
                if (at == voiced.size) break
            }
            try {
                if (!allowed()) return null
                if (sufficientVoice(voiced))
                    index.assign(vector(voiced), identities.values.toSet())?.let { identities[key] = it }
            } finally { voiced.fill(0f) }
        }
        val out = mutableListOf<JSONObject>()
        fun label(v:Int?)=v?.let { "S"+(it+1).toString().padStart(3,'0') } ?: "unknown"
        fun describe(row:JSONObject,voice:Attribution):JSONObject = row
            .put("speaker",label(voice.tag))
            .put("attribution",voice.reason)
            .put("candidates",JSONArray(voice.options.map { label(it) }))
        for (window in utterances(spans,samples.size)) {
            if (!allowed()) return null
            val duration=window.end-window.start
            val audio=if (duration>=4800) samples.copyOfRange(window.start,window.end) else null
            val result=if (audio!=null && hebrew==null) {
                try { decode(audio) } finally { audio.fill(0f) }
            } else null
            val he=if (audio!=null && hebrew!=null) {
                try { hebrew.decode(audio) } finally { audio.fill(0f) }
            } else null
            val timed=when {
                he!=null -> emissionWords(he.text,he.tokens,he.timestamps,window)
                result!=null && timing -> alignWords(result.text,result.tokens,result.timestamps,result.durations,window)
                else -> null
            }?.takeIf { it.last().end/16L<=chunk.duration }
            fun add(a:Int,b:Int,text:String,voice:Attribution,words:JSONArray?) {
                val begin=a/16L
                val end=min(b/16L,chunk.duration)
                if (begin>=end) return
                val row=evidence(chunk.session,chunk.offset+begin,chunk.offset+end,chunk.wall+begin,
                    label(voice.tag),text,model)
                describe(row,voice)
                    .put("reviewFallback",fallback)
                    .put("acousticReview",review!=null)
                    .put("language",if (he!=null) "he" else result?.lang.orEmpty())
                    .put("overlap",voice.overlap>0)
                    .put("timing",when {
                        words==null -> "window"
                        he!=null -> "zipformer-emission-estimate-v1"
                        else -> "whisper-dtw-base-v1"
                    })
                if (words!=null) row.put("words",words)
                out.add(row)
            }
            if (timed==null) {
                // Never backfill uniformly spaced times. Mixed or unaligned speech stays together.
                val voice=who(window.start,window.end,spans,identities)
                add(window.start,window.end,he?.text ?: result?.text.orEmpty(),voice,null)
                continue
            }
            val matched=timed.map {
                if (he!=null) guardedAttribution(it,spans,identities) else who(it.start,it.end,spans,identities)
            }
            var at=0
            while (at<timed.size) {
                val start=at
                val first=matched[at]
                val text=StringBuilder()
                val words=JSONArray()
                var shared=0
                do {
                    val w=timed[at]
                    val voice=matched[at]
                    text.append(w.text)
                    shared+=voice.overlap
                    words.put(describe(JSONObject(),voice).put("text",w.text)
                        .put("start_ms",chunk.offset+w.start/16)
                        .put("end_ms",chunk.offset+w.end/16)
                        .put("overlap_ms",(voice.overlap+15)/16))
                    at++
                } while (at<timed.size && matched[at].reason==first.reason &&
                    matched[at].tag==first.tag && matched[at].options==first.options &&
                    timed[at].start-timed[at-1].end<=8000)
                add(timed[start].start,timed[at-1].end,text.toString(),first.copy(overlap=shared),words)
            }
        }
        return out
    }
    override fun close() { hebrew?.close(); asr?.release(); embed.release(); diar.release() }
}
