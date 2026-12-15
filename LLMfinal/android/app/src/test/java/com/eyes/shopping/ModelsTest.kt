package com.eyes.shopping

import org.json.JSONArray
import org.json.JSONObject
import org.junit.Assert.*
import org.junit.Test

class ModelsTest {
    @Test fun analysisProfileUsesOnlyServerAnalysisFields() {
        val preferences = Preferences(listOf("우유"), listOf(" 카페인 "), 8.5, "standard", false, true)
        val analysis = preferences.toAnalysisJson()
        assertEquals(setOf("allergens", "avoid_ingredients", "sugar_limit_g_per_100g", "explanation_length"),
            analysis.keys().asSequence().toSet())
        assertEquals("카페인", analysis.getJSONArray("avoid_ingredients").getString(0))
        assertEquals(8.5, analysis.getDouble("sugar_limit_g_per_100g"), 0.0)
        val saved = preferences.toSavedJson()
        assertEquals(6, saved.length())
        assertFalse(saved.getBoolean("auto_voice"))
        assertTrue(saved.getBoolean("profile_configured"))
        assertEquals(preferences.copy(avoidIngredients = listOf("카페인")), Preferences.fromJson(saved))
        assertTrue(Preferences().toAnalysisJson().isNull("sugar_limit_g_per_100g"))
    }

    @Test fun invalidProfileCannotBeSubmitted() {
        listOf(
            Preferences(allergens = listOf("알 수 없는 성분")),
            Preferences(allergens = DEFAULT_ALLERGENS.take(11)),
            Preferences(avoidIngredients = List(6) { "성분$it" }),
            Preferences(avoidIngredients = listOf(" ")),
            Preferences(avoidIngredients = listOf("가".repeat(41))),
            Preferences(sugarLimit = Double.NaN),
            Preferences(sugarLimit = Double.POSITIVE_INFINITY),
            Preferences(sugarLimit = -0.1),
            Preferences(sugarLimit = 100.1),
            Preferences(explanationLength = "unsupported")
        ).forEach { invalid -> assertThrows(IllegalArgumentException::class.java) { invalid.toAnalysisJson() } }
        assertEquals(listOf("우유"), Preferences(allergens = listOf("우유", "우유")).validate().allergens)
        assertEquals(listOf("카페인"), Preferences(avoidIngredients = listOf("카페인", " 카페인 ")).validate().avoidIngredients)
    }

    @Test fun missingInformationIsNeverTurnedIntoSafeResult() {
        val result = AnalysisResult(JSONObject().put("product_name", JSONObject.NULL)
            .put("allergen_results", JSONArray().put(JSONObject().put("allergen", "땅콩").put("decision", "SAFE")))
            .put("front_candidates", JSONArray().put(JSONObject().put("id", "product-1").put("name", "후보 상품")
                .put("variant_unconfirmed", true)).put(JSONObject().put("name", "ID 없는 항목"))))
        assertNull(result.productName)
        assertTrue(result.needsAdditionalImage)
        assertEquals("UNKNOWN", result.allergenResults.single().decision)
        assertEquals("정보 부족", result.allergenResults.single().label)
        assertEquals(1, result.candidates.size)
        assertTrue(result.candidates.single().variantUnconfirmed)
    }

    @Test fun accountKeepsOnlyExplicitAdminRole() {
        val value = JSONObject().put("id", "member-1").put("username", "tester").put("display_name", "테스터")
            .put("preferences", Preferences(configured = true).toSavedJson()).put("role", "owner")
        assertEquals("user", Account.fromJson(value).role)
        assertTrue(Account.fromJson(value).preferences.configured)
        value.put("role", "admin")
        assertEquals("admin", Account.fromJson(value).role)
    }

    @Test fun onlyExplicitlyDeferredUnconfirmedFrontCandidatesCanBeRefined() {
        fun candidate()=JSONObject().put("source_mode","capture_request").put("front_scan_deferred",true)
            .put("front_candidates",JSONArray().put(JSONObject().put("id","candidate-1").put("name","후보")))
        assertTrue(AnalysisResult(candidate()).canRefineFront)
        listOf(
            candidate().put("front_scan_deferred",false),
            candidate().put("source_mode","stored_replay"),
            candidate().put("source_mode","catalog"),
            candidate().put("replay_mode",true),
            candidate().put("fixture_replay",true),
            candidate().put("identity_confirmation","user_confirmed_front_candidate"),
            candidate().put("catalog_lookup",JSONObject().put("status","matched")),
            candidate().put("front_candidates",JSONArray())
        ).forEach { raw->assertFalse(raw.toString(),AnalysisResult(raw).canRefineFront) }
        val missing=candidate().apply { remove("front_scan_deferred") }
        assertFalse(AnalysisResult(missing).canRefineFront)
    }

    @Test fun failedIdentityRequestsFrontWithoutChangingAnalysisOrCandidates() {
        listOf("recognition_failed", "identity_incomplete").forEach { status ->
            val raw = JSONObject().put("analysis_id", "previous-1").put("source_mode", "capture_request")
                .put("identification_status", status).put("needs_additional_image", true)
                .put("requested_region", "앞면의 제품명·맛·용량").put("narration_version", "service-v8")
                .put("allergen_results", JSONArray().put(JSONObject().put("allergen", "우유").put("decision", "UNKNOWN")))
                .put("front_candidates", JSONArray().put(JSONObject().put("id", "candidate-1").put("name", "확인할 후보")))
            val before = raw.toString()
            val result = AnalysisResult(raw)
            val state = EyesState(additional = true, result = result)
            assertTrue(result.frontCaptureRequested)
            assertTrue(result.nextCaptureInstruction.contains("앞면"))
            assertTrue(state.additional)
            assertFalse(state.checkingAdditionalLabel)
            assertEquals("previous-1", state.result!!.analysisId)
            assertEquals("UNKNOWN", result.allergenResults.single().decision)
            assertEquals("candidate-1", result.candidates.single().id)
            assertEquals(before, raw.toString())
        }
    }

    @Test fun explicitLabelRequestKeepsLabelFramingAndServerInstruction() {
        listOf("뒷면의 원재료·알레르기 표시", "영양성분표의 당류와 기준량").forEach { region ->
            val result = AnalysisResult(JSONObject().put("source_mode", "capture_request")
                .put("identification_status", "identity_incomplete").put("needs_additional_image", true)
                .put("requested_region", region).put("next_capture_instruction", "$region 부분을 비춰 주세요."))
            assertFalse(result.frontCaptureRequested)
            assertEquals("$region 부분을 비춰 주세요.", result.nextCaptureInstruction)
            assertTrue(EyesState(additional = true, result = result).checkingAdditionalLabel)
        }
    }

    @Test fun missingRegionUsesOnlyExplicitCaptureRequestIdentityStatus() {
        val result = AnalysisResult(JSONObject().put("source_mode", "capture_request")
            .put("catalog_lookup", JSONObject().put("resolution", "recognition_failed"))
            .put("needs_additional_image", true))
        assertTrue(result.frontCaptureRequested)
        assertFalse(EyesState(additional = false, result = result).checkingAdditionalLabel)
        result.raw.put("catalog_lookup", JSONObject().put("status", "identity_incomplete"))
        assertTrue(result.frontCaptureRequested)
        result.raw.put("source_mode", "label")
        assertFalse(result.frontCaptureRequested)
        assertTrue(EyesState(additional = true, result = result).checkingAdditionalLabel)
        result.raw.put("source_mode", "capture_request").put("needs_additional_image", false)
            .put("requested_region", "앞면의 제품명·맛·용량")
        assertFalse(result.frontCaptureRequested)
    }

    @Test fun onlyHttpsOrLiteralLocalHttpAddressesAreAccepted() {
        listOf("http://localhost:8796", "http://127.0.0.1:8796/", "http://10.0.2.2:8796", "http://192.168.1.5",
            "http://172.16.0.1", "http://172.31.255.255", "https://example.com:443").forEach { validateBaseUrl(it) }
        assertEquals("https://example.com:443", validateBaseUrl(" HTTPS://EXAMPLE.COM:443/ "))
        listOf("http://example.com", "http://192.168.01.1", "http://172.32.0.1", "http://8.8.8.8", "http://127.1",
            "http://localhost.attacker.test", "http://[::1]", "ftp://localhost", "https://user:pass@example.com",
            "https://example.com/api", "https://example.com?key=secret", "https://example.com#fragment",
            "https://example.com:0", "https://example.com:65536", "https://example.com./path").forEach {
            address -> assertThrows(address, IllegalArgumentException::class.java) { validateBaseUrl(address) }
        }
    }
}
