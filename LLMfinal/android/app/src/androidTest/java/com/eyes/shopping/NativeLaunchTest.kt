package com.eyes.shopping

import android.content.Context
import android.content.Intent
import androidx.compose.ui.test.junit4.createEmptyComposeRule
import androidx.lifecycle.ViewModelProvider
import androidx.test.core.app.ActivityScenario
import androidx.test.platform.app.InstrumentationRegistry
import java.net.HttpURLConnection
import java.net.URL
import org.json.JSONObject
import org.junit.Assert.*
import org.junit.Before
import org.junit.Rule
import org.junit.Test

/** Exercises launcher routing against the isolated fixture, without camera or microphone input. */
class NativeLaunchTest {
    @get:Rule val ui = createEmptyComposeRule()
    private val context get() = InstrumentationRegistry.getInstrumentation().targetContext
    private val storage get() = context.getSharedPreferences("display_settings", Context.MODE_PRIVATE)

    @Before fun requireIsolatedFixture() {
        val connection = URL("$USB_SERVER_URL/api/health").openConnection() as HttpURLConnection
        try {
            connection.instanceFollowRedirects = false
            connection.connectTimeout = 5000
            connection.readTimeout = 5000
            assertEquals(200, connection.responseCode)
            assertEquals("Launch tests require the isolated fixture", "replay-only", connection.getHeaderField("X-Eyes-Test-Fixture"))
            val health = JSONObject(connection.inputStream.use { it.readBytes().toString(Charsets.UTF_8) })
            assertTrue(health.getBoolean("offline_demo"))
            assertFalse(health.getBoolean("external_ai_enabled"))
        } finally { connection.disconnect() }
        storage.edit().clear().putBoolean("voice", false).commit()
    }

    @Test fun usbColdStartReplacesAStaleAddressAndIgnoresArbitraryUrlExtras() {
        storage.edit().putString("server", "http://127.0.0.1:1").commit()
        val launch = Intent(context, MainActivity::class.java)
            .putExtra(USB_LAUNCH_EXTRA, true)
            .putExtra("server", "https://example.invalid")
            .putExtra("server_url", "https://example.invalid")
        ActivityScenario.launch<MainActivity>(launch).use { scenario ->
            lateinit var vm: EyesViewModel
            scenario.onActivity { vm = ViewModelProvider(it)[EyesViewModel::class.java] }
            ui.waitUntil(20_000) { vm.state.connected == true }
            ui.runOnIdle {
                assertEquals(USB_SERVER_URL, vm.state.serverUrl)
                assertEquals(USB_SERVER_URL, storage.getString("server", null))
                assertFalse(vm.state.active)
            }
        }
    }

    @Test fun ordinaryLaunchKeepsItsAddressAndUsbRelaunchResetsTheSession() {
        // The case difference distinguishes this saved value from the fixed USB setting
        // while still directing every request to the same isolated loopback fixture.
        val saved = "HTTP://127.0.0.1:8796"
        storage.edit().putString("server", saved).commit()
        val launch = Intent(context, MainActivity::class.java)
            .putExtra(USB_LAUNCH_EXTRA, false)
            .putExtra("server_url", "https://example.invalid")
        ActivityScenario.launch<MainActivity>(launch).use { scenario ->
            lateinit var vm: EyesViewModel
            lateinit var initialActivity: MainActivity
            scenario.onActivity { initialActivity = it; vm = ViewModelProvider(it)[EyesViewModel::class.java] }
            ui.waitUntil(20_000) { vm.state.connected == true }
            ui.runOnIdle {
                assertEquals(saved, vm.state.serverUrl)
                vm.guest()
                assertTrue(vm.state.active)
                assertEquals(Screen.PROFILE, vm.state.screen)
            }
            val epoch = ui.runOnIdle { vm.state.identityEpoch }
            scenario.onActivity { activity ->
                activity.startActivity(Intent(activity, MainActivity::class.java)
                    .addFlags(Intent.FLAG_ACTIVITY_SINGLE_TOP)
                    .putExtra(USB_LAUNCH_EXTRA, true))
            }
            ui.waitUntil(20_000) { vm.state.identityEpoch > epoch && vm.state.connected == true }
            scenario.onActivity { assertSame(initialActivity, it) }
            ui.runOnIdle {
                assertEquals(USB_SERVER_URL, vm.state.serverUrl)
                assertEquals(Screen.ENTRY, vm.state.screen)
                assertEquals(USB_SERVER_URL, storage.getString("server", null))
                assertFalse(vm.state.active)
                assertNull(vm.state.account)
                assertNull(vm.state.photo)
                assertNull(vm.state.result)
                assertTrue(vm.state.preferences.allergens.isEmpty())
            }
        }
    }
}
