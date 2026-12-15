package com.eyes.shopping

import android.Manifest
import android.content.Context
import android.content.pm.PackageManager
import android.graphics.BitmapFactory
import androidx.exifinterface.media.ExifInterface
import android.os.Build
import androidx.camera.core.CameraState
import androidx.camera.lifecycle.ProcessCameraProvider
import androidx.compose.ui.test.assertIsEnabled
import androidx.compose.ui.test.hasAnyAncestor
import androidx.compose.ui.test.hasClickAction
import androidx.compose.ui.test.hasScrollAction
import androidx.compose.ui.test.hasText
import androidx.compose.ui.test.junit4.createAndroidComposeRule
import androidx.compose.ui.test.performClick
import androidx.compose.ui.test.performScrollTo
import androidx.core.content.ContextCompat
import androidx.lifecycle.Lifecycle
import androidx.lifecycle.ViewModelProvider
import androidx.test.platform.app.InstrumentationRegistry
import java.io.ByteArrayInputStream
import java.net.HttpURLConnection
import java.net.URL
import java.util.concurrent.TimeUnit
import org.json.JSONObject
import org.junit.Assert.*
import org.junit.Assume.assumeTrue
import org.junit.Before
import org.junit.Rule
import org.junit.Test
import org.junit.rules.ExternalResource

/** Emulator camera transport/lifecycle test; never evaluates food recognition. */
class NativeCameraTest {
    @get:Rule(order = 0)
    val virtualCameraPermission = object : ExternalResource() {
        override fun before() {
            assumeTrue("Virtual-camera test runs only on the emulator",
                Build.HARDWARE in setOf("ranchu", "goldfish") || Build.MODEL.contains("sdk", ignoreCase = true))
            val instrumentation = InstrumentationRegistry.getInstrumentation()
            instrumentation.targetContext.getSharedPreferences("display_settings", Context.MODE_PRIVATE).edit().clear().commit()
            instrumentation.uiAutomation.grantRuntimePermission(instrumentation.targetContext.packageName, Manifest.permission.CAMERA)
        }
        // Revoke from the host after the instrumentation runner finishes. Runtime
        // revocation can kill this process and invalidate the runner's own report.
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
            assertEquals(200, connection.responseCode)
            assertEquals("Camera test must not use the real service", "replay-only", connection.getHeaderField("X-Eyes-Test-Fixture"))
            val health = JSONObject(connection.inputStream.use { it.readBytes().toString(Charsets.UTF_8) })
            assertTrue(health.getBoolean("offline_demo"))
            assertFalse(health.getBoolean("external_ai_enabled"))
        } finally { connection.disconnect() }
    }

    @Test fun virtualRearCameraStopsResumesAndUploadsAnUprightRamJpeg() {
        val microphonePermission = ContextCompat.checkSelfPermission(ui.activity, Manifest.permission.RECORD_AUDIO)
        try {
            click("화면 중심")
            click("로그인 없이 이용")
            ui.waitUntil(10_000) { vm.state.screen == Screen.PROFILE }
            click("완료하고 촬영하기")
            ui.waitUntil(10_000) { vm.state.screen == Screen.CAMERA }
            val provider = ProcessCameraProvider.getInstance(ui.activity).get(20, TimeUnit.SECONDS)
            assertTrue(provider.hasCamera(androidx.camera.core.CameraSelector.DEFAULT_BACK_CAMERA))
            ui.waitUntil(20_000) { provider.availableCameraInfos.any { it.cameraState.value?.type == CameraState.Type.OPEN } }

            ui.activityRule.scenario.moveToState(Lifecycle.State.CREATED)
            ui.waitUntil(20_000) { provider.availableCameraInfos.all { it.cameraState.value?.type == CameraState.Type.CLOSED } }
            ui.activityRule.scenario.moveToState(Lifecycle.State.RESUMED)
            ui.waitUntil(20_000) { provider.availableCameraInfos.any { it.cameraState.value?.type == CameraState.Type.OPEN } }

            click("사진 촬영")
            ui.waitUntil(30_000) {
                vm.state.photo != null && !vm.state.busy && vm.state.screen == Screen.CAMERA &&
                    vm.state.error?.contains("테스트 서버는 테스트 예시 사진만 재생합니다.") == true
            }
            val photo = ui.runOnIdle { vm.state.photo!!.copyOf() }
            assertTrue(photo.size in 3..12 * 1024 * 1024)
            assertEquals(0xff, photo[0].toInt() and 255)
            assertEquals(0xd8, photo[1].toInt() and 255)
            val size = BitmapFactory.Options().apply { inJustDecodeBounds = true }
            BitmapFactory.decodeByteArray(photo, 0, photo.size, size)
            assertEquals("image/jpeg", size.outMimeType)
            assertTrue(size.outWidth in 1..2048 && size.outHeight in 1..2048)
            val exif = ExifInterface(ByteArrayInputStream(photo))
            assertTrue(exif.getAttributeInt(ExifInterface.TAG_ORIENTATION, ExifInterface.ORIENTATION_NORMAL) in
                setOf(ExifInterface.ORIENTATION_NORMAL, ExifInterface.ORIENTATION_UNDEFINED))
            assertNull(exif.getAttribute(ExifInterface.TAG_GPS_LATITUDE))
            assertNull(exif.getAttribute(ExifInterface.TAG_GPS_LONGITUDE))
            assertNull(ui.runOnIdle { vm.state.result })
            click("프로필")
            ui.waitUntil(20_000) { provider.availableCameraInfos.all { it.cameraState.value?.type == CameraState.Type.CLOSED } }
            assertEquals(microphonePermission, ContextCompat.checkSelfPermission(ui.activity, Manifest.permission.RECORD_AUDIO))
            assertEquals(PackageManager.PERMISSION_GRANTED, ContextCompat.checkSelfPermission(ui.activity, Manifest.permission.CAMERA))
        } finally {
            runCatching { ui.activityRule.scenario.moveToState(Lifecycle.State.RESUMED) }
            ui.runOnIdle { vm.endSession() }
        }
    }

    private fun click(label: String) {
        val matcher = hasText(label) and hasClickAction()
        ui.waitUntil(10_000) { ui.onAllNodes(matcher).fetchSemanticsNodes().isNotEmpty() }
        val node = ui.onNode(matcher)
        if (ui.onAllNodes(matcher and hasAnyAncestor(hasScrollAction())).fetchSemanticsNodes().isNotEmpty()) node.performScrollTo()
        node.assertIsEnabled().performClick()
    }
}
