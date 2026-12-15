package com.eyes.shopping

import org.json.JSONArray
import org.json.JSONObject

val DEFAULT_ALLERGENS = listOf(
    "우유", "땅콩", "밀", "대두", "달걀", "새우", "오징어", "게", "조개류",
    "쇠고기", "돼지고기", "닭고기", "메밀", "고등어", "복숭아", "토마토", "호두", "잣"
)

data class Preferences(
    val allergens: List<String> = emptyList(),
    val avoidIngredients: List<String> = emptyList(),
    val sugarLimit: Double? = null,
    val explanationLength: String = "short",
    val autoVoice: Boolean = true,
    val configured: Boolean = false
) {
    fun validate(): Preferences {
        require(allergens.size <= 10) { "알레르기는 10개까지 선택해 주세요." }
        require(allergens.all { it in DEFAULT_ALLERGENS }) { "지원하는 알레르기 항목을 선택해 주세요." }
        require(avoidIngredients.size <= 5) { "기피 성분은 5개까지 등록할 수 있어요." }
        val avoid = avoidIngredients.map { it.trim() }
        require(avoid.all { it.isNotEmpty() && it.length <= 40 }) { "기피 성분은 각각 1~40자로 입력해 주세요." }
        require(sugarLimit == null || (sugarLimit.isFinite() && sugarLimit in 0.0..100.0)) {
            "당류 기준은 100그램당 0~100그램으로 입력해 주세요."
        }
        require(explanationLength in setOf("short", "standard")) { "설명 길이를 다시 선택해 주세요." }
        return copy(allergens = allergens.distinct(), avoidIngredients = avoid.distinct())
    }

    fun toAnalysisJson(): JSONObject = validate().let { value ->
        JSONObject()
            .put("allergens", JSONArray(value.allergens))
            .put("avoid_ingredients", JSONArray(value.avoidIngredients))
            .put("sugar_limit_g_per_100g", value.sugarLimit ?: JSONObject.NULL)
            .put("explanation_length", value.explanationLength)
    }

    fun toSavedJson(): JSONObject = toAnalysisJson()
        .put("auto_voice", autoVoice)
        .put("profile_configured", configured)

    companion object {
        fun fromJson(value: JSONObject): Preferences = Preferences(
            allergens = value.optJSONArray("allergens").strings(),
            avoidIngredients = value.optJSONArray("avoid_ingredients").strings(),
            sugarLimit = if (value.has("sugar_limit_g_per_100g") && !value.isNull("sugar_limit_g_per_100g"))
                value.getDouble("sugar_limit_g_per_100g") else null,
            explanationLength = value.optString("explanation_length", "short"),
            autoVoice = value.optBoolean("auto_voice", true),
            configured = value.optBoolean("profile_configured", false)
        ).validate()
    }
}

data class Account(
    val id: String,
    val username: String,
    val displayName: String,
    val role: String,
    val preferences: Preferences
) {
    companion object {
        fun fromJson(value: JSONObject): Account {
            val id = value.getString("id")
            val username = value.getString("username")
            val displayName = value.getString("display_name")
            require(id.isNotBlank() && username.isNotBlank() && displayName.isNotBlank()) { "회원 정보를 확인하지 못했어요." }
            return Account(
                id, username, displayName,
                if (value.optString("role") == "admin") "admin" else "user",
                Preferences.fromJson(value.getJSONObject("preferences"))
            )
        }
    }
}

data class AllergenResult(val allergen: String, val decision: String) {
    val label: String get() = when (decision) {
        "CONTAINS" -> "함유 표시 확인"
        "MAY_CONTAIN" -> "혼입 가능성 표시"
        "NOT_DECLARED_IN_READ_LABEL" -> "읽은 표시에서 확인되지 않음"
        else -> "정보 부족"
    }
}

data class ProductCandidate(
    val id: String,
    val name: String,
    val quantity: String,
    val manufacturer: String,
    val reason: String,
    val variantUnconfirmed: Boolean = false
)

enum class VlmStatus { LIVE, CACHED, STORED_REPLAY, NOT_USED, UNAVAILABLE }

enum class VlmRole(val key:String,val label:String,val detail:String) {
    LABEL_EXTRACTION("label_extraction","표시 내용 구조화","사진의 표시 내용을 구조화했어요."),
    LABEL_REGION_SELECTION("label_region_selection","읽을 표시 영역 선택","사진에서 다시 읽을 표시 영역을 골랐어요."),
    FRONT_CANDIDATE_SUPPORT("front_candidate_support","앞면 상품 후보 보완","사진의 앞면 관찰로 상품 후보를 보완했어요.")
}

data class VlmProcessing(
    val status:VlmStatus,
    val models:List<String>,
    val roles:List<VlmRole>,
    val ocrVerified:Boolean,
    val unavailableRoles:List<VlmRole>
) {
    val hasSuccessfulRoles:Boolean get() = status in setOf(VlmStatus.LIVE,VlmStatus.CACHED,VlmStatus.STORED_REPLAY) && roles.isNotEmpty()
    val title:String get() = when(status) {
        VlmStatus.LIVE -> "VLM 사진 분석"
        VlmStatus.CACHED -> "VLM 저장 응답"
        VlmStatus.STORED_REPLAY -> if(hasSuccessfulRoles)"VLM 과거 분석 재생" else "저장된 DB·OCR 분석"
        VlmStatus.NOT_USED -> "DB·OCR 조회"
        VlmStatus.UNAVAILABLE -> "VLM 처리 미완료"
    }
    val modelLabel:String get() = models.joinToString(" · ").ifBlank{"모델명 미확인"}
    val detailLines:List<String> get() = buildList {
        add(when(status) {
            VlmStatus.LIVE -> "이번 사진에서 VLM이 수행한 단계예요."
            VlmStatus.CACHED -> "이 사진의 저장된 VLM 응답을 사용했어요. 새 모델 호출은 없어요."
            VlmStatus.STORED_REPLAY -> if(hasSuccessfulRoles)"과거 사진의 저장된 VLM 처리 기록을 재생해요. 이번 모델 호출은 없어요." else "저장된 DB·OCR 결과를 재생해요. 새 모델 호출은 없어요."
            VlmStatus.NOT_USED -> "상품 DB·OCR 조회 결과를 사용했어요."
            VlmStatus.UNAVAILABLE -> "VLM 처리를 완료하지 못했어요."
        })
        if(hasSuccessfulRoles) {
            add("모델: $modelLabel")
            roles.forEach { add(it.detail) }
            add("성분 판정에는 확인된 문구와 출처를 반영해요.")
        }
        if(ocrVerified)add("OCR로 읽힌 근거 대조")
        if(unavailableRoles.isNotEmpty())add("완료하지 못한 단계: "+unavailableRoles.joinToString(" · "){it.label})
    }

    companion object {
        fun fromJson(value:JSONObject):VlmProcessing? {
            val status=when(value.optString("status")) {
                "live"->VlmStatus.LIVE;"cached"->VlmStatus.CACHED;"stored_replay"->VlmStatus.STORED_REPLAY
                "not_used"->VlmStatus.NOT_USED;"unavailable"->VlmStatus.UNAVAILABLE;else->return null
            }
            fun strings(key:String):List<String> = value.optJSONArray(key)?.let { array->
                (0 until array.length()).mapNotNull{array.opt(it) as? String}
            } ?: emptyList()
            fun roles(key:String):List<VlmRole> = strings(key).mapNotNull { name->VlmRole.entries.find{it.key==name} }.distinct()
            val successful=if(status in setOf(VlmStatus.NOT_USED,VlmStatus.UNAVAILABLE))emptyList() else roles("roles")
            if(status in setOf(VlmStatus.LIVE,VlmStatus.CACHED) && successful.isEmpty())return null
            val models=strings("models").map{it.trim()}.filter{it.isNotBlank()}.distinct().ifEmpty {
                listOfNotNull((value.opt("model") as? String)?.trim()?.takeIf{it.isNotBlank()})
            }
            return VlmProcessing(status,if(successful.isEmpty())emptyList() else models,successful,
                value.optBoolean("ocr_verified"),roles("unavailable_roles"))
        }
    }
}

class AnalysisResult(val raw: JSONObject) {
    val speech: String get() = raw.optString("speech", "")
    val analysisId: String get() = raw.optString("analysis_id", "")
    val vlmProcessing:VlmProcessing? get() = raw.optJSONObject("vlm_processing")?.let(VlmProcessing::fromJson)
    val canRefineFront: Boolean get() = raw.optBoolean("front_scan_deferred") &&
        raw.optString("source_mode")=="capture_request" && candidates.isNotEmpty() &&
        !raw.optBoolean("replay_mode") && !raw.optBoolean("fixture_replay") &&
        raw.optString("identity_confirmation").isBlank() &&
        raw.optJSONObject("catalog_lookup")?.optString("status")!="matched"
    val needsAdditionalImage: Boolean get() = raw.optBoolean("needs_additional_image", true)
    val frontCaptureRequested: Boolean get() {
        if (!needsAdditionalImage) return false
        val region = raw.nullableString("requested_region").orEmpty()
        if (region.contains("앞면")) return true
        if (listOf("원재료", "알레르기", "영양").any { region.contains(it) }) return false
        val frontStatuses = setOf("recognition_failed", "identity_incomplete", "identity_conflict")
        val lookup = raw.optJSONObject("catalog_lookup")
        return raw.optString("source_mode") == "capture_request" &&
            (raw.optString("identification_status") in frontStatuses ||
                lookup?.optString("resolution") in frontStatuses || lookup?.optString("status") in frontStatuses)
    }
    val nextCaptureInstruction: String get() = raw.nullableString("next_capture_instruction")?.takeIf { it.isNotBlank() }
        ?: if (frontCaptureRequested) "상품 앞면의 제품명과 맛, 용량이 함께 보이도록 잡고 잠시 고정해 주세요."
        else "원재료와 알레르기 표시를 가까이 촬영해 주세요."
    val productName: String? get() = raw.nullableString("product_name")
    val allergenResults: List<AllergenResult> get() {
        val values = raw.optJSONArray("allergen_results") ?: return emptyList()
        return (0 until values.length()).mapNotNull { index ->
            val item = values.optJSONObject(index) ?: return@mapNotNull null
            val name = item.optString("allergen", "")
            if (name.isBlank()) return@mapNotNull null
            val decision = item.optString("decision", "UNKNOWN")
            AllergenResult(name, if (decision in ALLERGEN_DECISIONS) decision else "UNKNOWN")
        }
    }
    val candidates: List<ProductCandidate> get() {
        val values = raw.optJSONArray("front_candidates") ?: return emptyList()
        return (0 until values.length()).mapNotNull { index ->
            val item = values.optJSONObject(index) ?: return@mapNotNull null
            val id = item.optString("id", "")
            val name = item.optString("name", "")
            if (id.isBlank() || name.isBlank()) return@mapNotNull null
            ProductCandidate(id, name, item.optString("quantity", ""), item.optString("manufacturer", ""),
                item.optString("reason", ""), item.optBoolean("variant_unconfirmed", false))
        }
    }
}

private val ALLERGEN_DECISIONS = setOf("CONTAINS", "MAY_CONTAIN", "UNKNOWN", "NOT_DECLARED_IN_READ_LABEL")
private fun JSONArray?.strings(): List<String> = if (this == null) emptyList()
    else (0 until length()).map { getString(it) }
private fun JSONObject.nullableString(key: String): String? = if (isNull(key)) null
    else optString(key, "").takeIf { it.isNotBlank() }
