package org.chronicleatlas.app

import java.io.File
import java.io.FileOutputStream
import java.io.IOException
import java.security.DigestInputStream
import java.security.DigestOutputStream
import java.security.MessageDigest
import java.util.Base64

/** Expose already-computed alignment heads in one exact, verified Whisper decoder.
 * Reproduce these protobuf fields from ci/alignment.py. They contain only Gather,
 * Concat, eight head indices and an output declaration, no speech or parameters.
 */
internal object DecoderTiming {
    private const val BASE = "9759d217388a01b3a4c7c15533201067b48ae819c4daafc8624e64b9409dc02d"
    private const val ALIGNED = "1b14652b74953f4bd1ff2dcb59bbf4e1a0eb8ccc08af80e988c36d236871d7df"
    private const val ORIGINAL_BYTES = 130672026L
    private const val ALIGNED_BYTES = 130672433L
    private const val END = 130671989L
    private const val FIELDS = "Cj4KEy9Tb2Z0bWF4Xzdfb3V0cHV0XzAKB2hlYWRzXzMSCWFsaWduZWRfMyIGR2F0aGVyKgsKBGF4aXMYAaABAgo+ChMvU29mdG1heF85X291dHB1dF8wCgdoZWFkc180EglhbGlnbmVkXzQiBkdhdGhlcioLCgRheGlzGAGgAQIKPwoUL1NvZnRtYXhfMTFfb3V0cHV0XzAKB2hlYWRzXzUSCWFsaWduZWRfNSIGR2F0aGVyKgsKBGF4aXMYAaABAgpPCglhbGlnbmVkXzMKCWFsaWduZWRfNAoJYWxpZ25lZF81Ehdjcm9zc19hdHRlbnRpb25fd2VpZ2h0cyIGQ29uY2F0KgsKBGF4aXMYAaABAioQCAEQBzoBAUIHaGVhZHNfMyoSCAMQBzoDAgMHQgdoZWFkc180KhMIBBAHOgQBAgQGQgdoZWFkc181YkgKF2Nyb3NzX2F0dGVudGlvbl93ZWlnaHRzEi0KKwgBEicKBxIFYmF0Y2gKAggICggSBnRva2VucwoOEgxhdWRpb19mcmFtZXM="

    private fun MessageDigest.finish()=digest().joinToString("") { "%02x".format(it.toInt() and 255) }

    fun installed(file:File,digest:String):Boolean =
        file.name=="decoder.onnx" && file.length()==ALIGNED_BYTES && digest==ALIGNED

    /** Called only under PackWorker.lock. On low space the unmodified decoder remains usable. */
    fun prepare(dir:File):Boolean {
        val source=File(dir,"decoder.onnx")
        val staging=File(dir,"decoder-align.part")
        staging.delete()
        if (source.length()==ALIGNED_BYTES) return true // validated before atomic publication
        if (source.length()!=ORIGINAL_BYTES || dir.usableSpace<ALIGNED_BYTES+128_000_000L) return false
        try {
            val before=MessageDigest.getInstance("SHA-256")
            val after=MessageDigest.getInstance("SHA-256")
            DigestInputStream(source.inputStream(),before).use { input ->
                FileOutputStream(staging).use { file ->
                    val output=DigestOutputStream(file,after)
                    val buffer=ByteArray(64*1024)
                    fun transfer(bytes:Long,write:Boolean=true) {
                        var left=bytes
                        while (left>0) {
                            val n=input.read(buffer,0,minOf(left,buffer.size.toLong()).toInt())
                            if (n<=0) throw IOException("Incomplete decoder")
                            if (write) output.write(buffer,0,n)
                            left-=n
                        }
                    }
                    transfer(25)
                    transfer(4,false)
                    // Updated graph byte length, encoded as a protobuf varint.
                    output.write(byteArrayOf(0xef.toByte(),0xcd.toByte(),0xa7.toByte(),0x3e))
                    transfer(END-29)
                    output.write(Base64.getDecoder().decode(FIELDS))
                    transfer(ORIGINAL_BYTES-END)
                    if (input.read()!=-1) return false
                    output.flush()
                    if (before.finish()!=BASE || after.finish()!=ALIGNED || staging.length()!=ALIGNED_BYTES)
                        return false
                    file.fd.sync()
                }
            }
            return staging.renameTo(source)
        } catch (_:IOException) {
            return false
        } finally {
            staging.delete()
        }
    }
}
