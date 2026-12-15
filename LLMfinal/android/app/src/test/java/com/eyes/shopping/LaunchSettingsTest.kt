package com.eyes.shopping

import org.junit.Assert.assertEquals
import org.junit.Test

class LaunchSettingsTest {
    @Test fun explicitUsbLaunchAlwaysUsesTheFixedLoopbackServer() {
        assertEquals(USB_SERVER_URL, launchServerAddress("http://192.168.1.20:8796", true))
        assertEquals(USB_SERVER_URL, launchServerAddress("https://example.invalid", true))
    }

    @Test fun ordinaryLaunchKeepsTheSavedServer() {
        val saved = "http://192.168.1.20:8796"
        assertEquals(saved, launchServerAddress(saved, false))
        assertEquals(USB_SERVER_URL, launchServerAddress(null, false))
    }
}
