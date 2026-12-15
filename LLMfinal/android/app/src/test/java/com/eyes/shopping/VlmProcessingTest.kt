package com.eyes.shopping

import org.json.JSONArray
import org.json.JSONObject
import org.junit.Assert.*
import org.junit.Test

class VlmProcessingTest {
    @Test fun absentOrMalformedMetadataNeverInfersVlmFromLegacyModelOrSource() {
        val raw=JSONObject().put("model","gemini-3.1-flash-lite").put("source_mode","label")
            .put("speech","우유 함유 표시를 확인했어요.")
        assertNull(AnalysisResult(raw).vlmProcessing)
        listOf(JSONObject(),JSONObject().put("status","unknown"),
            JSONObject().put("status","live").put("roles",JSONArray().put("unknown_role"))).forEach {
            raw.put("vlm_processing",it)
            assertNull(AnalysisResult(raw).vlmProcessing)
        }
        assertEquals("우유 함유 표시를 확인했어요.",AnalysisResult(raw).speech)
    }

    @Test fun livePhotoRolesAndExplicitModelRemainSeparateFromFoodClaims() {
        val result=info("live",listOf("label_extraction","label_region_selection"))
        assertTrue(result.hasSuccessfulRoles)
        assertEquals("VLM 사진 분석",result.title)
        assertEquals("gemini-3.1-flash-lite",result.modelLabel)
        assertEquals(listOf(VlmRole.LABEL_EXTRACTION,VlmRole.LABEL_REGION_SELECTION),result.roles)
        assertTrue(result.detailLines.contains("사진에서 다시 읽을 표시 영역을 골랐어요."))
        assertFalse(result.detailLines.contains("OCR로 읽힌 근거 대조"))
    }

    @Test fun cachedAndHistoricalRolesCannotBePresentedAsCurrentModelCalls() {
        val cached=info("cached",listOf("front_candidate_support"))
        assertEquals("VLM 저장 응답",cached.title)
        assertTrue(cached.detailLines.any{it.contains("새 모델 호출은 없어요")})
        val replay=info("stored_replay",listOf("label_extraction"))
        assertEquals("VLM 과거 분석 재생",replay.title)
        assertTrue(replay.detailLines.any{it.contains("과거 사진") && it.contains("이번 모델 호출은 없어요")})
    }

    @Test fun storedCatalogOnlyResultDoesNotAcquireVlmFromAnExplicitModelAlone() {
        val result=info("stored_replay",emptyList())
        assertFalse(result.hasSuccessfulRoles)
        assertEquals("저장된 DB·OCR 분석",result.title)
        assertTrue(result.models.isEmpty())
        assertFalse(result.detailLines.any{it.contains("gemini") || it.contains("VLM")})
    }

    @Test fun notUsedAndUnavailableRemainNeutralAndRetainFailedRoles() {
        val unused=info("not_used",listOf("label_extraction"))
        assertFalse(unused.hasSuccessfulRoles)
        assertEquals("DB·OCR 조회",unused.title)
        assertTrue(unused.models.isEmpty())
        val failed=VlmProcessing.fromJson(payload("unavailable",emptyList())
            .put("unavailable_roles",JSONArray().put("label_extraction")))!!
        assertFalse(failed.hasSuccessfulRoles)
        assertEquals("VLM 처리 미완료",failed.title)
        assertTrue(failed.detailLines.contains("완료하지 못한 단계: 표시 내용 구조화"))
    }

    @Test fun partialRoleFailureDoesNotEraseSuccessfulStageOrImplyEveryFieldIsVerified() {
        val result=VlmProcessing.fromJson(payload("live",listOf("label_extraction"))
            .put("ocr_verified",true).put("unavailable_roles",JSONArray().put("label_region_selection")))!!
        assertTrue(result.hasSuccessfulRoles)
        assertEquals(listOf(VlmRole.LABEL_EXTRACTION),result.roles)
        assertTrue(result.detailLines.contains("OCR로 읽힌 근거 대조"))
        assertTrue(result.detailLines.contains("완료하지 못한 단계: 읽을 표시 영역 선택"))
        assertFalse(result.detailLines.any{it.contains("모두 검증") || it.contains("안전")})
    }

    @Test fun multipleExplicitModelsUseArrayAndInvalidValuesAreIgnored() {
        val result=VlmProcessing.fromJson(payload("cached",listOf("label_extraction"))
            .put("model",JSONObject.NULL).put("models",JSONArray().put("gemini-a").put("gemini-b").put("gemini-a").put(42).put(JSONObject.NULL)))!!
        assertEquals(listOf("gemini-a","gemini-b"),result.models)
        assertEquals("gemini-a · gemini-b",result.modelLabel)
    }

    @Test fun explicitSuccessfulRoleWithMissingModelNeverFallsBackToRawModel() {
        val raw=JSONObject().put("model","invented-legacy-default")
            .put("vlm_processing",payload("live",listOf("label_extraction")).put("model",JSONObject.NULL))
        val result=AnalysisResult(raw).vlmProcessing!!
        assertEquals("모델명 미확인",result.modelLabel)
        assertFalse(result.modelLabel.contains("invented"))
    }

    private fun info(status:String,roles:List<String>)=VlmProcessing.fromJson(payload(status,roles))!!
    private fun payload(status:String,roles:List<String>)=JSONObject().put("status",status)
        .put("model","gemini-3.1-flash-lite").put("roles",JSONArray(roles))
        .put("ocr_verified",false).put("unavailable_roles",JSONArray())
}
