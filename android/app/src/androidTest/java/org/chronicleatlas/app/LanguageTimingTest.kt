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
import java.net.UnknownHostException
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
            // An emulator can accept ADB before its resolver is available.
            // Reuse completed, hash-checked files. All other failures propagate.
            var retries=0
            while (true) {
                try {
                    pack.install { true }
                    break
                } catch (e:UnknownHostException) {
                    if (retries==2) throw e
                    retries++
                    SystemClock.sleep(10_000L*retries)
                }
            }
            check(DecoderTiming.prepare(pack.dir))
            hebrewMode(ctx)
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

    private fun hebrewMode(ctx:Context) {
        val pack=VoicePack(ctx,hebrew=true)
        val prefs=Integration.prefs(ctx)
        check(!pack.dir.exists() && !HebrewPack.requested(ctx))
        try {
            prefs.edit().putBoolean("enabled",true).commit()
            assertTrue(runCatching { HebrewPack.install(ctx,false) }.isFailure)
            assertTrue(runCatching { HebrewPack.select(ctx,true) }.isFailure)
            assertNull(HebrewPack.activeDir(ctx))
            HebrewPack.install(ctx,true)
            val deadline=SystemClock.elapsedRealtime()+180000
            while (!pack.ready() && SystemClock.elapsedRealtime()<deadline) SystemClock.sleep(200)
            check(pack.ready() && HebrewPack.activeDir(ctx)==pack.dir)
            val started=SystemClock.elapsedRealtime()
            var elapsedAudio=0L
            var timed=0
            var tokens=0
            var grouped=0
            var complete=0
            HebrewRecognizer(pack.dir).use { recognizer ->
                repeat(12) { i ->
                    val bytes=ctx.assets.open("language/he-$i.f32").use { it.readBytes() }
                    val samples=FloatArray(bytes.size/4)
                    ByteBuffer.wrap(bytes).order(ByteOrder.LITTLE_ENDIAN).asFloatBuffer().get(samples)
                    elapsedAudio+=samples.size/16
                    val r=recognizer.decode(samples)
                    check(r.text.isNotBlank() && r.tokens.size==r.timestamps.size)
                    if (r.tokens.joinToString("").replace('▁',' ').trim()==r.text.trim()) complete++
                    tokens+=r.tokens.size
                    val words=emissionWords(r.text,r.tokens,r.timestamps,Utterance(0,samples.size))
                    if (words!=null) {
                        assertEquals(r.text,words.joinToString("") { it.text })
                        timed++
                        grouped+=words.size
                        check(words.first().start>=0 && words.last().end<=samples.size)
                    }
                }
            }
            val report=JSONObject().put("language","he-zipformer").put("clips",12)
                .put("audioMs",elapsedAudio).put("decodeMs",SystemClock.elapsedRealtime()-started)
                .put("timed",timed).put("nativeTokenMatch",complete).put("tokens",tokens).put("wordGroups",grouped)
            InstrumentationRegistry.getInstrumentation().sendStatus(2,Bundle().apply {
                putString("stream","AtlasLanguage $report\n")
            })
            check(timed>0 && complete>=timed)
            livePreview(ctx)
            CaptionScreen(ctx).verify()
            HebrewPack.select(ctx,false)
            assertNull(HebrewPack.activeDir(ctx))
            assertTrue(pack.ready())
            HebrewPack.select(ctx,true)
            check(!HebrewPack.sameSelection(ctx,null))
            HebrewPack.remove(ctx)
            assertNull(HebrewPack.activeDir(ctx))
            val until=SystemClock.elapsedRealtime()+10000
            while (pack.dir.exists() && SystemClock.elapsedRealtime()<until) SystemClock.sleep(100)
            assertFalse(pack.dir.exists())
        } finally {
            HebrewPack.remove(ctx)
            prefs.edit().remove("enabled").commit()
        }
    }

    /** Exercises the same as-captured 24 kHz path without ever opening a mic. */
    private fun livePreview(ctx:Context) {
        val link=CaptionLink(ctx,"synthetic")
        val frame=ByteBuffer.allocateDirect(2048).order(ByteOrder.LITTLE_ENDIAN)
        var frames=0
        var first=0L
        var changes=0
        var prior=""
        try {
            repeat(96) { link.ring.offer(frame) }
            val timeout=SystemClock.elapsedRealtime()+12000
            while (link.alive() && !link.interrupted && SystemClock.elapsedRealtime()<timeout) {
                link.beat()
                SystemClock.sleep(100)
            }
            check(link.interrupted && link.alive())
            val start=SystemClock.elapsedRealtime()
            repeat(3) { i ->
                val bytes=ctx.assets.open("language/he-$i.f32").use { it.readBytes() }
                val samples=ByteBuffer.wrap(bytes).order(ByteOrder.LITTLE_ENDIAN).asFloatBuffer()
                for (n in 0 until samples.remaining()*3/2) {
                    frame.putShort((samples.get(n*2/3).coerceIn(-1f,1f)*32767).toInt().toShort())
                    if (frame.hasRemaining()) continue
                    val due=start+(++frames*1024L)/24L
                    SystemClock.sleep(maxOf(0L,due-SystemClock.elapsedRealtime()))
                    link.beat()
                    link.ring.offer(frame)
                    check(frame.position()==2048 && link.alive())
                    frame.clear()
                    val text=link.text
                    if (text.isNotBlank() && text!=prior) {
                        if (first==0L) first=SystemClock.elapsedRealtime()-start
                        check(text.length<=240)
                        prior=text
                        changes++
                    }
                }
            }
            check(changes>0)
            SystemClock.sleep(3500)
            check(!link.alive() && link.text.isEmpty())
            val report=JSONObject().put("language","he-stream").put("frames",frames).put("updates",changes)
                .put("firstMs",first).put("expired",true).put("overflow",true)
            InstrumentationRegistry.getInstrumentation().sendStatus(2,Bundle().apply {
                putString("stream","AtlasLanguage $report\n")
            })
        } finally { link.close() }
    }
}
