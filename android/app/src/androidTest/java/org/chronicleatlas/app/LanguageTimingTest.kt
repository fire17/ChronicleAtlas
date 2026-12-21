package org.chronicleatlas.app

import android.content.Context
import android.os.Build
import android.os.Bundle
import android.os.SystemClock
import androidx.test.core.app.ApplicationProvider
import androidx.test.ext.junit.runners.AndroidJUnit4
import androidx.test.platform.app.InstrumentationRegistry
import com.k2fsa.sherpa.onnx.*
import org.json.JSONObject
import org.junit.Assert.*
import org.junit.Assume.assumeTrue
import org.junit.Test
import org.junit.runner.RunWith
import java.io.File
import java.nio.ByteBuffer
import java.nio.ByteOrder

/** Runner-only ASR timing check. No microphone, identity matching, reference voices or text logs. */
@RunWith(AndroidJUnit4::class)
class LanguageTimingTest {
    @Test fun timedMultilingualExamples() {
        assumeTrue(InstrumentationRegistry.getArguments().getString("languages")=="yes")
        check(Build.HARDWARE in listOf("ranchu","goldfish") || Build.MODEL.contains("sdk_gphone"))
        val ctx=ApplicationProvider.getApplicationContext<Context>()
        val pack=VoicePack(ctx)
        check(!pack.dir.exists() && !Integration.enabled(ctx) && Archive.list(ctx).length()==0)
        try {
            pack.install { true }
            check(DecoderTiming.prepare(pack.dir))
            for (language in listOf("he","ar","en")) {
                val recognizer=OfflineRecognizer(config=OfflineRecognizerConfig(
                    modelConfig=OfflineModelConfig(whisper=OfflineWhisperModelConfig(
                        encoder=File(pack.dir,"encoder.onnx").absolutePath,
                        decoder=File(pack.dir,"decoder.onnx").absolutePath,
                        language=language,task="transcribe",enableTokenTimestamps=true),
                        tokens=File(pack.dir,"tokens.txt").absolutePath,modelType="whisper",numThreads=2)))
                var count=0
                var nativeMatch=0
                var timed=0
                var recovered=0
                var words=0
                var duration=0L
                val started=SystemClock.elapsedRealtime()
                try {
                    repeat(12) { i ->
                        val bytes=ctx.assets.open("language/$language-$i.f32").use { it.readBytes() }
                        val x=FloatArray(bytes.size/4)
                        ByteBuffer.wrap(bytes).order(ByteOrder.LITTLE_ENDIAN).asFloatBuffer().get(x)
                        require(x.size in 55000..105000)
                        duration+=x.size/16
                        val stream=recognizer.createStream()
                        val result=try {
                            stream.acceptWaveform(x,16000)
                            recognizer.decode(stream)
                            recognizer.getResult(stream)
                        } finally { stream.release() }
                        val joined=result.tokens.joinToString("").trim()==result.text.trim()
                        if (joined) nativeMatch++
                        val aligned=alignWords(result.text,result.tokens,result.timestamps,result.durations,Utterance(0,x.size))
                        if (result.text.isNotBlank()) count++
                        if (aligned!=null) {
                            assertEquals(result.text,aligned.joinToString("") { it.text })
                            var previous=0
                            for (w in aligned) {
                                check(w.start/16>=previous && w.end/16>w.start/16 && w.end<=x.size)
                                previous=w.end/16
                            }
                            words+=aligned.size
                            timed++
                            if (!joined) recovered++
                        }
                    }
                } finally { recognizer.release() }
                val report=JSONObject().put("language",language).put("clips",12).put("decoded",count)
                    .put("nativeTokenMatch",nativeMatch).put("timed",timed)
                    .put("additionalTimed",recovered).put("wordGroups",words)
                    .put("audioMs",duration).put("decodeMs",SystemClock.elapsedRealtime()-started)
                InstrumentationRegistry.getInstrumentation().sendStatus(2,Bundle().apply {
                    putString("stream","AtlasLanguage $report\n")
                })
                check(count>0 && words>0)
            }
        } finally {
            pack.dir.deleteRecursively()
        }
    }
}
