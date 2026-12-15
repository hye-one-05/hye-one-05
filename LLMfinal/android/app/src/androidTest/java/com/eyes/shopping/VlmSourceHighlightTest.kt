package com.eyes.shopping

import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.width
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.lightColorScheme
import androidx.compose.runtime.CompositionLocalProvider
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.platform.LocalDensity
import androidx.compose.ui.test.assertIsDisplayed
import androidx.compose.ui.test.junit4.createComposeRule
import androidx.compose.ui.test.onNodeWithText
import androidx.compose.ui.unit.Density
import androidx.compose.ui.unit.dp
import org.junit.Rule
import org.junit.Test

/** Pure result notice rendering: no activity session, camera, speech or API request. */
class VlmSourceHighlightTest {
    @get:Rule val ui=createComposeRule()

    @Test fun sourceStatusStaysReadableWithoutRepeatingTechnicalDetailsAtDoubleText() {
        val info=VlmProcessing(VlmStatus.LIVE,listOf("gemini-3.1-flash-lite"),
            listOf(VlmRole.LABEL_EXTRACTION,VlmRole.LABEL_REGION_SELECTION),true,emptyList())
        show(info,doubleText=true)
        ui.onNodeWithText("VLM 사진 분석",useUnmergedTree=true).assertIsDisplayed()
        ui.onNodeWithText("gemini-3.1-flash-lite",useUnmergedTree=true).assertDoesNotExist()
        ui.onNodeWithText("표시 내용 구조화 · 읽을 표시 영역 선택",useUnmergedTree=true).assertDoesNotExist()
    }

    @Test fun cachedNoticeExposesSavedResponseStatus() {
        show(VlmProcessing(VlmStatus.CACHED,listOf("gemini-3.1-flash-lite"),listOf(VlmRole.FRONT_CANDIDATE_SUPPORT),false,emptyList()))
        ui.onNodeWithText("VLM 저장 응답",useUnmergedTree=true).assertIsDisplayed()
        ui.onNodeWithText("VLM 사진 분석",useUnmergedTree=true).assertDoesNotExist()
    }

    @Test fun historicalVlmNoticeCannotBePresentedAsCurrentPhotoAnalysis() {
        show(VlmProcessing(VlmStatus.STORED_REPLAY,listOf("gemini-3.1-flash-lite"),listOf(VlmRole.LABEL_EXTRACTION),true,emptyList()))
        ui.onNodeWithText("VLM 과거 분석 재생",useUnmergedTree=true).assertIsDisplayed()
        ui.onNodeWithText("VLM 사진 분석",useUnmergedTree=true).assertDoesNotExist()
    }

    @Test fun catalogReplayUsesNeutralSourceTextWithoutVlmModel() {
        show(VlmProcessing(VlmStatus.STORED_REPLAY,emptyList(),emptyList(),false,emptyList()))
        ui.onNodeWithText("저장된 DB·OCR 분석").assertIsDisplayed()
        ui.onNodeWithText("VLM 과거 분석 재생").assertDoesNotExist()
        ui.onNodeWithText("gemini-3.1-flash-lite").assertDoesNotExist()
    }

    @Test fun absentMetadataAddsNoVlmSourceClaim() {
        show(null)
        ui.onNodeWithText("VLM 사진 분석").assertDoesNotExist()
        ui.onNodeWithText("DB·OCR 조회").assertDoesNotExist()
    }

    private fun show(info:VlmProcessing?,doubleText:Boolean=false) {
        ui.setContent {
            val density=LocalDensity.current
            CompositionLocalProvider(LocalDensity provides Density(density.density,if(doubleText)2f else 1f)) {
                MaterialTheme(colorScheme=lightColorScheme(primaryContainer=Color(0xFFFFD000),onPrimaryContainer=Color(0xFF191919))) {
                    Box(Modifier.width(320.dp)) { ScrollPage { VlmSourceHighlight(info) } }
                }
            }
        }
    }
}
