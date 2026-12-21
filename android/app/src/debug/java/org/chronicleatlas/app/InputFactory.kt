package org.chronicleatlas.app

/** Tests supply deterministic PCM. There is no injectable source in the release APK. */
internal object InputFactory {
    @Volatile var availableBytes: Long? = null
    fun freeSpace(folder: java.io.File) = availableBytes ?: folder.usableSpace
    @Volatile var synthetic: (() -> AudioInput)? = null
    // The virtual mic lab can reject earlier candidates. All accepted rates use AudioRecord.
    @Volatile var requiredRate: Int? = null
    fun open(): AudioInput {
        synthetic?.let { return it() }
        val selected = requiredRate ?: return Microphone()
        return Microphone { rate ->
            require(rate == selected)
            HardwareInput(rate)
        }
    }
}
