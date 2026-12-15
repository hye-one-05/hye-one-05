package com.eyes.shopping

import org.junit.Assert.*
import org.junit.Test

class SpeechChunksTest {
    @Test fun emptyTextProducesNoUtterances() {
        assertEquals(emptyList<String>(), splitSpeechText(" \n ", 30))
    }

    @Test fun longKoreanResultPreservesWordsInBoundedChunks() {
        val text = "상품을 확인했어요. 등록한 우유의 함유 표시가 있어요. 확인이 어려운 항목은 제품 뒷면을 촬영해 주세요. ".repeat(90).trim()
        val chunks = splitSpeechText(text, 120)
        assertTrue(chunks.size > 1)
        assertTrue(chunks.all { it.isNotBlank() && it.length <= 120 })
        assertEquals(text.replace(Regex("\\s+"), ""), chunks.joinToString("").replace(Regex("\\s+"), ""))
    }

    @Test fun unspacedTextIsSplitWithoutDroppingCharacters() {
        val text = "가나다라마바사".repeat(100)
        val chunks = splitSpeechText(text, 31)
        assertTrue(chunks.all { it.length <= 31 })
        assertEquals(text, chunks.joinToString(""))
    }

    @Test fun surrogatePairsAreKeptTogether() {
        val text = "가😀나다😀라😀마😀바😀".repeat(4)
        val chunks = splitSpeechText(text, 7)
        assertEquals(text, chunks.joinToString(""))
        assertTrue(chunks.all { !Character.isLowSurrogate(it.first()) && !Character.isHighSurrogate(it.last()) })
    }

    @Test fun invalidLimitIsRejected() {
        assertThrows(IllegalArgumentException::class.java) { splitSpeechText("내용", 1) }
    }
}
