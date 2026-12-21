package org.chronicleatlas.app

internal object InputFactory {
    fun open(): AudioInput = Microphone()
}
