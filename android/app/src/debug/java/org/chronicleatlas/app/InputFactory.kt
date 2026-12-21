package org.chronicleatlas.app

/** Tests supply deterministic PCM. There is no injectable source in the release APK. */
internal object InputFactory {
    @Volatile var synthetic: (() -> AudioInput)? = null
    fun open(): AudioInput = synthetic?.invoke() ?: Microphone()
}
