package com.autoclicker.android.model

import com.autoclicker.android.data.PresetRepository
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNotNull
import org.junit.Assert.assertTrue
import org.junit.Test

class ClickModelsTest {

    @Test
    fun targetPointNormalizedClampsBounds() {
        val pt = TargetPoint(
            id = 5,
            delayMs = -50L,
            repeats = 0,
            holdMs = 10L,
            swipeDurationMs = 5L
        ).normalized()

        assertEquals(0L, pt.delayMs)
        assertEquals(1, pt.repeats)
        assertEquals(50L, pt.holdMs)
        assertEquals(50L, pt.swipeDurationMs)

        val tooManyRepeats = TargetPoint(repeats = 99999).normalized()
        assertEquals(10000, tooManyRepeats.repeats)
    }

    @Test
    fun burstStopAntiDetectionNormalized() {
        val burstLow = BurstConfig(count = 0, delayMs = -10L).normalized()
        assertEquals(1, burstLow.count)
        assertEquals(0L, burstLow.delayMs)

        val burstHigh = BurstConfig(count = 20000, delayMs = 5L).normalized()
        assertEquals(10000, burstHigh.count)

        val stop = StopCondition(maxCycles = 0, durationSeconds = -5L, maxClicks = -1).normalized()
        assertEquals(1, stop.maxCycles)
        assertEquals(1L, stop.durationSeconds)
        assertEquals(1, stop.maxClicks)

        val anti = AntiDetectionConfig(timeJitterMs = -3L, posJitterPx = -2).normalized()
        assertEquals(0L, anti.timeJitterMs)
        assertEquals(0, anti.posJitterPx)
    }

    @Test
    fun whitelistTrimsFiltersAndDeduplicates() {
        val wl = AppWhitelistConfig(
            enabled = true,
            allowedPackages = mutableListOf("  com.game.a ", "", "   ", "com.game.b", "com.game.a")
        ).normalized()

        assertEquals(listOf("com.game.a", "com.game.b"), wl.allowedPackages)
    }

    @Test
    fun pixelTriggerDefaultCyanVsPickedSampleColor() {
        // Default cyan without picking: hasSampleColor() is false and mode MUST stay MATCH_COLOR.
        val unpicked = PixelTriggerConfig(
            mode = PixelTriggerMode.MATCH_COLOR,
            colorConfigured = true,
            colorPicked = false
        ).normalized()
        assertTrue(unpicked.isDefaultCyan())
        assertFalse(unpicked.hasSampleColor())
        assertFalse(unpicked.colorConfigured)
        assertEquals(PixelTriggerMode.MATCH_COLOR, unpicked.mode)

        // Explicit user pick of default cyan stays valid.
        val pickedCyan = PixelTriggerConfig(
            mode = PixelTriggerMode.MATCH_COLOR,
            colorPicked = true
        ).normalized()
        assertTrue(pickedCyan.isDefaultCyan())
        assertTrue(pickedCyan.hasSampleColor())

        // Legacy profile with non-default color remains usable without re-picking.
        val legacyCustom = PixelTriggerConfig(
            targetR = 255,
            targetG = 120,
            targetB = 0,
            mode = PixelTriggerMode.MATCH_COLOR,
            colorPicked = false,
            colorConfigured = false
        ).normalized()
        assertFalse(legacyCustom.isDefaultCyan())
        assertTrue(legacyCustom.hasSampleColor())
        assertTrue(legacyCustom.colorPicked)
        assertTrue(legacyCustom.colorConfigured)
    }

    @Test
    fun pixelTriggerClampsCoordinatesRgbAndTolerance() {
        val px = PixelTriggerConfig(
            x = -12,
            y = -3,
            targetR = -10,
            targetG = 300,
            targetB = 128,
            tolerance = 250
        ).normalized()

        assertEquals(0, px.x)
        assertEquals(0, px.y)
        assertEquals(0, px.targetR)
        assertEquals(255, px.targetG)
        assertEquals(128, px.targetB)
        assertEquals(100, px.tolerance)
    }

    @Test
    fun appConfigNormalizedReindexesTargetsAndRecoversNulls() {
        val cfg = AppConfig(
            targets = mutableListOf(
                TargetPoint(id = 9, x = 10f, y = 20f, repeats = 0),
                TargetPoint(id = 42, x = 30f, y = 40f, delayMs = -5L)
            ),
            volumeTriggerMode = null,
            appWhitelist = null,
            countdownSeconds = 99,
            pixelTrigger = null
        ).normalized()

        assertEquals(60, cfg.countdownSeconds)
        assertEquals(VolumeTriggerMode.OFF, cfg.volumeTriggerMode)
        assertNotNull(cfg.appWhitelist)
        assertNotNull(cfg.pixelTrigger)
        assertEquals(1, cfg.targets[0].id)
        assertEquals(1, cfg.targets[0].repeats)
        assertEquals(2, cfg.targets[1].id)
        assertEquals(0L, cfg.targets[1].delayMs)
    }

    @Test
    fun presetRepositoryJsonRoundtripAndLegacyCompatibility() {
        val original = AppConfig(
            burst = BurstConfig(count = 75, delayMs = 25L),
            countdownSeconds = 5,
            pixelTrigger = PixelTriggerConfig(
                targetR = 200,
                targetG = 50,
                targetB = 10,
                tolerance = 20,
                mode = PixelTriggerMode.MATCH_COLOR,
                triggerBurst = true,
                colorPicked = true,
                colorConfigured = true
            )
        )
        val json = PresetRepository.toJson(original)
        val decoded = PresetRepository.fromJson(json)
        assertEquals(75, decoded.burst.count)
        assertEquals(25L, decoded.burst.delayMs)
        assertEquals(5, decoded.countdownSeconds)
        assertEquals(PixelTriggerMode.MATCH_COLOR, decoded.pixelTrigger?.mode)
        assertTrue(decoded.pixelTrigger?.triggerBurst == true)
        assertTrue(decoded.pixelTrigger?.hasSampleColor() == true)

        // Legacy JSON missing newer fields must load cleanly with safe defaults.
        val legacyJson = """
            {
              "burst": { "count": 30, "delayMs": 15 },
              "targets": [ { "id": 7, "x": 100, "y": 200 } ]
            }
        """.trimIndent()
        val legacy = PresetRepository.fromJson(legacyJson)
        assertEquals(30, legacy.burst.count)
        assertEquals(1, legacy.targets.size)
        assertEquals(1, legacy.targets[0].id)
        assertEquals(VolumeTriggerMode.OFF, legacy.volumeTriggerMode)
        assertNotNull(legacy.appWhitelist)
        assertNotNull(legacy.pixelTrigger)
        assertEquals(PixelTriggerMode.COLOR_CHANGED, legacy.pixelTrigger?.mode)
        assertFalse(legacy.pixelTrigger?.hasSampleColor() == true)
    }
}
