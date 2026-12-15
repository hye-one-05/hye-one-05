package com.eyes.shopping

import org.junit.Assert.*
import org.junit.Test

class FrameStabilityTrackerTest {
    private val width = 12
    private val height = 10
    private fun checker(inverted: Boolean = false) = IntArray(width * height) { i ->
        if ((i % width + i / width) % 2 == (if (inverted) 1 else 0)) 70 else 180
    }

    @Test fun fourSteadyFramesAreRequired() {
        val tracker = FrameStabilityTracker()
        repeat(3) { assertTrue(tracker.observe(checker(), width, height).ready) }
        assertEquals(3, tracker.steadyFrames)
        tracker.observe(checker(), width, height)
        assertEquals(4, tracker.steadyFrames)
    }

    @Test fun darkBrightAndBlankFramesNeverBecomeStable() {
        listOf(10 to "dark", 250 to "bright", 125 to "unclear").forEach { (value, code) ->
            val tracker = FrameStabilityTracker()
            repeat(5) {
                val state = tracker.observe(IntArray(width * height) { value }, width, height)
                assertEquals(code, state.code)
                assertFalse(state.ready)
            }
            assertEquals(0, tracker.steadyFrames)
        }
    }

    @Test fun motionImmediatelyInvalidatesTheSteadyStreak() {
        val tracker = FrameStabilityTracker()
        repeat(4) { tracker.observe(checker(), width, height) }
        val moving = tracker.observe(checker(inverted = true), width, height)
        assertEquals("motion", moving.code)
        assertFalse(moving.ready)
        assertEquals(0, tracker.steadyFrames)
        assertTrue(tracker.observe(checker(inverted = true), width, height).ready)
        assertEquals(1, tracker.steadyFrames)
    }

    @Test fun resetDropsOldCameraMotionHistory() {
        val tracker = FrameStabilityTracker()
        repeat(4) { tracker.observe(checker(), width, height) }
        tracker.reset()
        assertEquals(0, tracker.steadyFrames)
        assertTrue(tracker.observe(checker(inverted = true), width, height).ready)
        assertEquals(1, tracker.steadyFrames)
    }
}
