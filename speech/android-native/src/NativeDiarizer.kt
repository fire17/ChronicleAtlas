package org.chronicleatlas.speech

import java.io.Closeable
import java.io.File
import java.security.MessageDigest

/** Frame-major probabilities. Each frame covers 10 ms relative to this epoch. */
class Frames internal constructor(
    val firstFrame: Long,
    val speakerCount: Int,
    val probabilities: FloatArray,
) {
    val frameCount: Int get() = probabilities.size / speakerCount
}

/**
 * One bounded epoch of anonymous acoustic activity. Each input is 16 kHz mono float PCM.
 * Use off the capture and UI threads, and always close the handle. Voices are local to
 * one epoch. No microphone, transport, account, file output or background worker.
 */
class NativeDiarizer @JvmOverloads constructor(
    modelPath: String,
    centerFrames: Int = 100,
    epochMs: Int = 120_000,
    rightFrames: Int = 1,
    cacheFrames: Int = 264,
) : Closeable {
    companion object {
        const val SPEAKERS = 8
        const val MODEL_SHA256 = "08456d9e22cd9a323c0364d98375f3746d6e68507ebb705cd46438c534c7a3a1"
        private val loadLibrary by lazy { System.loadLibrary("chronicle_nemo") }
    }

    private var handle = 0L
    private var closedEpoch = false
    private var frame = 0L
    private var remaining = 0

    init {
        require(centerFrames in 1..264 && epochMs in 1..600_000)
        require(rightFrames in 1..4 && cacheFrames in setOf(128, 264))
        val file = File(modelPath).canonicalFile
        require(file.isFile && file.length() == 107_012_128L) { "Unexpected model file" }
        val hash = MessageDigest.getInstance("SHA-256")
        file.inputStream().buffered().use { input ->
            val block = ByteArray(64 * 1024)
            while (true) {
                val n = input.read(block)
                if (n < 0) break
                hash.update(block, 0, n)
            }
        }
        val actual = hash.digest().joinToString("") { (it.toInt() and 255).toString(16).padStart(2, '0') }
        require(actual == MODEL_SHA256) { "Model verification failed" }
        loadLibrary
        if (bridgeVersionNative() != 3) throw UnsatisfiedLinkError("Unsupported native bridge")
        remaining = epochMs * 16
        handle = openNative(file.path.toByteArray(Charsets.UTF_8), centerFrames, epochMs,
            rightFrames, cacheFrames)
        check(handle != 0L) { "No native handle" }
    }

    @Synchronized
    fun push(samples: FloatArray): Frames {
        check(handle != 0L && !closedEpoch) { "Epoch already ended" }
        require(samples.size in 1..16_000 && samples.size <= remaining)
        require(samples.all { it.isFinite() && it in -1f..1f })
        val output = advance(samples)
        remaining -= samples.size
        return output
    }

    @Synchronized
    fun finish(): Frames {
        check(handle != 0L && !closedEpoch) { "Epoch already ended" }
        closedEpoch = true
        return advance(null)
    }

    /** Used only after one window was completely flushed in the same session. */
    @Synchronized
    internal fun nextEpoch(epochMs: Int) {
        check(handle != 0L && closedEpoch)
        require(epochMs in 1..600_000)
        try {
            restartNative(handle, epochMs)
            frame = 0L
            closedEpoch = false
            remaining = epochMs * 16
        } catch (failure: Throwable) {
            close()
            throw failure
        }
    }

    private fun advance(samples: FloatArray?): Frames {
        try {
            val values = feedNative(handle, samples)
            check(values.size % SPEAKERS == 0)
            val chunk = Frames(frame, SPEAKERS, values)
            frame += chunk.frameCount
            return chunk
        } catch (failure: Throwable) {
            close()
            throw failure
        }
    }

    @Synchronized
    override fun close() {
        val current = handle
        handle = 0
        closedEpoch = true
        if (current != 0L) destroyNative(current)
    }

    private external fun bridgeVersionNative(): Int
    private external fun openNative(path: ByteArray, center: Int, epochMs: Int, right: Int, cache: Int): Long
    private external fun feedNative(handle: Long, samples: FloatArray?): FloatArray
    private external fun restartNative(handle: Long, epochMs: Int)
    private external fun destroyNative(handle: Long)
}
