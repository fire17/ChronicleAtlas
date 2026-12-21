package org.chronicleatlas.app

import com.k2fsa.sherpa.onnx.*
import java.io.File

/** Bounded transducer state, using speech windows extracted from already sealed audio. */
internal class HebrewRecognizer(private val dir:File):AutoCloseable {
    private fun path(name:String)=File(dir,name).absolutePath
    private val model=OnlineRecognizer(config=OnlineRecognizerConfig(
        modelConfig=OnlineModelConfig(transducer=OnlineTransducerModelConfig(
            encoder=path("encoder.int8.onnx"),decoder=path("decoder.int8.onnx"),joiner=path("joiner.int8.onnx")),
            tokens=path("tokens.txt"),modelType="zipformer2",numThreads=1),
        enableEndpoint=false,decodingMethod="greedy_search"))
    private val flush=FloatArray(24000)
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
    override fun close()=model.release()
}
