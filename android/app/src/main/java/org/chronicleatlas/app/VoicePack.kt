package org.chronicleatlas.app

import android.content.Context
import org.json.JSONArray
import java.io.File
import java.io.FileOutputStream
import java.net.URL
import java.security.MessageDigest
import javax.net.ssl.HttpsURLConnection

/** Model supply is one way. No recordings, device identifiers or model outputs in requests. */
internal class VoicePack(private val context: Context, private val review:Boolean=false,
                         private val hebrew:Boolean=false) {
    init { require(!hebrew || !review) }
    val dir = File(context.noBackupFilesDir, when {
        hebrew -> "hebrew-v1"
        review -> "review-v1"
        else -> "voices-v1"
    })
    private val manifest by lazy {
        val name=when {
            hebrew -> "hebrew.json"
            review -> "reviewpack.json"
            else -> "voicepack.json"
        }
        JSONArray(context.assets.open(name).bufferedReader().use { it.readText() })
    }
    fun ready() = File(dir, "ready").isFile
    fun install(keepGoing: () -> Boolean) {
        dir.mkdirs()
        for (i in 0 until manifest.length()) {
            check(keepGoing())
            val spec = manifest.getJSONArray(i)
            val file = File(dir, spec.getString(0))
            val expected = spec.getLong(1)
            val digest = spec.getString(2)
            if (file.isFile && (file.length()==expected || file.name=="decoder.onnx")) {
                val bytes=sha(file)
                if ((file.length()==expected && bytes==digest) || DecoderTiming.installed(file,bytes)) continue
            }
            check(dir.usableSpace > expected + 128_000_000)
            val part = File(dir,"download.part")
            val request = URL(spec.getString(3)).openConnection() as HttpsURLConnection
            request.connectTimeout = 20_000
            request.readTimeout = 60_000
            request.setRequestProperty("Accept-Encoding","identity")
            try {
                check(request.responseCode == 200)
                request.inputStream.use { input ->
                    FileOutputStream(part).use { output ->
                        val buf = ByteArray(65536)
                        var count = 0L
                        while (true) {
                            val n = input.read(buf)
                            if (n < 0) break
                            count += n
                            check(count <= expected && keepGoing())
                            output.write(buf,0,n)
                        }
                        output.fd.sync()
                    }
                }
                check(part.length() == expected && sha(part) == digest)
                check(part.renameTo(file))
            } finally {
                request.disconnect()
                part.delete()
            }
        }
        check(keepGoing())
        File(dir, "ready").writeText("1")
    }

    private fun sha(file: File): String {
        val hash = MessageDigest.getInstance("SHA-256")
        file.inputStream().use { input ->
            val buffer = ByteArray(65536)
            while (true) {
                val n = input.read(buffer)
                if (n < 0) break
                hash.update(buffer, 0, n)
            }
        }
        return hash.digest().joinToString("") { "%02x".format(it.toInt() and 255) }
    }
}
