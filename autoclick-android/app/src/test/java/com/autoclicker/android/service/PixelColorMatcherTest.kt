package com.autoclicker.android.service

import com.autoclicker.android.model.ColorMatcher
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test

class PixelColorMatcherTest {

    @Test
    fun rgbMatchesRespectsToleranceBoundaries() {
        val base = Triple(100, 150, 200)
        assertTrue(ColorMatcher.rgbMatches(base, Triple(100, 150, 200), tolerance = 0))
        assertTrue(PixelColorScanner.rgbMatches(base, Triple(115, 135, 215), tolerance = 15))
        assertFalse(ColorMatcher.rgbMatches(base, Triple(116, 150, 200), tolerance = 15))
        assertFalse(ColorMatcher.rgbMatches(base, Triple(100, 134, 200), tolerance = 15))
        assertFalse(ColorMatcher.rgbMatches(base, Triple(100, 150, 216), tolerance = 15))
        // Negative tolerance is clamped to 0.
        assertTrue(ColorMatcher.rgbMatches(base, base, tolerance = -5))
        assertFalse(ColorMatcher.rgbMatches(base, Triple(101, 150, 200), tolerance = -5))
    }

    @Test
    fun rgbChangedIsInverseOfRgbMatches() {
        val baseline = Triple(10, 20, 30)
        assertFalse(ColorMatcher.rgbChanged(baseline, Triple(15, 25, 35), tolerance = 5))
        assertTrue(ColorMatcher.rgbChanged(baseline, Triple(16, 20, 30), tolerance = 5))
    }

    @Test
    fun formatHexColorPadsAndClamps() {
        assertEquals("#06B6D4", ColorMatcher.formatHexColor(6, 182, 212))
        assertEquals("#000000", ColorMatcher.formatHexColor(-10, 0, -1))
        assertEquals("#FFFFFF", ColorMatcher.formatHexColor(255, 300, 999))
    }

    @Test
    fun shouldTriggerMatchColorFiresOnRisingEdgeOnly() {
        val target = Triple(250, 40, 40)
        val other = Triple(10, 10, 10)

        // Already matching at start (wasMatching = true) -> no trigger
        assertEquals(false to true, ColorMatcher.shouldTriggerMatchColor(target, target, 10, wasMatching = true))

        // Sequence: non-match -> match -> match -> non-match -> match => exactly 2 triggers
        val frames = listOf(other, target, target, other, target, target)
        var wasMatching = false
        var triggerCount = 0
        for (frame in frames) {
            val (triggered, isNowMatching) = ColorMatcher.shouldTriggerMatchColor(frame, target, 10, wasMatching)
            if (triggered) triggerCount++
            wasMatching = isNowMatching
        }
        assertEquals(2, triggerCount)
    }
}
