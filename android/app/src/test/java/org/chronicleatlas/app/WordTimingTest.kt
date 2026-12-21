package org.chronicleatlas.app

import org.junit.Assert.*
import org.junit.Test

class WordTimingTest {
    @Test fun coverShortInterruptions() {
        val turns=listOf(Span(0,48000,setOf(0)),Span(48000,50100,setOf(1)),
            Span(50100,52100,setOf(0,1)),Span(52100,200000,setOf(0)))
        assertEquals(listOf(Utterance(0,200000)),utterances(turns,200000))
        val ids=mapOf(0 to 7,1 to 4)
        assertEquals(7,who(40000,48000,turns,ids).tag)
        assertEquals(4,who(48000,50000,turns,ids).tag)
        assertEquals("boundary",who(47000,50100,turns,ids).reason)
        assertNull(who(50000,64000,turns,ids).tag)
        assertEquals("overlap",who(50000,64000,turns,ids).reason)
        assertEquals("insufficient",who(47000,50100,turns,mapOf(0 to 7)).reason)
        assertEquals("insufficient",who(500,1100,turns,ids).reason)
    }
    @Test fun mixedLanguages() {
        val window=Utterance(16000,64000)
        val words=alignWords("שלום مرحبا World!",arrayOf(" של","ום"," مرحبا"," World","!"),
            floatArrayOf(0f,.2f,.5f,.9f,1.2f),floatArrayOf(.2f,.3f,.4f,.3f,0f),window)
        assertEquals(listOf("שלום"," مرحبا"," World!"),words!!.map { it.text })
        assertEquals(16000,words.first().start)
        assertEquals(35200,words.last().end)
        assertNull(alignWords("שלום",arrayOf(" שלו","\uFFFD"),floatArrayOf(0f,.1f),floatArrayOf(.1f,.1f),window))
        assertNull(alignWords("a b",arrayOf("a"," b"),floatArrayOf(0f,.08f),floatArrayOf(.1f,.3f),window))
        assertNull(alignWords("a b",arrayOf("a"," b"),floatArrayOf(0f,.1f),floatArrayOf(.1f,0f),window))
    }
    @Test fun groupingAcrossBytePieces() {
        // One Hebrew character and one Arabic character are split across token boundaries.
        val st=floatArrayOf(.1f,.2f,.3f,.4f)
        val d=FloatArray(4) { .1f }
        val clip=Utterance(0,16000)
        val pieces=arrayOf(" של","ם"," مرح","ا")
        val text="שלום مرحبا"
        val words=alignWords(text,pieces,st,d,clip)
        assertNotNull(words)
        assertEquals(text,words!!.joinToString("") { it.text })
        assertEquals(listOf(1600,4800),words.map { it.start })
        assertNull(alignWords("שלXם مرحبا",pieces,st,d,clip))
        assertNull(alignWords("שלום מרחבא",pieces,st,d,clip))
        assertNull(alignWords("שלום  مرحبا",pieces,st,d,clip))
        assertNull(alignWords("שלוים مرحبا",pieces,st,d,clip))
        assertNull(alignWords(text,pieces,st,floatArrayOf(.1f,.3f,.1f,.1f),clip))
        assertNull(alignWords(text,pieces,st,floatArrayOf(.1f,Float.NaN,.1f,.1f),clip))
    }
    @Test fun windowsBounded() {
        val spans=listOf(Span(0,321000,setOf(0)),Span(350000,355000,setOf(1)))
        val ranges=utterances(spans,355000)
        assertTrue(ranges.all { it.end-it.start<=320000 })
        assertEquals(326000,ranges.sumOf { it.end-it.start })
        assertEquals(350000,ranges.last().start)
    }
}
