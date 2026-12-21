package org.chronicleatlas.app

import com.k2fsa.sherpa.onnx.*
import java.io.File

/** Bounded transducer state, using speech windows extracted from already sealed audio. */
internal class HebrewRecognizer(private val dir:File,preview:Boolean=false):AutoCloseable {
    private fun path(name:String)=File(dir,name).absolutePath
    private val model=OnlineRecognizer(config=OnlineRecognizerConfig(
        modelConfig=OnlineModelConfig(transducer=OnlineTransducerModelConfig(
            encoder=path("encoder.int8.onnx"),decoder=path("decoder.int8.onnx"),joiner=path("joiner.int8.onnx")),
            tokens=path("tokens.txt"),modelType="zipformer2",numThreads=1),
        enableEndpoint=preview,decodingMethod="greedy_search"))
    private val flush=FloatArray(24000)
    private var streamPreview:OnlineStream?=null
    private var received=0
    /** Native frontend resampling retains the phase across writes. Limit
     * decoder context even when no endpoint is detected. No trailing flush
     * on close. Partial output is never evidence. */
    fun advance(pcm:ShortArray):String? {
        val stream=streamPreview ?: model.createStream().also { streamPreview=it }
        val samples=FloatArray(pcm.size) { pcm[it]/32768f }
        try { stream.acceptWaveform(samples,24000) } finally { samples.fill(0f) }
        received+=pcm.size
        var newest:String?=null
        while (model.isReady(stream)) {
            model.decode(stream)
            newest=model.getResult(stream).text.takeLast(240)
        }
        if (received>=24000*24 || (newest!=null && model.isEndpoint(stream))) reset()
        return newest
    }
    fun reset() {
        streamPreview?.release()
        streamPreview=null
        received=0
    }
    fun decode(audio:FloatArray):OnlineRecognizerResult {
        val stream=model.createStream()
        return try {
            stream.acceptWaveform(audio,16000)
            stream.acceptWaveform(flush,16000)
            stream.inputFinished()
            while (model.isReady(stream)) model.decode(stream)
            model.getResult(stream)
        } finally { stream.release() }
    }
    override fun close() { reset(); model.release() }
}
