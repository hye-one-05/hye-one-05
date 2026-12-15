package com.eyes.shopping

import org.junit.Assert.*
import org.junit.Test

class CaptureSessionTest {
    @Test fun stoppedCaptureStaysInvalidAfterResume() {
        val session = CaptureSession(started = true)
        val previous = session.begin()!!
        assertTrue(session.isCurrent(previous))
        session.stop()
        assertFalse(session.isCurrent(previous))
        assertNull(session.begin())
        session.start()
        assertFalse(session.isCurrent(previous))
        assertTrue(session.isCurrent(session.begin()!!))
    }

    @Test fun nextCaptureRejectsLateSuccessAndErrorFromPreviousRequest() {
        val session = CaptureSession(started = true)
        val previous = session.begin()!!
        val current = session.begin()!!
        assertFalse(session.isCurrent(previous))
        assertTrue(session.isCurrent(current))
    }

    @Test fun disposedFeedCannotBeReactivated() {
        val session = CaptureSession(started = true)
        val previous = session.begin()!!
        session.close()
        session.start()
        assertFalse(session.isCurrent(previous))
        assertNull(session.begin())
    }
}
