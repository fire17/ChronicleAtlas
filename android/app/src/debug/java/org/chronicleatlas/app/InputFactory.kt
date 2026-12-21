package org.chronicleatlas.app

/** Tests supply deterministic PCM. There is no injectable source in the release APK. */
internal object InputFactory {
    @Volatile var availableBytes: Long? = null
    @Volatile var checkpoint: ((java.io.File) -> Unit)? = null
    @Volatile var hardware: ((Int) -> AudioInput)? = null
    fun freeSpace(folder: java.io.File): Long {
        checkpoint?.invoke(folder)
        return availableBytes ?: folder.usableSpace
    }
    @Volatile var synthetic: (() -> AudioInput)? = null
    // The virtual mic lab can reject earlier candidates. All accepted rates use AudioRecord.
    @Volatile var requiredRate: Int? = null
    fun open(): AudioInput {
        synthetic?.let { return it() }
        val selected = requiredRate
        val observer = hardware
        if (selected == null && observer == null) return Microphone()
        return Microphone { rate ->
            if (selected != null) require(rate == selected)
            observer?.invoke(rate) ?: HardwareInput(rate)
        }
    }
}
