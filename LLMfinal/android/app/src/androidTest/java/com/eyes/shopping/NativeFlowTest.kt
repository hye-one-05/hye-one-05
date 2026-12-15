package com.eyes.shopping

import android.Manifest
import androidx.compose.ui.test.assertHasClickAction
import androidx.compose.ui.test.assertIsDisplayed
import androidx.compose.ui.test.assertIsEnabled
import androidx.compose.ui.test.assertIsNotEnabled
import androidx.compose.ui.test.assertIsSelected
import androidx.compose.ui.test.hasAnyAncestor
import androidx.compose.ui.test.hasScrollAction
import androidx.compose.ui.test.hasText
import androidx.compose.ui.test.junit4.createAndroidComposeRule
import androidx.compose.ui.test.onAllNodesWithText
import androidx.compose.ui.test.onNodeWithText
import androidx.compose.ui.test.performClick
import androidx.compose.ui.test.performScrollTo
import androidx.compose.ui.test.performTextReplacement
import androidx.core.content.ContextCompat
import androidx.lifecycle.ViewModelProvider
import androidx.test.platform.app.InstrumentationRegistry
import java.net.HttpURLConnection
import java.net.URL
import org.json.JSONObject
import org.junit.Assert.*
import org.junit.Before
import org.junit.Rule
import org.junit.Test
import org.junit.rules.ExternalResource

/** Uses the local stored-response fixture only; no camera, microphone or AI call. */
class NativeFlowTest {
    @get:Rule(order = 0)
    val displayReset = object : ExternalResource() {
        override fun before() {
            InstrumentationRegistry.getInstrumentation().targetContext
                .getSharedPreferences("display_settings", android.content.Context.MODE_PRIVATE)
                .edit().clear().commit()
        }
    }

    @get:Rule(order = 1)
    val ui = createAndroidComposeRule<MainActivity>()

    private val vm get() = ViewModelProvider(ui.activity)[EyesViewModel::class.java]

    @Before fun requireIsolatedFixture() {
        ui.waitUntil(20_000) { vm.state.connected == true }
        val connection = URL("${validateBaseUrl(vm.state.serverUrl)}/api/health").openConnection() as HttpURLConnection
        try {
            connection.instanceFollowRedirects = false
            connection.connectTimeout = 5000
            connection.readTimeout = 5000
            assertEquals("This test requires the isolated fixture", 200, connection.responseCode)
            assertEquals("This test must not invoke a real analysis", "replay-only", connection.getHeaderField("X-Eyes-Test-Fixture"))
            val health = JSONObject(connection.inputStream.use { it.readBytes().toString(Charsets.UTF_8) })
            assertTrue(health.getBoolean("offline_demo"))
            assertFalse(health.getBoolean("external_ai_enabled"))
        } finally { connection.disconnect() }
    }

    @Test fun guestProfileStoredLabelAndProfileRephraseAreConnected() {
        enterGuest()
        listOf("우유", "대두", "밀").forEach { click(it) }
        click("완료하고 촬영하기")
        openSample("테스트 · 원재료 표시 사진")
        waitForResult()
        ui.onNodeWithText("안드로이드 시험 과자").assertIsDisplayed()
        ui.runOnIdle {
            assertEquals(setOf("우유", "대두", "밀"), vm.state.result!!.allergenResults.map { it.allergen }.toSet())
            assertTrue(vm.state.result!!.allergenResults.all { it.decision == "CONTAINS" })
        }
        click("안내 듣기")
        click("음성 중지")
        click("프로필 변경")
        click("우유")
        click("땅콩")
        click("완료하고 촬영하기")
        waitForResult()
        ui.runOnIdle {
            val byName = vm.state.result!!.allergenResults.associate { it.allergen to it.decision }
            assertFalse(byName.containsKey("우유"))
            assertEquals("MAY_CONTAIN", byName["땅콩"])
            assertEquals("CONTAINS", byName["대두"])
            assertNull(vm.state.account)
        }
    }

    @Test fun uncertainCandidateRequiresExplicitUserChoice() {
        enterGuest()
        click("완료하고 촬영하기")
        openSample("테스트 · 후보 선택")
        waitForResult()
        val selected = ui.runOnIdle {
            val choices = vm.state.result!!.candidates
            assertTrue("Fixture must require explicit confirmation", choices.isNotEmpty())
            choices.first()
        }
        ui.onNodeWithText("사진과 맞는 상품을 선택해 주세요").assertIsDisplayed()
        click("${selected.name} 선택")
        ui.waitUntil(20_000) {
            vm.state.screen == Screen.RESULT && !vm.state.busy && vm.state.result?.candidates?.isEmpty() == true
        }
        ui.runOnIdle { assertEquals(selected.name, vm.state.result!!.productName) }
    }

    @Test fun missingDatabaseInformationOffersLabelCapture() {
        enterGuest()
        click("땅콩")
        click("완료하고 촬영하기")
        openSample("테스트 · DB 없음 및 추가 촬영")
        waitForResult()
        ui.runOnIdle { assertTrue(vm.state.result!!.needsAdditionalImage) }
        click("표시정보 추가 촬영")
        waitForText("표시정보 추가 촬영")
        ui.runOnIdle { assertEquals(Screen.CAMERA, vm.state.screen); assertTrue(vm.state.additional) }
        ui.onNodeWithText("사진 선택").performScrollTo().assertIsDisplayed().assertHasClickAction()
    }

    @Test fun voiceProfileCanBeEditedAndAppliedWithoutStartingMicrophone() {
        enterGuest()
        val permissionBefore = ContextCompat.checkSelfPermission(ui.activity, Manifest.permission.RECORD_AUDIO)
        click("알레르기 말로 입력")
        waitForText("알레르기 추가 말로 입력")
        ui.onNodeWithText("말하기 중지").assertIsNotEnabled()
        ui.onNodeWithText("확인하고 적용").assertIsNotEnabled()
        ui.onNodeWithText("인식한 내용 또는 직접 입력").performTextReplacement("땅콩과 대두")
        ui.onNodeWithText("확인하고 적용").assertIsNotEnabled()
        click("변경 내용 확인")
        ui.onNodeWithText("확인하고 적용").assertIsEnabled()
        ui.onNodeWithText("인식한 내용 또는 직접 입력").performTextReplacement("땅콩과 대두 그리고 밀")
        ui.onNodeWithText("확인하고 적용").assertIsNotEnabled()
        click("변경 내용 확인")
        click("확인하고 적용")
        listOf("땅콩", "대두", "밀").forEach { ui.onNodeWithText(it).performScrollTo().assertIsSelected() }
        assertEquals(permissionBefore, ContextCompat.checkSelfPermission(ui.activity, Manifest.permission.RECORD_AUDIO))
        click("완료하고 촬영하기")
        ui.runOnIdle { assertEquals(setOf("땅콩", "대두", "밀"), vm.state.preferences.allergens.toSet()) }
    }

    @Test fun highContrastAndDoubleTextKeepControlsReachableAndGuestDataInRam() {
        enterGuest()
        click("땅콩")
        click("완료하고 촬영하기")
        click("설정")
        click("고대비")
        click("큰 글씨 200%")
        ui.runOnIdle { assertTrue(vm.state.highContrast); assertTrue(vm.state.largeText) }
        val back = ui.onNodeWithText("돌아가기").performScrollTo().assertIsDisplayed().assertHasClickAction()
        val height = back.fetchSemanticsNode().boundsInRoot.height
        val density = ui.activity.resources.displayMetrics.density
        assertTrue("Touch target must remain at least 48dp", height / density >= 48f)
        back.performClick()
        ui.onNodeWithText("사진 선택").performScrollTo().assertIsDisplayed().assertHasClickAction()
        val stored = ui.activity.getSharedPreferences("display_settings", android.content.Context.MODE_PRIVATE).all
        assertTrue(stored.keys.all { it in setOf("server", "voice", "contrast", "large") })
        assertFalse(stored.values.any { it.toString().contains("땅콩") })
        click("설정")
        click("게스트 이용 끝내기")
        ui.waitUntil(10_000) { vm.state.screen == Screen.ENTRY && !vm.state.active }
        ui.runOnIdle {
            assertTrue(vm.state.preferences.allergens.isEmpty())
            assertNull(vm.state.result)
            assertNull(vm.state.photo)
        }
    }

    private fun enterGuest() {
        ui.waitUntil(20_000) { vm.state.connected == true }
        click("화면 중심")
        click("로그인 없이 이용")
        ui.waitUntil(10_000) { vm.state.screen == Screen.PROFILE }
    }

    private fun openSample(label: String) {
        ui.waitUntil(10_000) { vm.state.screen == Screen.CAMERA }
        click("저장 예시 체험")
        click(label)
    }

    private fun waitForResult() {
        ui.waitUntil(30_000) { vm.state.screen == Screen.RESULT && vm.state.result != null && !vm.state.busy }
    }

    private fun waitForText(label: String) {
        ui.waitUntil(10_000) { ui.onAllNodesWithText(label).fetchSemanticsNodes().isNotEmpty() }
    }

    private fun click(label: String) {
        waitForText(label)
        val node = ui.onNodeWithText(label)
        if (ui.onAllNodes(hasText(label) and hasAnyAncestor(hasScrollAction())).fetchSemanticsNodes().isNotEmpty()) {
            node.performScrollTo()
        }
        node.assertIsEnabled().performClick()
    }
}
