package com.eyes.shopping

import java.text.Normalizer

enum class VoiceTarget(val label: String) {
    ALLERGEN("알레르기 추가"), AVOID("기피 성분 추가"), SUGAR("당류 기준")
}

data class VoicePreview(val summary: String, val preferences: Preferences)

/** A proposal only: the caller must show it and obtain the user's Apply action. */
object VoiceProfileParser {
    private val aliases = mapOf("계란" to "달걀", "난류" to "달걀", "소고기" to "쇠고기")
    private val negative = Regex("없|아니|않|빼|제외|괜찮|해제|취소|삭제|말고")
    private val separator = Regex("^(?:[\\s,，·、]+|그리고\\s*|이랑\\s*|하고\\s*|랑\\s*|와\\s*|과\\s*)+")

    fun parse(text: String, target: VoiceTarget, current: Preferences): VoicePreview {
        require(text.length <= 500) { "입력 내용이 너무 길어요. 항목 이름만 말해 주세요." }
        var value = Normalizer.normalize(text, Normalizer.Form.NFKC).trim()
            .replace(Regex("[.!?。]+$"), "").trim()
        require(value.isNotEmpty()) { "인식한 내용이 없어요. 다시 말하거나 직접 입력해 주세요." }
        require(!negative.containsMatchIn(value)) { "추가할 항목만 말해 주세요. 제외나 삭제 표현은 자동 적용하지 않아요." }
        val base = current.validate()
        return when (target) {
            VoiceTarget.ALLERGEN -> {
                value = value.replace(Regex("^(?:알레르기|알러지)(?:는|가|항목은|항목에)?\\s*"), "")
                    .replace(Regex("(?:에\\s*)?(?:알레르기|알러지)(?:가)?\\s*(?:있어요|있습니다|있어|등록)?$"), "").trim()
                val names = (DEFAULT_ALLERGENS + aliases.keys).sortedByDescending { it.length }
                val found = mutableListOf<String>()
                while (value.isNotEmpty()) {
                    val name = names.firstOrNull { value.startsWith(it) }
                        ?: throw IllegalArgumentException("지원하는 항목 이름만 말해 주세요. 예를 들어 우유와 땅콩이에요.")
                    found += aliases[name] ?: name
                    value = value.drop(name.length)
                    if (value.isNotEmpty()) {
                        val gap = separator.find(value)
                            ?: throw IllegalArgumentException("항목 사이를 띄우거나 그리고로 구분해 주세요.")
                        value = value.drop(gap.value.length)
                        require(value.isNotEmpty()) {
                            "알레르기 항목 이름으로 끝내 주세요."
                        }
                    }
                }
                require(found.isNotEmpty()) { "추가할 알레르기 항목 이름을 말해 주세요." }
                val merged = (base.allergens + found).distinct()
                require(merged.size <= 10) { "알레르기는 10개까지예요. 기존 목록을 먼저 수정해 주세요." }
                VoicePreview("적용할 알레르기는 ${merged.joinToString(", ")}입니다. 기존 항목에 추가해요.",
                    base.copy(allergens = merged).validate())
            }
            VoiceTarget.AVOID -> {
                value = value.replace(Regex("^기피\\s*성분(?:은|으로)?\\s*"), "").trim()
                require(Regex("^[가-힣a-zA-Z0-9 -]{1,40}$").matches(value) &&
                    !Regex("(?:예요|이에요|입니다|해주세요|해 주세요|있어요|있습니다)$").containsMatchIn(value)) {
                    "기피 성분 이름 하나만 말해 주세요. 예를 들어 카페인이에요."
                }
                val merged = (base.avoidIngredients + value).distinct()
                require(merged.size <= 5) {
                    "기피 성분은 각각 40자 이내로 5개까지예요. 기존 목록을 먼저 수정해 주세요."
                }
                VoicePreview("적용할 기피 성분은 ${merged.joinToString(", ")}입니다. 기존 항목에 추가해요.",
                    base.copy(avoidIngredients = merged).validate())
            }
            VoiceTarget.SUGAR -> {
                value = value.replace(Regex("^(?:(?:100|백)\\s*(?:g|그램)\\s*당\\s*)?(?:당류\\s*)?(?:기준(?:은)?\\s*)?", RegexOption.IGNORE_CASE), "")
                    .replace(Regex("\\s*(?:g|그램)\\s*(?:이하|까지)?$", RegexOption.IGNORE_CASE), "").trim()
                val amount = if (Regex("^\\d+(?:\\.\\d+)?$").matches(value)) value.toDoubleOrNull()
                    else koreanAmount(value)
                require(amount != null && amount.isFinite() && amount in 0.0..100.0) {
                    "당류 기준은 0부터 100그램 사이로 말해 주세요. 예를 들어 십 그램이에요."
                }
                val number = if (amount % 1.0 == 0.0) amount.toInt().toString() else amount.toString()
                VoicePreview("100그램당 당류 기준을 ${number}그램으로 설정해요. 다른 항목은 유지해요.",
                    base.copy(sugarLimit = amount).validate())
            }
        }
    }

    private fun koreanAmount(text: String): Double? {
        val value = text.replace(" ", "")
        val pieces = value.split('점')
        if (pieces.size !in 1..2) return null
        val integral = (0..100).firstOrNull { koreanInteger(it) == pieces[0] || it == 0 && pieces[0] == "공" }
            ?: return null
        if (pieces.size == 1) return integral.toDouble()
        val digits = "영일이삼사오육칠팔구"
        val fraction = pieces[1]
        if (fraction.isEmpty() || fraction.length > 3) return null
        val numeric = fraction.map { if (it == '공') 0 else digits.indexOf(it) }
        if (numeric.any { it < 0 }) return null
        return "$integral.${numeric.joinToString("")}".toDoubleOrNull()
    }

    private fun koreanInteger(n: Int): String {
        if (n == 0) return "영"
        if (n == 100) return "백"
        val digits = arrayOf("", "일", "이", "삼", "사", "오", "육", "칠", "팔", "구")
        return (if (n >= 10) (if (n >= 20) digits[n / 10] else "") + "십" else "") + digits[n % 10]
    }
}
