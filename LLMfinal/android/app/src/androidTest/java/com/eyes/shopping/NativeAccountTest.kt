package com.eyes.shopping

import android.content.Context
import androidx.compose.ui.test.assertIsEnabled
import androidx.compose.ui.test.assertIsSelected
import androidx.compose.ui.test.hasAnyAncestor
import androidx.compose.ui.test.hasClickAction
import androidx.compose.ui.test.hasScrollAction
import androidx.compose.ui.test.hasText
import androidx.compose.ui.test.junit4.createAndroidComposeRule
import androidx.compose.ui.test.onNodeWithText
import androidx.compose.ui.test.performClick
import androidx.compose.ui.test.performScrollTo
import androidx.compose.ui.test.performTextReplacement
import androidx.lifecycle.ViewModelProvider
import androidx.test.platform.app.InstrumentationRegistry
import java.net.HttpURLConnection
import java.net.URL
import java.util.UUID
import org.json.JSONObject
import org.junit.Assert.*
import org.junit.Before
import org.junit.Rule
import org.junit.Test
import org.junit.rules.ExternalResource

/** Fixture accounts only. Real-service connections fail before account changes. */
class NativeAccountTest {
    @get:Rule(order = 0)
    val displayReset = object : ExternalResource() {
        override fun before() {
            InstrumentationRegistry.getInstrumentation().targetContext
                .getSharedPreferences("display_settings", Context.MODE_PRIVATE).edit().clear().commit()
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
            assertEquals("This test must not alter real accounts", "replay-only", connection.getHeaderField("X-Eyes-Test-Fixture"))
            val health = JSONObject(connection.inputStream.use { it.readBytes().toString(Charsets.UTF_8) })
            assertTrue(health.getBoolean("offline_demo"))
            assertFalse(health.getBoolean("external_ai_enabled"))
        } finally { connection.disconnect() }
        click("화면 중심")
    }

    @Test fun registrationSavedProfileAndLoginRestoration() {
        // Both values exist only in this test's memory and in the fixture's temporary SQLite database.
        val username = "android_" + UUID.randomUUID().toString().replace("-", "").take(12)
        val password = UUID.randomUUID().toString() + "!"
        click("회원가입")
        waitForScreen(Screen.REGISTER)
        enter("이름", "앱 검사 회원")
        enter("아이디", username)
        enter("비밀번호", password)
        click("회원가입")
        waitForScreen(Screen.PROFILE)
        listOf("우유", "땅콩").forEach { click(it) }
        click("기피 성분")
        enter("추가할 성분", "카페인")
        click("성분 추가")
        click("선호도")
        click("당류 기준 사용")
        enter("100g당 당류 기준(g)", "8.5")
        click("완료하고 촬영하기")
        waitForScreen(Screen.CAMERA)
        ui.runOnIdle {
            assertEquals(setOf("우유", "땅콩"), vm.state.account!!.preferences.allergens.toSet())
            assertEquals(listOf("카페인"), vm.state.account!!.preferences.avoidIngredients)
            assertEquals(8.5, vm.state.account!!.preferences.sugarLimit!!, 0.0)
            assertTrue(vm.state.account!!.preferences.configured)
        }
        logout()
        login(username, password)
        waitForScreen(Screen.CAMERA)
        ui.runOnIdle {
            assertEquals(username, vm.state.account!!.username)
            assertEquals("앱 검사 회원", vm.state.displayName)
            assertEquals(setOf("우유", "땅콩"), vm.state.preferences.allergens.toSet())
            assertEquals(listOf("카페인"), vm.state.preferences.avoidIngredients)
            assertEquals(8.5, vm.state.preferences.sugarLimit!!, 0.0)
        }
        click("프로필")
        waitForScreen(Screen.PROFILE)
        listOf("우유", "땅콩").forEach { ui.onNodeWithText(it).performScrollTo().assertIsSelected() }
        logout()
        val settings = ui.activity.getSharedPreferences("display_settings", Context.MODE_PRIVATE).all
        assertFalse(settings.values.any { it.toString().contains(username) || it.toString().contains(password) })
    }

    @Test fun adminOverviewProductControlAndMemberList() {
        val arguments = InstrumentationRegistry.getArguments()
        val username = requireNotNull(arguments.getString("fixtureAdminUsername")) { "Pass fixtureAdminUsername instrumentation argument" }
        val password = requireNotNull(arguments.getString("fixtureAdminPassword")) { "Pass fixtureAdminPassword instrumentation argument" }
        login(username, password)
        ui.waitUntil(20_000) { vm.state.account?.role == "admin" && !vm.state.busy }
        if (vm.state.screen == Screen.PROFILE) {
            click("완료하고 촬영하기")
            waitForScreen(Screen.CAMERA)
        }
        click("관리")
        waitForScreen(Screen.ADMIN)
        ui.runOnIdle {
            assertEquals("overview", vm.state.adminTab)
            assertTrue(vm.state.adminData.getInt("products") > 0)
            assertTrue(vm.state.adminData.getInt("members") >= 2)
        }
        click("상품 DB")
        waitForAdminTab("products")
        val productId = ui.runOnIdle { vm.state.adminData.getJSONArray("items").getJSONObject(0).getString("id") }
        clickFirst("이용 제한")
        enter("관리 메모", "안드로이드 통합 검사")
        click("변경")
        waitForProduct(productId, disabled = true, note = "안드로이드 통합 검사")
        clickFirst("다시 활성화")
        enter("관리 메모", "")
        click("변경")
        waitForProduct(productId, disabled = false, note = "")
        click("회원")
        waitForAdminTab("members")
        ui.runOnIdle {
            val data = vm.state.adminData
            assertTrue(data.getJSONArray("items").length() >= 2)
            assertFalse(data.toString().contains("password"))
            assertTrue((0 until data.getJSONArray("items").length()).all {
                val member = data.getJSONArray("items").getJSONObject(it)
                member.optString("id").isNotBlank() && member.optString("role") in setOf("user", "admin")
            })
        }
        logout()
    }

    private fun waitForProduct(id: String, disabled: Boolean, note: String) {
        ui.waitUntil(20_000) {
            if (vm.state.busy || vm.state.adminTab != "products") return@waitUntil false
            val items = vm.state.adminData.optJSONArray("items") ?: return@waitUntil false
            (0 until items.length()).map { items.getJSONObject(it) }.any {
                it.optString("id") == id && it.optBoolean("disabled") == disabled && it.optString("admin_note") == note
            }
        }
    }

    private fun waitForAdminTab(tab: String) {
        ui.waitUntil(20_000) { vm.state.screen == Screen.ADMIN && vm.state.adminTab == tab && !vm.state.busy }
    }

    private fun login(username: String, password: String) {
        click("로그인")
        waitForScreen(Screen.LOGIN)
        enter("아이디", username)
        enter("비밀번호", password)
        click("로그인")
    }

    private fun logout() {
        click("설정")
        click("로그아웃")
        ui.waitUntil(10_000) { vm.state.screen == Screen.ENTRY && !vm.state.active && !vm.state.busy }
        ui.runOnIdle { assertNull(vm.state.account); assertTrue(vm.state.preferences.allergens.isEmpty()) }
    }

    private fun waitForScreen(screen: Screen) {
        ui.waitUntil(20_000) { vm.state.screen == screen && !vm.state.busy }
    }

    private fun enter(label: String, text: String) {
        val node = ui.onNodeWithText(label)
        if (ui.onAllNodes(hasText(label) and hasAnyAncestor(hasScrollAction())).fetchSemanticsNodes().isNotEmpty()) node.performScrollTo()
        node.performTextReplacement(text)
    }

    private fun clickFirst(label: String) {
        val matcher = hasText(label) and hasClickAction()
        ui.waitUntil(10_000) { ui.onAllNodes(matcher).fetchSemanticsNodes().isNotEmpty() }
        val node = ui.onAllNodes(matcher)[0]
        if (ui.onAllNodes(matcher and hasAnyAncestor(hasScrollAction())).fetchSemanticsNodes().isNotEmpty()) node.performScrollTo()
        node.assertIsEnabled().performClick()
    }

    private fun click(label: String) = clickFirst(label)
}
