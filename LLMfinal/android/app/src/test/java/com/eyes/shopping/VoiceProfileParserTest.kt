package com.eyes.shopping

import org.junit.Assert.*
import org.junit.Test

class VoiceProfileParserTest {
    private val original = Preferences(
        allergens = listOf("우유"), avoidIngredients = listOf("카페인"), sugarLimit = 7.0,
        explanationLength = "standard", autoVoice = false, configured = true
    )

    @Test fun allergyAliasesAppendWithoutChangingOtherPreferences() {
        val result = VoiceProfileParser.parse("계란과 땅콩 그리고 우유", VoiceTarget.ALLERGEN, original)
        assertEquals(listOf("우유", "달걀", "땅콩"), result.preferences.allergens)
        assertEquals(original.copy(allergens = listOf("우유", "달걀", "땅콩")), result.preferences)
        assertEquals(listOf("우유"), original.allergens)
        assertTrue(result.summary.contains("땅콩"))
    }

    @Test fun spokenAllergySentenceAndFullWidthInputAreNormalized() {
        assertEquals(listOf("우유", "대두", "밀"),
            VoiceProfileParser.parse("알레르기는 대두와 밀에 알레르기가 있어요.", VoiceTarget.ALLERGEN, original).preferences.allergens)
        assertEquals(listOf("우유", "쇠고기"),
            VoiceProfileParser.parse("소고기， 우유", VoiceTarget.ALLERGEN, original).preferences.allergens)
    }

    @Test fun unsupportedOrAmbiguousAllergyTextIsNeverPartiallyApplied() {
        listOf("우유 빼고 땅콩", "우유 말고 땅콩", "우유가 아니에요", "우유 없음", "우유 그리고", "우유,",
            "우유 비타민", "우유땅콩", "우유 삭제", "", " ").forEach { rejected(it, VoiceTarget.ALLERGEN) }
    }

    @Test fun allergyLimitIsAppliedToMergedUniqueValues() {
        val current = Preferences(allergens = DEFAULT_ALLERGENS.take(10))
        assertEquals(current, VoiceProfileParser.parse(DEFAULT_ALLERGENS.first(), VoiceTarget.ALLERGEN, current).preferences)
        assertThrows(IllegalArgumentException::class.java) {
            VoiceProfileParser.parse(DEFAULT_ALLERGENS[10], VoiceTarget.ALLERGEN, current)
        }
    }

    @Test fun avoidedIngredientAddsOneNameAndPreservesOtherFields() {
        val result = VoiceProfileParser.parse("기피 성분은 소다", VoiceTarget.AVOID, original)
        assertEquals(original.copy(avoidIngredients = listOf("카페인", "소다")), result.preferences)
        assertEquals(original, VoiceProfileParser.parse("카페인", VoiceTarget.AVOID, original).preferences)
    }

    @Test fun avoidCommandsAndExcessiveMergedListsAreRejected() {
        listOf("카페인 제외", "카페인 없어요", "카페인입니다", "카페인, 소금", "가".repeat(41))
            .forEach { rejected(it, VoiceTarget.AVOID) }
        assertThrows(IllegalArgumentException::class.java) {
            VoiceProfileParser.parse("소금", VoiceTarget.AVOID, Preferences(avoidIngredients = listOf("가", "나", "다", "라", "마")))
        }
    }

    @Test fun avoidLimitMatchesFiveSeparateFortyCharacterServerFields() {
        val existing = listOf("가", "나", "다", "라").map { it.repeat(40) }
        val current = original.copy(avoidIngredients = existing)
        val fifth = "마".repeat(40)
        val result = VoiceProfileParser.parse(fifth, VoiceTarget.AVOID, current)
        assertEquals(current.copy(avoidIngredients = existing + fifth), result.preferences)
        assertEquals(200, result.preferences.avoidIngredients.sumOf { it.length })
        assertEquals(result.preferences, VoiceProfileParser.parse(fifth, VoiceTarget.AVOID, result.preferences).preferences)
        assertThrows(IllegalArgumentException::class.java) {
            VoiceProfileParser.parse("바", VoiceTarget.AVOID, result.preferences)
        }
    }

    @Test fun sugarAcceptsNumericKoreanAndExplicitPerHundredGramBasis() {
        mapOf("0그램" to 0.0, "100그램" to 100.0, "５．５ g" to 5.5,
            "십 그램" to 10.0, "백그램" to 100.0, "오점오그램" to 5.5,
            "100그램당 당류 기준은 십점이오 그램 이하" to 10.25).forEach { (text, expected) ->
            val result = VoiceProfileParser.parse(text, VoiceTarget.SUGAR, original)
            assertEquals(original.copy(sugarLimit = expected), result.preferences)
        }
    }

    @Test fun sugarRefusesWrongBasisNegativeAndOutOfRangeAmounts() {
        listOf("-1그램", "101그램", "NaN", "Infinity", "100밀리리터당 5그램", "당류 삭제", "열그램", "오점그램")
            .forEach { rejected(it, VoiceTarget.SUGAR) }
    }

    @Test fun tooLongTranscriptIsRejectedBeforeParsing() {
        rejected("우유 ".repeat(200), VoiceTarget.ALLERGEN)
    }

    private fun rejected(text: String, target: VoiceTarget) {
        assertThrows("Must reject: $text", IllegalArgumentException::class.java) {
            VoiceProfileParser.parse(text, target, original)
        }
        assertEquals(listOf("우유"), original.allergens)
        assertEquals(listOf("카페인"), original.avoidIngredients)
        assertEquals(7.0, original.sugarLimit!!, 0.0)
    }
}
