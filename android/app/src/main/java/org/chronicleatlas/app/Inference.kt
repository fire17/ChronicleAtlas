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

internal class Inference(dir: File): AutoCloseable {
    private fun File.pathOf(name: String) = File(this,name).absolutePath
    private val speakerConfig = SpeakerEmbeddingExtractorConfig(model=dir.pathOf("speaker.onnx"))
    private val diar = OfflineSpeakerDiarization(config=OfflineSpeakerDiarizationConfig(
        segmentation=OfflineSpeakerSegmentationModelConfig(
            pyannote=OfflineSpeakerSegmentationPyannoteModelConfig(model=dir.pathOf("segments.onnx"))),
        embedding=speakerConfig, clustering=FastClusteringConfig(threshold=.5f)))
    private val embed = SpeakerEmbeddingExtractor(config=speakerConfig)
    private val asr = OfflineRecognizer(config=OfflineRecognizerConfig(
        modelConfig=OfflineModelConfig(whisper=OfflineWhisperModelConfig(
            encoder=dir.pathOf("encoder.onnx"),decoder=dir.pathOf("decoder.onnx"),language="",task="transcribe"),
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
        val stream = asr.createStream()
        return try {
            stream.acceptWaveform(audio,16000)
            asr.decode(stream)
            asr.getResult(stream)
        } finally { stream.release() }
    }

    fun infer(chunk:Chunk,index:VoiceIndex,review:List<ReviewSpan>?=null,fallback:Boolean=false): List<JSONObject> {
        val samples = pcm16k(chunk.file)
        if (samples.size < 3200 || samples.none { abs(it)>.001f }) return emptyList()
        val turns = diar.process(samples).map {
            Span((it.start*16000).toInt().coerceIn(0,samples.size),
                (it.end*16000).toInt().coerceIn(0,samples.size),setOf(it.speaker))
        }
        val baseline=disjoint(turns)
        val spans=if (review==null) baseline else reviewSpans(baseline,review,samples.size)
        val model=if (review==null) "whisper-base-int8/pyannote3/wespeaker-v1"
            else "whisper-base-int8/nemotron-3-q8/pyannote3/wespeaker-v1"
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
            index.assign(vector(voiced), identities.values.toSet())?.let { identities[key] = it }
        }
        val out = mutableListOf<JSONObject>()
        for (s in spans) {
            val overlap = s.risk || s.labels.size>1
            val tag = if (overlap) null else s.labels.singleOrNull()?.let { identities[it] }
            var start = s.first
            while (start<s.last) {
                val end = min(start+16000*25,s.last)
                val result = if (end-start >= 4800) decode(samples.copyOfRange(start,end)) else null
                val beginMs = start/16L
                val endMs = min(end/16L,chunk.duration)
                if (endMs>beginMs) {
                    val speaker = tag?.let { "S"+(it+1).toString().padStart(3,'0') } ?: "unknown"
                    val row = evidence(chunk.session,chunk.offset+beginMs,chunk.offset+endMs,chunk.wall+beginMs,
                        speaker,result?.text.orEmpty(),model)
                        .put("reviewFallback",fallback)
                        .put("acousticReview",review!=null)
                        .put("language",result?.lang.orEmpty()).put("overlap",overlap)
                        .put("attribution",when { overlap -> "overlap"; tag==null -> "insufficient"; else -> "hypothesis" })
                        .put("candidates",JSONArray(s.labels.mapNotNull { identities[it] }.map { "S"+(it+1).toString().padStart(3,'0') }))
                    out.add(row)
                }
                start = end
            }
        }
        return out
    }
    override fun close() { asr.release(); embed.release(); diar.release() }
}
