package com.autoclicker.android.model

import kotlin.math.abs

/**
 * Pure Kotlin RGB comparison & formatting helpers (zero Android dependencies for JVM unit testing).
 */
object ColorMatcher {
    fun rgbMatches(a: Triple<Int, Int, Int>, b: Triple<Int, Int, Int>, tolerance: Int = 15): Boolean {
        val tol = tolerance.coerceAtLeast(0)
        return abs(a.first - b.first) <= tol &&
            abs(a.second - b.second) <= tol &&
            abs(a.third - b.third) <= tol
    }

    fun rgbChanged(baseline: Triple<Int, Int, Int>, current: Triple<Int, Int, Int>, tolerance: Int = 15): Boolean {
        return !rgbMatches(baseline, current, tolerance)
    }

    fun formatHexColor(r: Int, g: Int, b: Int): String {
        val cr = r.coerceIn(0, 255)
        val cg = g.coerceIn(0, 255)
        val cb = b.coerceIn(0, 255)
        return String.format("#%02X%02X%02X", cr, cg, cb)
    }

    /**
     * Rising-edge detector for MATCH_COLOR mode.
     * Returns (triggered, isNowMatching).
     */
    fun shouldTriggerMatchColor(
        current: Triple<Int, Int, Int>,
        target: Triple<Int, Int, Int>,
        tolerance: Int,
        wasMatching: Boolean
    ): Pair<Boolean, Boolean> {
        val isMatch = rgbMatches(current, target, tolerance)
        val triggered = isMatch && !wasMatching
        return triggered to isMatch
    }
}
