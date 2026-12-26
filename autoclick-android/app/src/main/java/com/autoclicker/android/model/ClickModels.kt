package com.autoclicker.android.model

enum class ActionType(val displayName: String) {
    SINGLE_CLICK("Click đơn"),
    DOUBLE_CLICK("Double Click"),
    LONG_PRESS("Nhấn giữ (Long Press)"),
    SWIPE("Vuốt (Swipe)")
}

enum class StopConditionType {
    INFINITE,
    CYCLES,
    DURATION,
    MAX_CLICKS
}

enum class VolumeTriggerMode {
    OFF,
    TOGGLE_AUTO,
    BURST_CLICK
}

enum class PixelTriggerMode {
    MATCH_COLOR,
    COLOR_CHANGED
}

data class PixelTriggerConfig(
    var enabled: Boolean = false,
    var x: Int = 540,
    var y: Int = 1000,
    var targetR: Int = 6,
    var targetG: Int = 182,
    var targetB: Int = 212,
    var tolerance: Int = 15,
    var mode: PixelTriggerMode = PixelTriggerMode.COLOR_CHANGED,
    var triggerBurst: Boolean = false,
    var colorConfigured: Boolean = false
) {
    fun normalized(): PixelTriggerConfig {
        x = x.coerceAtLeast(0)
        y = y.coerceAtLeast(0)
        targetR = targetR.coerceIn(0, 255)
        targetG = targetG.coerceIn(0, 255)
        targetB = targetB.coerceIn(0, 255)
        tolerance = tolerance.coerceIn(0, 100)
        @Suppress("USELESS_ELVIS")
        mode = mode ?: PixelTriggerMode.COLOR_CHANGED
        if (!colorConfigured &&
            mode == PixelTriggerMode.MATCH_COLOR &&
            targetR == 6 &&
            targetG == 182 &&
            targetB == 212
        ) {
            mode = PixelTriggerMode.COLOR_CHANGED
        }
        return this
    }
}

data class TargetPoint(
    var id: Int = 1,
    var x: Float = 500f,
    var y: Float = 900f,
    var action: ActionType = ActionType.SINGLE_CLICK,
    var delayMs: Long = 100L,
    var repeats: Int = 1,
    var holdMs: Long = 300L,
    var swipeDx: Float = 250f,
    var swipeDy: Float = 0f,
    var swipeDurationMs: Long = 250L
) {
    fun normalized(): TargetPoint {
        delayMs = delayMs.coerceAtLeast(0L)
        repeats = repeats.coerceIn(1, 10000)
        holdMs = holdMs.coerceAtLeast(50L)
        swipeDurationMs = swipeDurationMs.coerceAtLeast(50L)
        return this
    }
}

data class BurstConfig(
    var count: Int = 100,
    var delayMs: Long = 10L
) {
    fun normalized(): BurstConfig {
        count = count.coerceIn(1, 10000)
        delayMs = delayMs.coerceAtLeast(0L)
        return this
    }
}

data class StopCondition(
    var mode: StopConditionType = StopConditionType.INFINITE,
    var maxCycles: Int = 100,
    var durationSeconds: Long = 60L,
    var maxClicks: Int = 500
) {
    fun normalized(): StopCondition {
        maxCycles = maxCycles.coerceAtLeast(1)
        durationSeconds = durationSeconds.coerceAtLeast(1L)
        maxClicks = maxClicks.coerceAtLeast(1)
        return this
    }
}

data class AntiDetectionConfig(
    var enabled: Boolean = false,
    var timeJitterMs: Long = 15L,
    var posJitterPx: Int = 5
) {
    fun normalized(): AntiDetectionConfig {
        timeJitterMs = timeJitterMs.coerceAtLeast(0L)
        posJitterPx = posJitterPx.coerceAtLeast(0)
        return this
    }
}

data class AppWhitelistConfig(
    var enabled: Boolean = false,
    var allowedPackages: MutableList<String> = mutableListOf()
) {
    fun normalized(): AppWhitelistConfig {
        allowedPackages = allowedPackages
            .map { it.trim() }
            .filter { it.isNotEmpty() }
            .distinct()
            .toMutableList()
        return this
    }
}

data class AppConfig(
    var burst: BurstConfig = BurstConfig(),
    var targets: MutableList<TargetPoint> = mutableListOf(TargetPoint(id = 1, x = 540f, y = 1000f)),
    var stopCondition: StopCondition = StopCondition(),
    var antiDetection: AntiDetectionConfig = AntiDetectionConfig(),
    var volumeTriggerMode: VolumeTriggerMode? = VolumeTriggerMode.OFF,
    var appWhitelist: AppWhitelistConfig? = AppWhitelistConfig(),
    var countdownSeconds: Int = 0,
    var batteryGuardEnabled: Boolean = true,
    var pixelTrigger: PixelTriggerConfig? = PixelTriggerConfig()
) {
    fun normalized(): AppConfig {
        burst.normalized()
        stopCondition.normalized()
        antiDetection.normalized()
        countdownSeconds = countdownSeconds.coerceIn(0, 60)
        if (volumeTriggerMode == null) {
            volumeTriggerMode = VolumeTriggerMode.OFF
        }
        if (appWhitelist == null) {
            appWhitelist = AppWhitelistConfig()
        } else {
            appWhitelist?.normalized()
        }
        if (pixelTrigger == null) {
            pixelTrigger = PixelTriggerConfig()
        } else {
            pixelTrigger?.normalized()
        }
        targets.forEachIndexed { index, target ->
            target.id = index + 1
            target.normalized()
        }
        return this
    }
}
