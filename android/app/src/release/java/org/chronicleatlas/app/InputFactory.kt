package org.chronicleatlas.app

internal object InputFactory {
    fun freeSpace(folder: java.io.File) = folder.usableSpace
    fun open(): AudioInput = Microphone()
}
