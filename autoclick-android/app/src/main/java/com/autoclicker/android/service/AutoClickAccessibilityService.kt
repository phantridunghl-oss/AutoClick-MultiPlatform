package com.autoclicker.android.service

import android.accessibilityservice.AccessibilityService
import android.accessibilityservice.GestureDescription
import android.graphics.Path
import android.os.Handler
import android.os.Looper
import android.os.SystemClock
import android.view.KeyEvent
import android.view.accessibility.AccessibilityEvent
import com.autoclicker.android.data.PresetRepository
import com.autoclicker.android.model.ActionType
import com.autoclicker.android.model.AntiDetectionConfig
import com.autoclicker.android.model.AppConfig
import com.autoclicker.android.model.StopCondition
import com.autoclicker.android.model.StopConditionType
import com.autoclicker.android.model.TargetPoint
import com.autoclicker.android.model.VolumeTriggerMode
import kotlinx.coroutines.CompletableDeferred
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.Job
import kotlinx.coroutines.SupervisorJob
import kotlinx.coroutines.cancel
import kotlinx.coroutines.delay
import kotlinx.coroutines.isActive
import kotlinx.coroutines.launch
import kotlinx.coroutines.withTimeoutOrNull
import kotlin.random.Random

class AutoClickAccessibilityService : AccessibilityService() {

    private val scope = CoroutineScope(SupervisorJob() + Dispatchers.Default)
    private val mainHandler = Handler(Looper.getMainLooper())
    private var executionJob: Job? = null

    // Zero-Lag reusable Path & cached StrokeDescription to minimize GC churn during long runs
    private val reusablePath = Path()
    private var cachedTapX = Float.NaN
    private var cachedTapY = Float.NaN
    private var cachedTapDur = -1L
    private var cachedTapGesture: GestureDescription? = null

    @Volatile
    var isRunning: Boolean = false
        private set

    override fun onServiceConnected() {
        super.onServiceConnected()
        instance = this
    }

    override fun onAccessibilityEvent(event: AccessibilityEvent?) {
        if (event?.eventType != AccessibilityEvent.TYPE_WINDOW_STATE_CHANGED) return
        val pkg = event.packageName?.toString()?.trim().orEmpty()
        if (pkg.isEmpty() || pkg == "com.android.systemui") return
        if (pkg != currentForegroundPackage) {
            currentForegroundPackage = pkg
            mainHandler.post {
                onForegroundAppChanged?.invoke(pkg)
            }
        }
    }

    override fun onKeyEvent(event: KeyEvent?): Boolean {
        if (event == null || event.keyCode != KeyEvent.KEYCODE_VOLUME_DOWN) {
            return super.onKeyEvent(event)
        }
        val mode = PresetRepository.activeConfig.volumeTriggerMode ?: VolumeTriggerMode.OFF
        if (mode == VolumeTriggerMode.OFF || !FloatingOverlayService.isServiceRunning) {
            return super.onKeyEvent(event)
        }
        if (event.action == KeyEvent.ACTION_DOWN && event.repeatCount == 0) {
            mainHandler.post {
                onVolumeDownTrigger?.invoke(mode)
            }
        }
        return true
    }

    override fun onInterrupt() {
        stopExecution()
    }

    override fun onDestroy() {
        stopExecution()
        scope.cancel()
        if (instance === this) {
            instance = null
        }
        super.onDestroy()
    }

    private suspend fun runCountdownIfNeeded(
        seconds: Int,
        onCountdownTick: ((Int) -> Unit)?
    ): Boolean {
        val sec = seconds.coerceIn(0, 60)
        if (sec <= 0) return true
        try {
            for (remaining in sec downTo 1) {
                if (!isRunning) return false
                onCountdownTick?.let { cb -> mainHandler.post { cb(remaining) } }
                delay(1000L)
            }
            return isRunning
        } finally {
            onCountdownTick?.let { cb -> mainHandler.post { cb(0) } }
        }
    }

    fun startLoop(
        config: AppConfig,
        onCountdownTick: ((Int) -> Unit)? = null,
        onStateChanged: (Boolean) -> Unit
    ) {
        if (isRunning) return
        val targets = config.targets.map { it.copy().normalized() }
        if (targets.isEmpty()) return

        isRunning = true
        notifyState(onStateChanged, true)

        executionJob = scope.launch {
            try {
                if (!runCountdownIfNeeded(config.countdownSeconds, onCountdownTick)) {
                    return@launch
                }
                val startTimeMs = SystemClock.elapsedRealtime()
                var cyclesDone = 0
                val totalClicks = intArrayOf(0)
                while (isActive && !shouldStop(config.stopCondition, cyclesDone, totalClicks[0], startTimeMs)) {
                    for (point in targets) {
                        if (!isActive || shouldStop(config.stopCondition, cyclesDone, totalClicks[0], startTimeMs)) {
                            break
                        }
                        executeTargetPoint(
                            point = point,
                            anti = config.antiDetection,
                            stop = config.stopCondition,
                            cyclesDone = cyclesDone,
                            startTimeMs = startTimeMs,
                            totalClicks = totalClicks
                        )
                    }
                    cyclesDone++
                }
            } finally {
                isRunning = false
                onCountdownTick?.let { cb -> mainHandler.post { cb(0) } }
                notifyState(onStateChanged, false)
            }
        }
    }

    fun triggerBurst(
        config: AppConfig,
        targetPoint: TargetPoint,
        skipCountdown: Boolean = false,
        onCountdownTick: ((Int) -> Unit)? = null,
        onStateChanged: (Boolean) -> Unit
    ) {
        if (isRunning) return
        val count = config.burst.count.coerceIn(1, 10000)
        val baseDelayMs = config.burst.delayMs.coerceAtLeast(0L)
        val anti = config.antiDetection

        isRunning = true
        notifyState(onStateChanged, true)

        executionJob = scope.launch {
            try {
                if (!skipCountdown && !runCountdownIfNeeded(config.countdownSeconds, onCountdownTick)) {
                    return@launch
                }
                for (i in 0 until count) {
                    if (!isActive) break
                    val (x, y) = applyPosJitter(targetPoint.x, targetPoint.y, anti)
                    dispatchTapQueued(x, y, durationMs = 1L)
                    if (i < count - 1) {
                        val waitMs = applyTimeJitter(baseDelayMs, anti)
                        if (waitMs > 0L) delay(waitMs)
                    }
                }
            } finally {
                isRunning = false
                onCountdownTick?.let { cb -> mainHandler.post { cb(0) } }
                notifyState(onStateChanged, false)
            }
        }
    }

    fun dispatchSingleTapAsync(x: Float, y: Float) {
        scope.launch {
            dispatchTapQueued(x, y, durationMs = 10L)
        }
    }

    fun stopExecution(onStateChanged: ((Boolean) -> Unit)? = null) {
        executionJob?.cancel()
        executionJob = null
        isRunning = false
        onStateChanged?.let { notifyState(it, false) }
    }

    private fun notifyState(cb: (Boolean) -> Unit, running: Boolean) {
        mainHandler.post { cb(running) }
    }

    private fun shouldStop(
        stop: StopCondition,
        cyclesDone: Int,
        totalClicks: Int,
        startTimeMs: Long
    ): Boolean {
        return when (stop.mode) {
            StopConditionType.INFINITE -> false
            StopConditionType.CYCLES -> cyclesDone >= stop.maxCycles
            StopConditionType.DURATION ->
                (SystemClock.elapsedRealtime() - startTimeMs) >= (stop.durationSeconds * 1000L)
            StopConditionType.MAX_CLICKS -> totalClicks >= stop.maxClicks
        }
    }

    private suspend fun executeTargetPoint(
        point: TargetPoint,
        anti: AntiDetectionConfig,
        stop: StopCondition,
        cyclesDone: Int,
        startTimeMs: Long,
        totalClicks: IntArray
    ) {
        for (r in 0 until point.repeats.coerceAtLeast(1)) {
            if (!isRunning || shouldStop(stop, cyclesDone, totalClicks[0], startTimeMs)) return
            val (sx, sy) = applyPosJitter(point.x, point.y, anti)
            when (point.action) {
                ActionType.SINGLE_CLICK -> {
                    dispatchTapQueued(sx, sy, durationMs = 10L)
                }
                ActionType.DOUBLE_CLICK -> {
                    dispatchTapQueued(sx, sy, durationMs = 10L)
                    delay(35L)
                    dispatchTapQueued(sx, sy, durationMs = 10L)
                }
                ActionType.LONG_PRESS -> {
                    dispatchTapQueued(sx, sy, durationMs = point.holdMs.coerceAtLeast(50L))
                }
                ActionType.SWIPE -> {
                    val (ex, ey) = applyPosJitter(point.x + point.swipeDx, point.y + point.swipeDy, anti)
                    dispatchSwipeQueued(sx, sy, ex, ey, point.swipeDurationMs.coerceAtLeast(50L))
                }
            }
            totalClicks[0]++
            val waitMs = applyTimeJitter(point.delayMs, anti)
            if (waitMs > 0L) delay(waitMs)
        }
    }

    /**
     * Reuses Path and cached GestureDescription/StrokeDescription when coordinates & duration match,
     * dramatically reducing GC allocations and FPS drops during extended Burst or AFK sessions.
     */
    private suspend fun dispatchTapQueued(x: Float, y: Float, durationMs: Long): Boolean {
        val safeX = x.coerceAtLeast(1f)
        val safeY = y.coerceAtLeast(1f)
        val safeDur = durationMs.coerceAtLeast(1L)

        val gesture = if (
            cachedTapGesture != null &&
            cachedTapX == safeX &&
            cachedTapY == safeY &&
            cachedTapDur == safeDur
        ) {
            cachedTapGesture!!
        } else {
            reusablePath.reset()
            reusablePath.moveTo(safeX, safeY)
            val stroke = GestureDescription.StrokeDescription(reusablePath, 0L, safeDur)
            val built = GestureDescription.Builder().addStroke(stroke).build()
            cachedTapX = safeX
            cachedTapY = safeY
            cachedTapDur = safeDur
            cachedTapGesture = built
            built
        }
        return dispatchAndAwait(gesture, timeoutMs = safeDur + 500L)
    }

    private suspend fun dispatchSwipeQueued(
        sx: Float,
        sy: Float,
        ex: Float,
        ey: Float,
        durationMs: Long
    ): Boolean {
        reusablePath.reset()
        reusablePath.moveTo(sx.coerceAtLeast(1f), sy.coerceAtLeast(1f))
        reusablePath.lineTo(ex.coerceAtLeast(1f), ey.coerceAtLeast(1f))
        val safeDur = durationMs.coerceAtLeast(50L)
        val stroke = GestureDescription.StrokeDescription(reusablePath, 0L, safeDur)
        val gesture = GestureDescription.Builder().addStroke(stroke).build()
        return dispatchAndAwait(gesture, timeoutMs = safeDur + 700L)
    }

    private suspend fun dispatchAndAwait(gesture: GestureDescription, timeoutMs: Long): Boolean {
        val deferred = CompletableDeferred<Boolean>()
        mainHandler.post {
            val accepted = dispatchGesture(
                gesture,
                object : GestureResultCallback() {
                    override fun onCompleted(gestureDescription: GestureDescription?) {
                        deferred.complete(true)
                    }

                    override fun onCancelled(gestureDescription: GestureDescription?) {
                        deferred.complete(false)
                    }
                },
                null
            )
            if (!accepted) {
                deferred.complete(false)
            }
        }
        return withTimeoutOrNull(timeoutMs) { deferred.await() } ?: false
    }

    private fun applyPosJitter(x: Float, y: Float, anti: AntiDetectionConfig): Pair<Float, Float> {
        if (!anti.enabled || anti.posJitterPx <= 0) return x to y
        val r = anti.posJitterPx
        val dx = Random.nextInt(-r, r + 1)
        val dy = Random.nextInt(-r, r + 1)
        return (x + dx) to (y + dy)
    }

    private fun applyTimeJitter(baseMs: Long, anti: AntiDetectionConfig): Long {
        if (!anti.enabled || anti.timeJitterMs <= 0L) return baseMs.coerceAtLeast(0L)
        val j = anti.timeJitterMs
        val delta = Random.nextLong(-j, j + 1)
        return (baseMs + delta).coerceAtLeast(0L)
    }

    companion object {
        @Volatile
        var instance: AutoClickAccessibilityService? = null
            private set

        @Volatile
        var onVolumeDownTrigger: ((VolumeTriggerMode) -> Unit)? = null

        @Volatile
        var currentForegroundPackage: String? = null
            private set

        @Volatile
        var onForegroundAppChanged: ((String) -> Unit)? = null

        fun isConnected(): Boolean = instance != null
    }
}
