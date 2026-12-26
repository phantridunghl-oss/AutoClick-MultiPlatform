package com.autoclicker.android.service

import android.annotation.SuppressLint
import android.app.Activity
import android.app.AlertDialog
import android.app.Notification
import android.app.NotificationChannel
import android.app.NotificationManager
import android.app.Service
import android.content.Context
import android.content.Intent
import android.content.pm.ServiceInfo
import android.content.res.Configuration
import android.graphics.Color
import android.graphics.PixelFormat
import android.graphics.drawable.GradientDrawable
import android.media.projection.MediaProjectionManager
import android.os.Build
import android.os.Handler
import android.os.IBinder
import android.os.Looper
import android.os.SystemClock
import android.text.Editable
import android.text.TextWatcher
import android.util.DisplayMetrics
import android.view.Gravity
import android.view.LayoutInflater
import android.view.MotionEvent
import android.view.View
import android.view.WindowManager
import android.view.inputmethod.EditorInfo
import android.view.inputmethod.InputMethodManager
import android.widget.ArrayAdapter
import android.widget.EditText
import android.widget.LinearLayout
import android.widget.ScrollView
import android.widget.Spinner
import android.widget.TextView
import android.widget.Toast
import androidx.core.app.NotificationCompat
import com.autoclicker.android.R
import com.autoclicker.android.data.PresetRepository
import com.autoclicker.android.model.ActionType
import com.autoclicker.android.model.PixelTriggerConfig
import com.autoclicker.android.model.PixelTriggerMode
import com.autoclicker.android.model.StopConditionType
import com.autoclicker.android.model.TargetPoint
import com.autoclicker.android.model.VolumeTriggerMode
import com.autoclicker.android.ui.MediaProjectionPermissionActivity
import com.autoclicker.android.util.AppUpdater
import com.autoclicker.android.util.BatteryGuard
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.Job
import kotlinx.coroutines.SupervisorJob
import kotlinx.coroutines.cancel
import kotlinx.coroutines.delay
import kotlinx.coroutines.isActive
import kotlinx.coroutines.launch
import kotlin.math.abs
import kotlin.math.hypot

class FloatingOverlayService : Service() {

    private lateinit var windowManager: WindowManager
    private val mainHandler = Handler(Looper.getMainLooper())
    private val serviceScope = CoroutineScope(SupervisorJob() + Dispatchers.Default)

    private var floatingBarView: View? = null
    private var floatingBarParams: WindowManager.LayoutParams? = null
    private var miniBubbleView: View? = null
    private var miniBubbleParams: WindowManager.LayoutParams? = null
    private var quickSettingsView: View? = null
    private var quickSettingsParams: WindowManager.LayoutParams? = null
    private var viewQuickPixelSwatch: View? = null
    private var tvQuickPixelHex: TextView? = null
    private var countdownView: View? = null
    private var macroRecorderView: View? = null
    private var swipeArrowView: SwipeArrowOverlayView? = null
    private val targetViews = mutableListOf<Pair<TargetPoint, View>>()
    private val swipeEndViews = mutableListOf<Pair<TargetPoint, View>>()

    private var batteryGuard: BatteryGuard? = null
    private var pixelScanner: PixelColorScanner? = null
    private var pixelWatchJob: Job? = null
    private var pixelPickJob: Job? = null
    @Volatile
    private var pixelScanGeneration: Long = 0L

    private var isCollapsed = false
    private var isMinimizedToBubble = false
    private var isTargetsLocked = false
    private var isAutoRunning = false
    private var isHiddenByWhitelist = false
    @Volatile
    private var isPixelScanning = false

    private var tvPlayPause: TextView? = null
    private var tvBurstTrigger: TextView? = null
    private var tvLockTargets: TextView? = null
    private var tvPixelTrigger: TextView? = null
    private var tvRecordMacro: TextView? = null
    private var controlsContainer: LinearLayout? = null

    override fun onBind(intent: Intent?): IBinder? = null

    override fun onCreate() {
        super.onCreate()
        isServiceRunning = true
        windowManager = getSystemService(Context.WINDOW_SERVICE) as WindowManager
        startForegroundNotification(includeMediaProjection = false)
        setupSwipeArrowOverlay()
        setupFloatingBar()
        setupMiniBubble()
        syncTargetsFromConfig()

        batteryGuard = BatteryGuard(this) { reason ->
            if (!PresetRepository.activeConfig.batteryGuardEnabled) return@BatteryGuard
            mainHandler.post {
                val wasActive = isAutoRunning || isPixelScanning ||
                    (AutoClickAccessibilityService.instance?.isRunning == true)
                stopAllActiveTasks()
                if (wasActive) {
                    Toast.makeText(this, "🔋 $reason", Toast.LENGTH_LONG).show()
                }
            }
        }.also { it.start() }

        AutoClickAccessibilityService.onVolumeDownTrigger = { mode ->
            when (mode) {
                VolumeTriggerMode.TOGGLE_AUTO -> togglePlayPause()
                VolumeTriggerMode.BURST_CLICK -> fireBurstOnFirstTarget()
                VolumeTriggerMode.OFF -> Unit
            }
        }

        AutoClickAccessibilityService.onForegroundAppChanged = { pkg ->
            handleForegroundAppChanged(pkg)
        }
        AutoClickAccessibilityService.currentForegroundPackage?.let {
            handleForegroundAppChanged(it)
        }
    }

    override fun onStartCommand(intent: Intent?, flags: Int, startId: Int): Int {
        when (intent?.action) {
            ACTION_START_PIXEL_TRIGGER -> {
                val resultCode = intent.getIntExtra(EXTRA_MP_RESULT_CODE, Activity.RESULT_CANCELED)
                @Suppress("DEPRECATION")
                val mpData: Intent? = intent.getParcelableExtra(EXTRA_MP_DATA)
                if (resultCode == Activity.RESULT_OK && mpData != null) {
                    startPixelColorTrigger(resultCode, mpData)
                }
                return START_STICKY
            }
            ACTION_PICK_PIXEL_COLOR -> {
                val resultCode = intent.getIntExtra(EXTRA_MP_RESULT_CODE, Activity.RESULT_CANCELED)
                @Suppress("DEPRECATION")
                val mpData: Intent? = intent.getParcelableExtra(EXTRA_MP_DATA)
                if (resultCode == Activity.RESULT_OK && mpData != null) {
                    pickPixelColorOnceWithProjection(resultCode, mpData)
                }
                return START_STICKY
            }
        }

        updateBurstBadge()
        rebuildTargetOverlays()
        AutoClickAccessibilityService.currentForegroundPackage?.let {
            handleForegroundAppChanged(it)
        }
        return START_STICKY
    }

    override fun onConfigurationChanged(newConfig: Configuration) {
        super.onConfigurationChanged(newConfig)
        pixelScanner?.resizeIfNeeded()
        refreshSwipeArrows()
    }

    override fun onDestroy() {
        batteryGuard?.stop()
        batteryGuard = null
        pixelPickJob?.cancel()
        pixelPickJob = null
        stopAllActiveTasks(updateNotification = false)
        closeMacroRecorderOverlay()
        serviceScope.cancel()
        AutoClickAccessibilityService.onVolumeDownTrigger = null
        AutoClickAccessibilityService.onForegroundAppChanged = null
        removeAllOverlays()
        isServiceRunning = false
        super.onDestroy()
    }

    private fun startForegroundNotification(includeMediaProjection: Boolean) {
        val channelId = "autoclick_overlay_channel"
        val nm = getSystemService(Context.NOTIFICATION_SERVICE) as NotificationManager
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.O) {
            val channel = NotificationChannel(
                channelId,
                "AutoClicker Floating Control",
                NotificationManager.IMPORTANCE_LOW
            )
            nm.createNotificationChannel(channel)
        }
        val contentText = if (includeMediaProjection) {
            "Đang bật mắt quét màu điểm ảnh & thanh điều khiển nổi"
        } else {
            "Thanh điều khiển nổi đang hiển thị trên màn hình"
        }
        val notification: Notification = NotificationCompat.Builder(this, channelId)
            .setContentTitle("AutoClicker Pro v${AppUpdater.CURRENT_VERSION} đang chạy")
            .setContentText(contentText)
            .setSmallIcon(R.drawable.ic_app_logo)
            .setOngoing(true)
            .build()

        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.UPSIDE_DOWN_CAKE) {
            val fgsType = if (includeMediaProjection) {
                ServiceInfo.FOREGROUND_SERVICE_TYPE_SPECIAL_USE or
                    ServiceInfo.FOREGROUND_SERVICE_TYPE_MEDIA_PROJECTION
            } else {
                ServiceInfo.FOREGROUND_SERVICE_TYPE_SPECIAL_USE
            }
            startForeground(NOTIFICATION_ID, notification, fgsType)
        } else if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.Q && includeMediaProjection) {
            startForeground(
                NOTIFICATION_ID,
                notification,
                ServiceInfo.FOREGROUND_SERVICE_TYPE_MEDIA_PROJECTION
            )
        } else {
            startForeground(NOTIFICATION_ID, notification)
        }
    }

    // --------------------------------------------------------- Coordinate & Overlay Flag Helpers (A1)
    private fun getRealScreenSize(): Pair<Int, Int> {
        return if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.R) {
            val bounds = windowManager.maximumWindowMetrics.bounds
            bounds.width().coerceAtLeast(1) to bounds.height().coerceAtLeast(1)
        } else {
            val dm = DisplayMetrics()
            @Suppress("DEPRECATION")
            windowManager.defaultDisplay.getRealMetrics(dm)
            dm.widthPixels.coerceAtLeast(1) to dm.heightPixels.coerceAtLeast(1)
        }
    }

    private fun createFullscreenOverlayFlags(touchable: Boolean, noLimits: Boolean): Int {
        var flags = WindowManager.LayoutParams.FLAG_NOT_FOCUSABLE or
            WindowManager.LayoutParams.FLAG_LAYOUT_IN_SCREEN
        if (noLimits) {
            flags = flags or WindowManager.LayoutParams.FLAG_LAYOUT_NO_LIMITS
        }
        if (!touchable) {
            flags = flags or WindowManager.LayoutParams.FLAG_NOT_TOUCHABLE
        }
        return flags
    }

    private fun applyFullscreenCutoutParams(params: WindowManager.LayoutParams) {
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.R) {
            params.fitInsetsTypes = 0
            params.layoutInDisplayCutoutMode =
                WindowManager.LayoutParams.LAYOUT_IN_DISPLAY_CUTOUT_MODE_ALWAYS
        } else if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.P) {
            params.layoutInDisplayCutoutMode =
                WindowManager.LayoutParams.LAYOUT_IN_DISPLAY_CUTOUT_MODE_SHORT_EDGES
        }
    }

    private fun syncPointsFromAttachedMarkers() {
        val loc = IntArray(2)
        targetViews.forEach { (pt, v) ->
            if (v.isAttachedToWindow && v.width > 0 && v.height > 0 && v.visibility == View.VISIBLE) {
                v.getLocationOnScreen(loc)
                pt.x = loc[0] + v.width / 2f
                pt.y = loc[1] + v.height / 2f
            }
        }
        swipeEndViews.forEach { (pt, v) ->
            if (v.isAttachedToWindow && v.width > 0 && v.height > 0 && v.visibility == View.VISIBLE) {
                v.getLocationOnScreen(loc)
                val endX = loc[0] + v.width / 2f
                val endY = loc[1] + v.height / 2f
                pt.swipeDx = endX - pt.x
                pt.swipeDy = endY - pt.y
            }
        }
    }

    private fun formatHexColor(r: Int, g: Int, b: Int): String =
        String.format("#%02X%02X%02X", r.coerceIn(0, 255), g.coerceIn(0, 255), b.coerceIn(0, 255))

    private fun setOverlaysHiddenForColorPick(hidden: Boolean) {
        if (hidden) {
            quickSettingsView?.visibility = View.INVISIBLE
            swipeArrowView?.visibility = View.INVISIBLE
            targetViews.forEach { (_, v) -> v.visibility = View.INVISIBLE }
            swipeEndViews.forEach { (_, v) -> v.visibility = View.INVISIBLE }
        } else {
            quickSettingsView?.visibility = View.VISIBLE
            if (isHiddenByWhitelist) {
                applyWhitelistVisibility(false)
            } else {
                applyTargetOverlayStates()
            }
        }
    }

    private fun showPickColorRequiredToast() {
        Toast.makeText(
            this,
            "🎨 Chưa lấy màu mẫu! Mở ⚙ Cài đặt nhanh → 🎯 Lấy màu #1 trước khi quét Khớp màu.",
            Toast.LENGTH_LONG
        ).show()
    }

    private fun updatePixelColorSwatchUi(r: Int, g: Int, b: Int, hasColor: Boolean = true) {
        val density = resources.displayMetrics.density
        if (!hasColor) {
            viewQuickPixelSwatch?.background = GradientDrawable().apply {
                shape = GradientDrawable.RECTANGLE
                cornerRadius = 6f * density
                setColor(Color.TRANSPARENT)
                setStroke((1f * density).toInt().coerceAtLeast(1), 0xFF64748B.toInt())
            }
            tvQuickPixelHex?.text = "Chưa lấy màu"
            return
        }
        viewQuickPixelSwatch?.background = GradientDrawable().apply {
            shape = GradientDrawable.RECTANGLE
            cornerRadius = 6f * density
            setColor(Color.rgb(r.coerceIn(0, 255), g.coerceIn(0, 255), b.coerceIn(0, 255)))
            setStroke((1f * density).toInt().coerceAtLeast(1), Color.WHITE)
        }
        tvQuickPixelHex?.text = formatHexColor(r, g, b)
    }

    // --------------------------------------------------------- Pixel Color Trigger (MediaProjection)
    private fun togglePixelTriggerButton() {
        if (isPixelScanning) {
            stopPixelColorTrigger()
            Toast.makeText(this, "Đã tắt mắt quét màu điểm ảnh.", Toast.LENGTH_SHORT).show()
            return
        }
        if (AutoClickAccessibilityService.instance == null) {
            Toast.makeText(this, "Vui lòng bật Dịch vụ Hỗ trợ (Accessibility) trước!", Toast.LENGTH_SHORT).show()
            return
        }
        val pxCfg = (PresetRepository.activeConfig.pixelTrigger ?: PixelTriggerConfig()).normalized()
        PresetRepository.activeConfig.pixelTrigger = pxCfg
        if (pxCfg.mode == PixelTriggerMode.MATCH_COLOR && !pxCfg.hasSampleColor()) {
            showPickColorRequiredToast()
            return
        }
        if (targetViews.isEmpty()) addNewTargetOverlay()
        val permIntent = Intent(this, MediaProjectionPermissionActivity::class.java).apply {
            addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)
            putExtra(MediaProjectionPermissionActivity.EXTRA_FORWARD_ACTION, ACTION_START_PIXEL_TRIGGER)
        }
        startActivity(permIntent)
    }

    private fun requestPickPixelColorAtFirstTarget() {
        if (targetViews.isEmpty()) addNewTargetOverlay()
        syncPointsFromAttachedMarkers()
        val activeScanner = pixelScanner
        if (activeScanner != null && activeScanner.isActive) {
            val target = PresetRepository.activeConfig.targets.firstOrNull() ?: return
            pixelPickJob?.cancel()
            pixelPickJob = serviceScope.launch {
                val sx = target.x.toInt()
                val sy = target.y.toInt()
                mainHandler.post { setOverlaysHiddenForColorPick(true) }
                delay(150L)
                var sampled: Triple<Int, Int, Int>? = null
                for (attempt in 0 until 8) {
                    sampled = activeScanner.samplePixelRgb(sx, sy)
                    if (sampled != null) break
                    delay(80L)
                }
                val result = sampled
                mainHandler.post {
                    setOverlaysHiddenForColorPick(false)
                    applyPickedPixelColor(result)
                }
            }
        } else {
            val permIntent = Intent(this, MediaProjectionPermissionActivity::class.java).apply {
                addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)
                putExtra(MediaProjectionPermissionActivity.EXTRA_FORWARD_ACTION, ACTION_PICK_PIXEL_COLOR)
            }
            startActivity(permIntent)
        }
    }

    private fun pickPixelColorOnceWithProjection(resultCode: Int, data: Intent) {
        if (targetViews.isEmpty()) addNewTargetOverlay()
        syncPointsFromAttachedMarkers()
        val target = PresetRepository.activeConfig.targets.firstOrNull() ?: return
        startForegroundNotification(includeMediaProjection = true)

        val mpMgr = getSystemService(Context.MEDIA_PROJECTION_SERVICE) as MediaProjectionManager
        val projection = runCatching { mpMgr.getMediaProjection(resultCode, data) }.getOrNull()
        if (projection == null) {
            if (!isPixelScanning) {
                runCatching { startForegroundNotification(includeMediaProjection = false) }
            }
            Toast.makeText(this, "Không thể lấy màu (MediaProjection thất bại).", Toast.LENGTH_SHORT).show()
            return
        }

        val tempScanner = PixelColorScanner(this, projection)
        tempScanner.start()
        val sx = target.x.toInt()
        val sy = target.y.toInt()

        pixelPickJob?.cancel()
        pixelPickJob = serviceScope.launch {
            mainHandler.post { setOverlaysHiddenForColorPick(true) }
            delay(200L)
            var sampled: Triple<Int, Int, Int>? = null
            try {
                for (attempt in 0 until 10) {
                    sampled = tempScanner.samplePixelRgb(sx, sy)
                    if (sampled != null) break
                    delay(80L)
                }
            } finally {
                tempScanner.stop()
            }
            val result = sampled
            mainHandler.post {
                if (!isPixelScanning) {
                    runCatching { startForegroundNotification(includeMediaProjection = false) }
                }
                setOverlaysHiddenForColorPick(false)
                applyPickedPixelColor(result)
            }
        }
    }

    private fun applyPickedPixelColor(rgb: Triple<Int, Int, Int>?) {
        if (rgb == null) {
            Toast.makeText(this, "Không đọc được màu tại Tâm #1. Hãy thử lại!", Toast.LENGTH_SHORT).show()
            return
        }
        val cfg = PresetRepository.activeConfig
        val px = (cfg.pixelTrigger ?: PixelTriggerConfig()).also { cfg.pixelTrigger = it }
        px.targetR = rgb.first.coerceIn(0, 255)
        px.targetG = rgb.second.coerceIn(0, 255)
        px.targetB = rgb.third.coerceIn(0, 255)
        px.colorConfigured = true
        px.colorPicked = true
        PresetRepository.updateConfig(cfg, this)
        updatePixelColorSwatchUi(px.targetR, px.targetG, px.targetB, hasColor = true)
        Toast.makeText(
            this,
            "🎨 Đã lấy màu Tâm #1: ${formatHexColor(px.targetR, px.targetG, px.targetB)}",
            Toast.LENGTH_SHORT
        ).show()
    }

    private fun startPixelColorTrigger(resultCode: Int, data: Intent) {
        stopPixelColorTrigger(updateNotification = false)
        syncPointsFromAttachedMarkers()
        startForegroundNotification(includeMediaProjection = true)

        val mpMgr = getSystemService(Context.MEDIA_PROJECTION_SERVICE) as MediaProjectionManager
        val projection = runCatching { mpMgr.getMediaProjection(resultCode, data) }.getOrNull()
        if (projection == null) {
            runCatching { startForegroundNotification(includeMediaProjection = false) }
            Toast.makeText(this, "Không thể khởi tạo MediaProjection.", Toast.LENGTH_SHORT).show()
            return
        }

        val target = PresetRepository.activeConfig.targets.firstOrNull() ?: run {
            runCatching { projection.stop() }
            runCatching { startForegroundNotification(includeMediaProjection = false) }
            return
        }
        val pxCfg = (PresetRepository.activeConfig.pixelTrigger ?: PixelTriggerConfig()).normalized()
        PresetRepository.activeConfig.pixelTrigger = pxCfg
        if (pxCfg.mode == PixelTriggerMode.MATCH_COLOR && !pxCfg.hasSampleColor()) {
            runCatching { projection.stop() }
            runCatching { startForegroundNotification(includeMediaProjection = false) }
            showPickColorRequiredToast()
            return
        }
        val myGen = ++pixelScanGeneration

        val scanner = PixelColorScanner(this, projection) {
            mainHandler.post {
                if (pixelScanGeneration == myGen && isPixelScanning) {
                    stopPixelColorTrigger()
                    Toast.makeText(
                        this,
                        "⚠ Hệ thống đã dừng quyền quét màu màn hình.",
                        Toast.LENGTH_LONG
                    ).show()
                }
            }
        }
        scanner.start()
        pixelScanner = scanner
        isPixelScanning = true
        updatePixelButtonUi()
        updatePlayStateUi(isAutoRunning)

        val startMsg = if (pxCfg.mode == PixelTriggerMode.COLOR_CHANGED) {
            "🎨 Quét đổi màu tại Tâm #1 (${target.x.toInt()}, ${target.y.toInt()})"
        } else {
            val hex = formatHexColor(pxCfg.targetR, pxCfg.targetG, pxCfg.targetB)
            "🎨 Quét khớp màu $hex tại Tâm #1 (${target.x.toInt()}, ${target.y.toInt()})"
        }
        Toast.makeText(this, startMsg, Toast.LENGTH_SHORT).show()

        pixelWatchJob = serviceScope.launch {
            // Allow hollow scan ring (A2) to render before taking baseline frame
            delay(250L)
            var lastMode = pxCfg.mode
            var baseline: Triple<Int, Int, Int>? = null
            var wasMatching = false

            while (isActive && isPixelScanning && pixelScanGeneration == myGen) {
                val curCfg = PresetRepository.activeConfig.pixelTrigger ?: pxCfg
                val curTarget = PresetRepository.activeConfig.targets.firstOrNull() ?: break
                val curMode = curCfg.mode
                if (curMode == PixelTriggerMode.MATCH_COLOR && !curCfg.hasSampleColor()) {
                    mainHandler.post {
                        if (pixelScanGeneration == myGen && isPixelScanning) {
                            stopPixelColorTrigger()
                            showPickColorRequiredToast()
                        }
                    }
                    break
                }
                val curTol = curCfg.tolerance.coerceIn(0, 100)
                val targetRgb = Triple(curCfg.targetR, curCfg.targetG, curCfg.targetB)

                if (curMode != lastMode) {
                    baseline = null
                    wasMatching = false
                    lastMode = curMode
                }

                val cur = scanner.samplePixelRgb(curTarget.x.toInt(), curTarget.y.toInt())
                if (cur != null) {
                    if (baseline == null) {
                        baseline = cur
                        wasMatching = PixelColorScanner.rgbMatches(cur, targetRgb, curTol)
                        delay(50L)
                        continue
                    }

                    val triggered = when (curMode) {
                        PixelTriggerMode.COLOR_CHANGED -> !PixelColorScanner.rgbMatches(baseline, cur, curTol)
                        PixelTriggerMode.MATCH_COLOR -> {
                            val isMatch = PixelColorScanner.rgbMatches(cur, targetRgb, curTol)
                            val rising = isMatch && !wasMatching
                            wasMatching = isMatch
                            rising
                        }
                    }

                    if (triggered) {
                        val acc = AutoClickAccessibilityService.instance
                        if (acc != null && !acc.isRunning) {
                            if (curCfg.triggerBurst) {
                                acc.triggerBurst(
                                    PresetRepository.activeConfig,
                                    curTarget,
                                    skipCountdown = true
                                ) { running ->
                                    updatePlayStateUi(running)
                                }
                            } else {
                                acc.dispatchSingleTapAsync(curTarget.x, curTarget.y)
                            }
                        }
                        if (curMode == PixelTriggerMode.COLOR_CHANGED) {
                            baseline = cur
                        }
                        delay(180L)
                        continue
                    }
                }
                delay(50L)
            }
        }
    }

    private fun stopPixelColorTrigger(updateNotification: Boolean = true) {
        val wasScanning = isPixelScanning || pixelScanner != null
        pixelScanGeneration++
        isPixelScanning = false
        pixelWatchJob?.cancel()
        pixelWatchJob = null
        val scanner = pixelScanner
        pixelScanner = null
        scanner?.stop()
        updatePixelButtonUi()
        updatePlayStateUi(isAutoRunning)
        if (wasScanning && updateNotification) {
            runCatching { startForegroundNotification(includeMediaProjection = false) }
        }
    }

    private fun stopAllActiveTasks(updateNotification: Boolean = true) {
        stopPixelColorTrigger(updateNotification = updateNotification)
        AutoClickAccessibilityService.instance?.stopExecution { _ ->
            updatePlayStateUi(false)
        }
        hideCountdownOverlay()
        updatePlayStateUi(false)
    }

    private fun updatePixelButtonUi() {
        tvPixelTrigger?.setBackgroundResource(
            if (isPixelScanning) R.drawable.bg_floating_play_active else R.drawable.bg_floating_btn
        )
    }

    // --------------------------------------------------------- Live Macro Recorder Overlay
    @SuppressLint("InflateParams", "ClickableViewAccessibility")
    private fun startMacroRecorderOverlay() {
        if (macroRecorderView != null) {
            closeMacroRecorderOverlay()
            return
        }
        closeQuickSettingsPopup()
        stopAllActiveTasks()

        val view = LayoutInflater.from(this).inflate(R.layout.view_macro_recorder_overlay, null)
        macroRecorderView = view

        val tvStatus = view.findViewById<TextView>(R.id.tvMacroStatus)
        val btnDone = view.findViewById<TextView>(R.id.btnMacroDone)
        val btnCancel = view.findViewById<TextView>(R.id.btnMacroCancel)

        val recordedPoints = mutableListOf<TargetPoint>()
        var downX = 0f
        var downY = 0f
        var downTs = 0L
        var lastStepTs = 0L

        view.setOnTouchListener { _, event ->
            when (event.actionMasked) {
                MotionEvent.ACTION_DOWN -> {
                    downX = event.rawX
                    downY = event.rawY
                    downTs = SystemClock.elapsedRealtime()
                    true
                }
                MotionEvent.ACTION_UP -> {
                    val upX = event.rawX
                    val upY = event.rawY
                    val now = SystemClock.elapsedRealtime()
                    val dist = hypot((upX - downX).toDouble(), (upY - downY).toDouble())
                    val durMs = (now - downTs).coerceAtLeast(50L)

                    if (recordedPoints.isNotEmpty() && lastStepTs > 0L) {
                        recordedPoints.last().delayMs = (downTs - lastStepTs).coerceAtLeast(30L)
                    }
                    val nextId = recordedPoints.size + 1
                    val pt = when {
                        dist >= 28.0 -> TargetPoint(
                            id = nextId,
                            x = downX,
                            y = downY,
                            action = ActionType.SWIPE,
                            delayMs = 120L,
                            repeats = 1,
                            swipeDx = upX - downX,
                            swipeDy = upY - downY,
                            swipeDurationMs = durMs
                        )
                        durMs >= MACRO_LONG_PRESS_MS -> TargetPoint(
                            id = nextId,
                            x = downX,
                            y = downY,
                            action = ActionType.LONG_PRESS,
                            delayMs = 120L,
                            repeats = 1,
                            holdMs = durMs
                        )
                        else -> TargetPoint(
                            id = nextId,
                            x = upX,
                            y = upY,
                            action = ActionType.SINGLE_CLICK,
                            delayMs = 120L,
                            repeats = 1
                        )
                    }
                    recordedPoints.add(pt.normalized())
                    lastStepTs = now
                    tvStatus.text = "🔴 Đang ghi chạm/giữ/vuốt (${recordedPoints.size} bước)"
                    true
                }
                else -> true
            }
        }

        btnDone.setOnClickListener {
            closeMacroRecorderOverlay()
            if (recordedPoints.isEmpty()) {
                Toast.makeText(this, "Chưa ghi được thao tác nào.", Toast.LENGTH_SHORT).show()
                return@setOnClickListener
            }
            val cfg = PresetRepository.activeConfig
            if (cfg.targets.isNotEmpty()) {
                val dialog = AlertDialog.Builder(this, android.R.style.Theme_Material_Dialog_Alert)
                    .setTitle("Lưu kịch bản vừa ghi?")
                    .setMessage(
                        "Kịch bản hiện tại đang có ${cfg.targets.size} điểm. " +
                            "Bạn có muốn xóa kịch bản cũ và thay thế bằng ${recordedPoints.size} bước mới không?"
                    )
                    .setPositiveButton("Thay thế") { _, _ ->
                        cfg.targets.clear()
                        cfg.targets.addAll(recordedPoints)
                        PresetRepository.updateConfig(cfg, this)
                        rebuildTargetOverlays()
                        Toast.makeText(
                            this,
                            "✅ Đã lưu ${recordedPoints.size} bước mới — bấm ▶ để phát lại!",
                            Toast.LENGTH_SHORT
                        ).show()
                    }
                    .setNeutralButton("Nối thêm") { _, _ ->
                        cfg.targets.addAll(recordedPoints)
                        PresetRepository.updateConfig(cfg, this)
                        rebuildTargetOverlays()
                        Toast.makeText(
                            this,
                            "✅ Đã nối thêm ${recordedPoints.size} bước (tổng ${cfg.targets.size})!",
                            Toast.LENGTH_SHORT
                        ).show()
                    }
                    .setNegativeButton("Hủy", null)
                    .create()
                dialog.window?.setType(WindowManager.LayoutParams.TYPE_APPLICATION_OVERLAY)
                dialog.show()
            } else {
                cfg.targets.addAll(recordedPoints)
                PresetRepository.updateConfig(cfg, this)
                rebuildTargetOverlays()
                Toast.makeText(
                    this,
                    "✅ Đã ghi ${recordedPoints.size} bước vào kịch bản — bấm ▶ để phát lại!",
                    Toast.LENGTH_SHORT
                ).show()
            }
        }

        btnCancel.setOnClickListener {
            closeMacroRecorderOverlay()
        }

        val params = WindowManager.LayoutParams(
            WindowManager.LayoutParams.MATCH_PARENT,
            WindowManager.LayoutParams.MATCH_PARENT,
            WindowManager.LayoutParams.TYPE_APPLICATION_OVERLAY,
            createFullscreenOverlayFlags(touchable = true, noLimits = false),
            PixelFormat.TRANSLUCENT
        )
        applyFullscreenCutoutParams(params)
        windowManager.addView(view, params)
        tvRecordMacro?.setBackgroundResource(R.drawable.bg_floating_play_stopped)
    }

    private fun closeMacroRecorderOverlay() {
        macroRecorderView?.let { runCatching { windowManager.removeView(it) } }
        macroRecorderView = null
        tvRecordMacro?.setBackgroundResource(R.drawable.bg_floating_btn)
    }

    // --------------------------------------------------------- Countdown Overlay (0 - 60s)
    @SuppressLint("InflateParams")
    private fun updateCountdownOverlay(secondsLeft: Int) {
        if (secondsLeft <= 0) {
            hideCountdownOverlay()
            return
        }
        val view = countdownView ?: LayoutInflater.from(this).inflate(R.layout.view_countdown_overlay, null).also {
            countdownView = it
            val sizePx = (132 * resources.displayMetrics.density).toInt()
            val params = WindowManager.LayoutParams(
                sizePx,
                sizePx,
                WindowManager.LayoutParams.TYPE_APPLICATION_OVERLAY,
                WindowManager.LayoutParams.FLAG_NOT_FOCUSABLE or
                    WindowManager.LayoutParams.FLAG_NOT_TOUCHABLE,
                PixelFormat.TRANSLUCENT
            ).apply {
                gravity = Gravity.CENTER
            }
            runCatching { windowManager.addView(it, params) }
        }
        view.findViewById<TextView>(R.id.tvCountdownNumber)?.text = secondsLeft.toString()
    }

    private fun hideCountdownOverlay() {
        countdownView?.let { runCatching { windowManager.removeView(it) } }
        countdownView = null
    }

    // --------------------------------------------------------- Whitelist & Drag Helper
    private fun handleForegroundAppChanged(pkg: String) {
        val wl = PresetRepository.activeConfig.appWhitelist
        if (wl == null || !wl.enabled || wl.allowedPackages.isEmpty()) {
            if (isHiddenByWhitelist) {
                isHiddenByWhitelist = false
                applyWhitelistVisibility(true)
            }
            return
        }
        val allowed = pkg == packageName || wl.allowedPackages.contains(pkg)
        if (!allowed && !isHiddenByWhitelist) {
            isHiddenByWhitelist = true
            stopAllActiveTasks()
            closeQuickSettingsPopup()
            applyWhitelistVisibility(false)
        } else if (allowed && isHiddenByWhitelist) {
            isHiddenByWhitelist = false
            applyWhitelistVisibility(true)
        }
    }

    private fun applyWhitelistVisibility(visible: Boolean) {
        floatingBarView?.visibility = if (visible && !isMinimizedToBubble) View.VISIBLE else View.GONE
        miniBubbleView?.visibility = if (visible && isMinimizedToBubble) View.VISIBLE else View.GONE
        if (!visible) {
            swipeArrowView?.visibility = View.GONE
            targetViews.forEach { (_, v) -> v.visibility = View.GONE }
            swipeEndViews.forEach { (_, v) -> v.visibility = View.GONE }
        } else {
            applyTargetOverlayStates()
        }
    }

    @SuppressLint("ClickableViewAccessibility")
    private fun attachOverlayDragListener(
        handleView: View,
        overlayRoot: View,
        overlayParams: WindowManager.LayoutParams,
        onTap: (() -> Unit)? = null
    ) {
        var initialX = 0
        var initialY = 0
        var downX = 0f
        var downY = 0f
        var moved = false

        handleView.setOnTouchListener { _, event ->
            when (event.actionMasked) {
                MotionEvent.ACTION_DOWN -> {
                    initialX = overlayParams.x
                    initialY = overlayParams.y
                    downX = event.rawX
                    downY = event.rawY
                    moved = false
                    true
                }
                MotionEvent.ACTION_MOVE -> {
                    val dx = (event.rawX - downX).toInt()
                    val dy = (event.rawY - downY).toInt()
                    if (!moved && (abs(dx) >= DRAG_THRESHOLD_PX || abs(dy) >= DRAG_THRESHOLD_PX)) {
                        moved = true
                    }
                    if (moved) {
                        overlayParams.x = initialX + dx
                        overlayParams.y = initialY + dy
                        runCatching { windowManager.updateViewLayout(overlayRoot, overlayParams) }
                    }
                    true
                }
                MotionEvent.ACTION_UP -> {
                    if (!moved) {
                        onTap?.invoke()
                    }
                    true
                }
                else -> false
            }
        }
    }

    private fun setupSwipeArrowOverlay() {
        val arrow = SwipeArrowOverlayView(this)
        val params = WindowManager.LayoutParams(
            WindowManager.LayoutParams.MATCH_PARENT,
            WindowManager.LayoutParams.MATCH_PARENT,
            WindowManager.LayoutParams.TYPE_APPLICATION_OVERLAY,
            createFullscreenOverlayFlags(touchable = false, noLimits = false),
            PixelFormat.TRANSLUCENT
        )
        applyFullscreenCutoutParams(params)
        swipeArrowView = arrow
        windowManager.addView(arrow, params)
    }

    private fun refreshSwipeArrows() {
        swipeArrowView?.setTargets(PresetRepository.activeConfig.targets.toList())
    }

    @SuppressLint("InflateParams", "ClickableViewAccessibility")
    private fun setupFloatingBar() {
        val inflater = LayoutInflater.from(this)
        val view = inflater.inflate(R.layout.view_floating_bar, null)
        floatingBarView = view

        val params = WindowManager.LayoutParams(
            WindowManager.LayoutParams.WRAP_CONTENT,
            WindowManager.LayoutParams.WRAP_CONTENT,
            WindowManager.LayoutParams.TYPE_APPLICATION_OVERLAY,
            WindowManager.LayoutParams.FLAG_NOT_FOCUSABLE,
            PixelFormat.TRANSLUCENT
        ).apply {
            gravity = Gravity.TOP or Gravity.START
            x = 24
            y = 200
        }
        floatingBarParams = params

        val floatingRoot = view.findViewById<LinearLayout>(R.id.floatingRoot)
        val btnCollapse = view.findViewById<TextView>(R.id.btnCollapse)
        controlsContainer = view.findViewById(R.id.controlsContainer)
        tvPlayPause = view.findViewById(R.id.btnPlayPause)
        tvBurstTrigger = view.findViewById(R.id.btnBurstTrigger)
        tvRecordMacro = view.findViewById(R.id.btnRecordMacro)
        tvPixelTrigger = view.findViewById(R.id.btnPixelTrigger)
        val btnAdd = view.findViewById<TextView>(R.id.btnAddTarget)
        val btnRemove = view.findViewById<TextView>(R.id.btnRemoveTarget)
        tvLockTargets = view.findViewById(R.id.btnLockTargets)
        val btnQuickSettings = view.findViewById<TextView>(R.id.btnQuickSettings)
        val btnMinimize = view.findViewById<TextView>(R.id.btnMinimize)
        val btnClose = view.findViewById<TextView>(R.id.btnCloseOverlay)

        attachOverlayDragListener(floatingRoot, view, params, onTap = null)
        controlsContainer?.let { attachOverlayDragListener(it, view, params, onTap = null) }
        attachOverlayDragListener(btnCollapse, view, params) {
            isCollapsed = !isCollapsed
            controlsContainer?.visibility = if (isCollapsed) View.GONE else View.VISIBLE
        }

        tvPlayPause?.setOnClickListener { togglePlayPause() }
        tvBurstTrigger?.setOnClickListener { fireBurstOnFirstTarget() }
        tvBurstTrigger?.setOnLongClickListener {
            toggleQuickSettingsPopup()
            true
        }
        tvRecordMacro?.setOnClickListener { startMacroRecorderOverlay() }
        tvPixelTrigger?.setOnClickListener { togglePixelTriggerButton() }
        btnAdd.setOnClickListener { addNewTargetOverlay() }
        btnRemove.setOnClickListener { removeLastTargetOverlay() }
        tvLockTargets?.setOnClickListener { toggleLockTargets() }
        btnQuickSettings.setOnClickListener { toggleQuickSettingsPopup() }
        btnMinimize.setOnClickListener { minimizeToBubble() }
        btnClose.setOnClickListener { stopSelf() }

        updatePlayStateUi(false)
        updateBurstBadge()
        updateLockButtonUi()
        updatePixelButtonUi()
        windowManager.addView(view, params)
    }

    // --------------------------------------------------------- In-Overlay Quick Settings Popup
    private fun toggleQuickSettingsPopup() {
        if (quickSettingsView != null) {
            closeQuickSettingsPopup()
        } else {
            showQuickSettingsPopup()
        }
    }

    @SuppressLint("InflateParams", "ClickableViewAccessibility")
    private fun showQuickSettingsPopup() {
        if (quickSettingsView != null) return
        val view = LayoutInflater.from(this).inflate(R.layout.view_quick_settings_popup, null)
        quickSettingsView = view

        val dm = resources.displayMetrics
        val popupWidthPx = minOf(
            (QUICK_POPUP_WIDTH_DP * dm.density).toInt(),
            (dm.widthPixels - 24).coerceAtLeast(1)
        )
        val maxScrollHeightPx = (QUICK_POPUP_MAX_HEIGHT_DP * dm.density).toInt()

        val params = WindowManager.LayoutParams(
            popupWidthPx,
            WindowManager.LayoutParams.WRAP_CONTENT,
            WindowManager.LayoutParams.TYPE_APPLICATION_OVERLAY,
            WindowManager.LayoutParams.FLAG_NOT_FOCUSABLE,
            PixelFormat.TRANSLUCENT
        ).apply {
            gravity = Gravity.TOP or Gravity.START
            x = ((dm.widthPixels - popupWidthPx) / 2).coerceAtLeast(12)
            y = (dm.heightPixels / 6).coerceAtLeast(48)
        }
        quickSettingsParams = params

        val header = view.findViewById<LinearLayout>(R.id.quickPopupHeader)
        val scrollView = view.findViewById<ScrollView>(R.id.quickPopupScroll)
        val btnClose = view.findViewById<TextView>(R.id.btnQuickClose)
        val btnProfile1 = view.findViewById<TextView>(R.id.btnProfile1)
        val btnProfile2 = view.findViewById<TextView>(R.id.btnProfile2)
        val btnProfile3 = view.findViewById<TextView>(R.id.btnProfile3)
        val btn10 = view.findViewById<TextView>(R.id.btnQuickBurst10)
        val btn50 = view.findViewById<TextView>(R.id.btnQuickBurst50)
        val btn100 = view.findViewById<TextView>(R.id.btnQuickBurst100)
        val etCount = view.findViewById<EditText>(R.id.etQuickBurstCount)
        val btnDelayMinus5 = view.findViewById<TextView>(R.id.btnDelayMinus5)
        val btnDelayPlus5 = view.findViewById<TextView>(R.id.btnDelayPlus5)
        val etDelay = view.findViewById<EditText>(R.id.etQuickBurstDelay)
        val btnStopInfinite = view.findViewById<TextView>(R.id.btnStopInfinite)
        val btnStopCycles = view.findViewById<TextView>(R.id.btnStopCycles)
        val btnStopDuration = view.findViewById<TextView>(R.id.btnStopDuration)
        val tvStopLabel = view.findViewById<TextView>(R.id.tvQuickStopValueLabel)
        val etStopValue = view.findViewById<EditText>(R.id.etQuickStopValue)
        val btnPixelModeChanged = view.findViewById<TextView>(R.id.btnPixelModeChanged)
        val btnPixelModeMatch = view.findViewById<TextView>(R.id.btnPixelModeMatch)
        val swatchView = view.findViewById<View>(R.id.viewQuickPixelSwatch)
        val tvPixelHex = view.findViewById<TextView>(R.id.tvQuickPixelHex)
        val btnPickColor = view.findViewById<TextView>(R.id.btnQuickPickColor)
        val etPixelTolerance = view.findViewById<EditText>(R.id.etQuickPixelTolerance)
        val btnPixelActionTap = view.findViewById<TextView>(R.id.btnPixelActionTap)
        val btnPixelActionBurst = view.findViewById<TextView>(R.id.btnPixelActionBurst)
        val btnApply = view.findViewById<TextView>(R.id.btnQuickApply)

        viewQuickPixelSwatch = swatchView
        tvQuickPixelHex = tvPixelHex

        attachOverlayDragListener(header, view, params, onTap = null)

        scrollView.post {
            if (scrollView.height > maxScrollHeightPx) {
                val lp = scrollView.layoutParams
                lp.height = maxScrollHeightPx
                scrollView.layoutParams = lp
                scrollView.requestLayout()
            }
        }

        var selectedStopMode = PresetRepository.activeConfig.stopCondition.mode
        var selectedPixelMode = (PresetRepository.activeConfig.pixelTrigger ?: PixelTriggerConfig()).mode
        var selectedPixelBurst = (PresetRepository.activeConfig.pixelTrigger ?: PixelTriggerConfig()).triggerBurst

        fun updateProfileChipHighlights(activeIdx: Int) {
            val chips = listOf(btnProfile1 to 0, btnProfile2 to 1, btnProfile3 to 2)
            chips.forEach { (chip, idx) ->
                val active = idx == activeIdx
                if (active) {
                    chip.setBackgroundResource(R.drawable.bg_segmented_active)
                    chip.setTextColor(0xFFFFFFFF.toInt())
                } else {
                    chip.background = null
                    chip.setTextColor(getColor(R.color.text_secondary))
                }
            }
        }

        fun updateBurstChipHighlights(countVal: Int?) {
            val chips = listOf(btn10 to 10, btn50 to 50, btn100 to 100)
            chips.forEach { (chip, preset) ->
                val active = countVal == preset
                chip.setBackgroundResource(
                    if (active) R.drawable.bg_chip_selected else R.drawable.bg_chip_unselected
                )
                chip.setTextColor(if (active) 0xFFFFFFFF.toInt() else 0xFFF8FAFC.toInt())
            }
        }

        fun updatePixelModeChips(mode: PixelTriggerMode) {
            selectedPixelMode = mode
            val mapping = listOf(
                btnPixelModeChanged to PixelTriggerMode.COLOR_CHANGED,
                btnPixelModeMatch to PixelTriggerMode.MATCH_COLOR
            )
            mapping.forEach { (chip, m) ->
                val active = m == mode
                if (active) {
                    chip.setBackgroundResource(R.drawable.bg_segmented_active)
                    chip.setTextColor(0xFFFFFFFF.toInt())
                } else {
                    chip.background = null
                    chip.setTextColor(getColor(R.color.text_secondary))
                }
            }
        }

        fun updatePixelActionChips(triggerBurst: Boolean) {
            selectedPixelBurst = triggerBurst
            val mapping = listOf(
                btnPixelActionTap to false,
                btnPixelActionBurst to true
            )
            mapping.forEach { (chip, isBurst) ->
                val active = isBurst == triggerBurst
                if (active) {
                    chip.setBackgroundResource(R.drawable.bg_segmented_active)
                    chip.setTextColor(0xFFFFFFFF.toInt())
                } else {
                    chip.background = null
                    chip.setTextColor(getColor(R.color.text_secondary))
                }
            }
        }

        fun updateStopModeChips(mode: StopConditionType) {
            val cfg = PresetRepository.activeConfig
            selectedStopMode = mode
            val mapping = listOf(
                btnStopInfinite to StopConditionType.INFINITE,
                btnStopCycles to StopConditionType.CYCLES,
                btnStopDuration to StopConditionType.DURATION
            )
            mapping.forEach { (chip, m) ->
                val active = m == mode
                if (active) {
                    chip.setBackgroundResource(R.drawable.bg_segmented_active)
                    chip.setTextColor(0xFFFFFFFF.toInt())
                } else {
                    chip.background = null
                    chip.setTextColor(getColor(R.color.text_secondary))
                }
            }
            when (mode) {
                StopConditionType.INFINITE -> {
                    tvStopLabel.text = "Không giới hạn"
                    etStopValue.isEnabled = false
                    etStopValue.alpha = 0.4f
                    etStopValue.setText("")
                }
                StopConditionType.CYCLES -> {
                    tvStopLabel.text = "Số chu kỳ:"
                    etStopValue.isEnabled = true
                    etStopValue.alpha = 1.0f
                    etStopValue.setText(cfg.stopCondition.maxCycles.toString())
                }
                StopConditionType.DURATION -> {
                    tvStopLabel.text = "Số giây:"
                    etStopValue.isEnabled = true
                    etStopValue.alpha = 1.0f
                    etStopValue.setText(cfg.stopCondition.durationSeconds.toString())
                }
                StopConditionType.MAX_CLICKS -> {
                    tvStopLabel.text = "Tổng clicks:"
                    etStopValue.isEnabled = true
                    etStopValue.alpha = 1.0f
                    etStopValue.setText(cfg.stopCondition.maxClicks.toString())
                }
            }
        }

        fun bindActiveConfigToPopup() {
            val cfg = PresetRepository.activeConfig
            val px = (cfg.pixelTrigger ?: PixelTriggerConfig()).normalized().also { cfg.pixelTrigger = it }
            updateProfileChipHighlights(PresetRepository.activeProfileIndex)
            etCount.setText(cfg.burst.count.toString())
            etDelay.setText(cfg.burst.delayMs.toString())
            updateBurstChipHighlights(cfg.burst.count)
            updateStopModeChips(cfg.stopCondition.mode)
            updatePixelModeChips(px.mode)
            updatePixelActionChips(px.triggerBurst)
            etPixelTolerance.setText(px.tolerance.toString())
            updatePixelColorSwatchUi(px.targetR, px.targetG, px.targetB, px.hasSampleColor())
        }

        bindActiveConfigToPopup()

        etCount.addTextChangedListener(object : TextWatcher {
            override fun beforeTextChanged(s: CharSequence?, start: Int, count: Int, after: Int) = Unit
            override fun onTextChanged(s: CharSequence?, start: Int, before: Int, count: Int) = Unit
            override fun afterTextChanged(s: Editable?) {
                updateBurstChipHighlights(s?.toString()?.toIntOrNull())
            }
        })

        val editFields = listOf(etCount, etDelay, etStopValue, etPixelTolerance)
        editFields.forEach { et ->
            et.setOnTouchListener { v, event ->
                if (event.action == MotionEvent.ACTION_DOWN) {
                    setQuickPopupFocusable(true, v)
                }
                false
            }
            et.setOnEditorActionListener { v, actionId, _ ->
                if (actionId == EditorInfo.IME_ACTION_DONE) {
                    setQuickPopupFocusable(false, v)
                    true
                } else {
                    false
                }
            }
        }

        fun applyNow(closeAfter: Boolean) {
            val cfg = PresetRepository.activeConfig
            setQuickPopupFocusable(false, null)
            cfg.burst.count = (etCount.text.toString().toIntOrNull() ?: cfg.burst.count).coerceIn(1, 10000)
            cfg.burst.delayMs = (etDelay.text.toString().toLongOrNull() ?: cfg.burst.delayMs).coerceAtLeast(0L)
            cfg.stopCondition.mode = selectedStopMode
            val stopVal = etStopValue.text.toString().toLongOrNull()
            when {
                selectedStopMode == StopConditionType.CYCLES && stopVal != null ->
                    cfg.stopCondition.maxCycles = stopVal.toInt().coerceAtLeast(1)
                selectedStopMode == StopConditionType.DURATION && stopVal != null ->
                    cfg.stopCondition.durationSeconds = stopVal.coerceAtLeast(1L)
                selectedStopMode == StopConditionType.MAX_CLICKS && stopVal != null ->
                    cfg.stopCondition.maxClicks = stopVal.toInt().coerceAtLeast(1)
            }
            val px = (cfg.pixelTrigger ?: PixelTriggerConfig()).also { cfg.pixelTrigger = it }
            px.mode = selectedPixelMode
            px.triggerBurst = selectedPixelBurst
            px.tolerance = (etPixelTolerance.text.toString().toIntOrNull() ?: px.tolerance).coerceIn(0, 100)
            PresetRepository.updateConfig(cfg, this)
            updateBurstBadge()
            if (closeAfter) {
                closeQuickSettingsPopup()
                Toast.makeText(
                    this,
                    "Đã áp dụng: Burst ${cfg.burst.count}x • ${cfg.burst.delayMs}ms",
                    Toast.LENGTH_SHORT
                ).show()
            }
        }

        val profileSwitchers = listOf(btnProfile1 to 0, btnProfile2 to 1, btnProfile3 to 2)
        profileSwitchers.forEach { (chip, idx) ->
            chip.setOnClickListener {
                setQuickPopupFocusable(false, null)
                PresetRepository.switchProfile(idx, this)
                bindActiveConfigToPopup()
                rebuildTargetOverlays()
                updateBurstBadge()
                Toast.makeText(this, "Đã chuyển sang Profile P${idx + 1}", Toast.LENGTH_SHORT).show()
            }
        }

        btn10.setOnClickListener {
            etCount.setText("10")
            applyNow(false)
        }
        btn50.setOnClickListener {
            etCount.setText("50")
            applyNow(false)
        }
        btn100.setOnClickListener {
            etCount.setText("100")
            applyNow(false)
        }

        btnDelayMinus5.setOnClickListener {
            val cur = etDelay.text.toString().toLongOrNull() ?: PresetRepository.activeConfig.burst.delayMs
            val next = (cur - 5L).coerceAtLeast(0L)
            etDelay.setText(next.toString())
            applyNow(false)
        }
        btnDelayPlus5.setOnClickListener {
            val cur = etDelay.text.toString().toLongOrNull() ?: PresetRepository.activeConfig.burst.delayMs
            val next = cur + 5L
            etDelay.setText(next.toString())
            applyNow(false)
        }

        btnStopInfinite.setOnClickListener {
            setQuickPopupFocusable(false, null)
            updateStopModeChips(StopConditionType.INFINITE)
        }
        btnStopCycles.setOnClickListener {
            setQuickPopupFocusable(false, null)
            updateStopModeChips(StopConditionType.CYCLES)
        }
        btnStopDuration.setOnClickListener {
            setQuickPopupFocusable(false, null)
            updateStopModeChips(StopConditionType.DURATION)
        }

        btnPixelModeChanged.setOnClickListener {
            setQuickPopupFocusable(false, null)
            updatePixelModeChips(PixelTriggerMode.COLOR_CHANGED)
            applyNow(false)
        }
        btnPixelModeMatch.setOnClickListener {
            setQuickPopupFocusable(false, null)
            updatePixelModeChips(PixelTriggerMode.MATCH_COLOR)
            applyNow(false)
            if (isPixelScanning && !(PresetRepository.activeConfig.pixelTrigger?.hasSampleColor() == true)) {
                stopPixelColorTrigger()
                showPickColorRequiredToast()
            }
        }
        btnPixelActionTap.setOnClickListener {
            setQuickPopupFocusable(false, null)
            updatePixelActionChips(false)
            applyNow(false)
        }
        btnPixelActionBurst.setOnClickListener {
            setQuickPopupFocusable(false, null)
            updatePixelActionChips(true)
            applyNow(false)
        }
        btnPickColor.setOnClickListener {
            setQuickPopupFocusable(false, null)
            requestPickPixelColorAtFirstTarget()
        }

        btnApply.setOnClickListener { applyNow(true) }
        btnClose.setOnClickListener { closeQuickSettingsPopup() }

        windowManager.addView(view, params)
    }

    private fun setQuickPopupFocusable(focusable: Boolean, targetEdit: View?) {
        val view = quickSettingsView ?: return
        val params = quickSettingsParams ?: return
        val imm = getSystemService(Context.INPUT_METHOD_SERVICE) as InputMethodManager

        if (focusable) {
            if ((params.flags and WindowManager.LayoutParams.FLAG_NOT_FOCUSABLE) != 0) {
                params.flags = params.flags and WindowManager.LayoutParams.FLAG_NOT_FOCUSABLE.inv()
                runCatching { windowManager.updateViewLayout(view, params) }
            }
            targetEdit?.post {
                targetEdit.requestFocus()
                imm.showSoftInput(targetEdit, InputMethodManager.SHOW_IMPLICIT)
            }
        } else {
            val token = targetEdit?.windowToken ?: view.windowToken
            if (token != null) {
                imm.hideSoftInputFromWindow(token, 0)
            }
            if ((params.flags and WindowManager.LayoutParams.FLAG_NOT_FOCUSABLE) == 0) {
                params.flags = params.flags or WindowManager.LayoutParams.FLAG_NOT_FOCUSABLE
                runCatching { windowManager.updateViewLayout(view, params) }
            }
        }
    }

    private fun closeQuickSettingsPopup() {
        quickSettingsView?.let {
            setQuickPopupFocusable(false, null)
            runCatching { windowManager.removeView(it) }
        }
        quickSettingsView = null
        quickSettingsParams = null
        viewQuickPixelSwatch = null
        tvQuickPixelHex = null
    }

    // --------------------------------------------------------- Mini Floating Bubble (40dp x 40dp)
    @SuppressLint("InflateParams", "ClickableViewAccessibility")
    private fun setupMiniBubble() {
        val view = LayoutInflater.from(this).inflate(R.layout.view_mini_bubble, null)
        view.visibility = View.GONE
        miniBubbleView = view

        val bubbleSizePx = (MINI_BUBBLE_SIZE_DP * resources.displayMetrics.density).toInt()
        val params = WindowManager.LayoutParams(
            bubbleSizePx,
            bubbleSizePx,
            WindowManager.LayoutParams.TYPE_APPLICATION_OVERLAY,
            WindowManager.LayoutParams.FLAG_NOT_FOCUSABLE,
            PixelFormat.TRANSLUCENT
        ).apply {
            gravity = Gravity.TOP or Gravity.START
            x = 24
            y = 200
        }
        miniBubbleParams = params

        var initialX = 0
        var initialY = 0
        var downX = 0f
        var downY = 0f
        var moved = false
        var longPressTriggered = false

        val longPressRunnable = Runnable {
            if (!moved) {
                longPressTriggered = true
                fireBurstOnFirstTarget()
                Toast.makeText(
                    this,
                    "⚡ Burst ${PresetRepository.activeConfig.burst.count}x!",
                    Toast.LENGTH_SHORT
                ).show()
            }
        }

        view.setOnTouchListener { _, event ->
            when (event.actionMasked) {
                MotionEvent.ACTION_DOWN -> {
                    initialX = params.x
                    initialY = params.y
                    downX = event.rawX
                    downY = event.rawY
                    moved = false
                    longPressTriggered = false
                    mainHandler.postDelayed(longPressRunnable, MINI_BUBBLE_LONG_PRESS_MS)
                    true
                }
                MotionEvent.ACTION_MOVE -> {
                    val dx = (event.rawX - downX).toInt()
                    val dy = (event.rawY - downY).toInt()
                    if (!moved && (abs(dx) >= DRAG_THRESHOLD_PX || abs(dy) >= DRAG_THRESHOLD_PX)) {
                        moved = true
                        mainHandler.removeCallbacks(longPressRunnable)
                    }
                    if (moved) {
                        params.x = initialX + dx
                        params.y = initialY + dy
                        runCatching { windowManager.updateViewLayout(view, params) }
                    }
                    true
                }
                MotionEvent.ACTION_UP -> {
                    mainHandler.removeCallbacks(longPressRunnable)
                    if (!moved && !longPressTriggered) {
                        expandFromBubble()
                    }
                    true
                }
                MotionEvent.ACTION_CANCEL -> {
                    mainHandler.removeCallbacks(longPressRunnable)
                    true
                }
                else -> false
            }
        }

        windowManager.addView(view, params)
    }

    private fun minimizeToBubble() {
        closeQuickSettingsPopup()
        val bar = floatingBarView ?: return
        val barLp = floatingBarParams ?: return
        val bubble = miniBubbleView ?: return
        val bubbleLp = miniBubbleParams ?: return

        isMinimizedToBubble = true
        bubbleLp.x = barLp.x
        bubbleLp.y = barLp.y
        bar.visibility = View.GONE
        bubble.visibility = View.VISIBLE
        runCatching { windowManager.updateViewLayout(bubble, bubbleLp) }
    }

    private fun expandFromBubble() {
        val bar = floatingBarView ?: return
        val barLp = floatingBarParams ?: return
        val bubble = miniBubbleView ?: return
        val bubbleLp = miniBubbleParams ?: return

        isMinimizedToBubble = false
        barLp.x = bubbleLp.x
        barLp.y = bubbleLp.y
        bubble.visibility = View.GONE
        bar.visibility = View.VISIBLE
        runCatching { windowManager.updateViewLayout(bar, barLp) }
    }

    // --------------------------------------------------------- Lock, Play & Auto-Fade Targets
    private fun toggleLockTargets() {
        isTargetsLocked = !isTargetsLocked
        updateLockButtonUi()
        applyTargetOverlayStates()
        val msg = if (isTargetsLocked) "🔒 Đã khóa vị trí tâm ngắm" else "🔓 Đã mở khóa tâm ngắm"
        Toast.makeText(this, msg, Toast.LENGTH_SHORT).show()
    }

    private fun updateLockButtonUi() {
        tvLockTargets?.text = if (isTargetsLocked) "🔒" else "🔓"
        tvLockTargets?.setTextColor(
            getColor(if (isTargetsLocked) R.color.accent_amber else R.color.text_primary)
        )
    }

    private fun updateBurstBadge() {
        val count = PresetRepository.activeConfig.burst.count
        tvBurstTrigger?.text = if (count >= 1000) "⚡1K+" else "⚡$count"
    }

    private fun togglePlayPause() {
        val acc = AutoClickAccessibilityService.instance
        if (acc == null) {
            if (isPixelScanning || isAutoRunning) {
                stopAllActiveTasks()
                return
            }
            Toast.makeText(this, "Vui lòng bật Dịch vụ Hỗ trợ (Accessibility) trước!", Toast.LENGTH_SHORT).show()
            return
        }
        if (acc.isRunning || isAutoRunning || isPixelScanning) {
            stopAllActiveTasks()
        } else {
            closeQuickSettingsPopup()
            if (targetViews.isEmpty()) addNewTargetOverlay()
            syncPointsFromAttachedMarkers()
            acc.startLoop(
                config = PresetRepository.activeConfig,
                onCountdownTick = { sec -> updateCountdownOverlay(sec) },
                onStateChanged = { running -> updatePlayStateUi(running) }
            )
        }
    }

    private fun fireBurstOnFirstTarget() {
        val acc = AutoClickAccessibilityService.instance
        if (acc == null) {
            if (isPixelScanning || isAutoRunning) {
                stopAllActiveTasks()
                return
            }
            Toast.makeText(this, "Vui lòng bật Dịch vụ Hỗ trợ (Accessibility) trước!", Toast.LENGTH_SHORT).show()
            return
        }
        if (acc.isRunning || isAutoRunning || isPixelScanning) {
            stopAllActiveTasks()
            return
        }
        closeQuickSettingsPopup()
        if (targetViews.isEmpty()) addNewTargetOverlay()
        syncPointsFromAttachedMarkers()
        val firstTarget = PresetRepository.activeConfig.targets.firstOrNull() ?: return
        acc.triggerBurst(
            config = PresetRepository.activeConfig,
            targetPoint = firstTarget,
            onCountdownTick = { sec -> updateCountdownOverlay(sec) },
            onStateChanged = { running -> updatePlayStateUi(running) }
        )
    }

    private fun updatePlayStateUi(running: Boolean) {
        isAutoRunning = running
        val anyActive = isAutoRunning || isPixelScanning
        tvPlayPause?.text = if (anyActive) "❚❚" else "▶"
        tvPlayPause?.setBackgroundResource(
            if (anyActive) R.drawable.bg_floating_play_active else R.drawable.bg_floating_play_stopped
        )
        tvPlayPause?.setTextColor(Color.WHITE)
        applyTargetOverlayStates()
    }

    private fun applyTargetOverlayStates() {
        val passThrough = isAutoRunning || isTargetsLocked || isPixelScanning
        val targetAlpha = if (isAutoRunning) RUNNING_TARGET_ALPHA else 1.0f
        val targetSizePx = (TARGET_SIZE_DP * resources.displayMetrics.density).toInt()
        val firstPair = targetViews.firstOrNull()
        val firstPt = firstPair?.first

        if (isHiddenByWhitelist) {
            swipeArrowView?.visibility = View.GONE
        } else if (isPixelScanning) {
            swipeArrowView?.visibility = View.INVISIBLE
        } else {
            swipeArrowView?.visibility = View.VISIBLE
            swipeArrowView?.alpha = targetAlpha
        }

        targetViews.forEachIndexed { idx, (pt, markerView) ->
            val tvIndex = markerView.findViewById<TextView>(R.id.tvTargetIndex)
            if (isPixelScanning && idx == 0) {
                // Hollow ring with completely transparent center so pixel sampling never reads marker pixels (A2)
                markerView.setBackgroundResource(R.drawable.bg_target_marker_scan)
                tvIndex?.visibility = View.GONE
                markerView.alpha = if (isAutoRunning) RUNNING_TARGET_ALPHA else 0.85f
                markerView.visibility = if (isHiddenByWhitelist) View.GONE else View.VISIBLE
            } else {
                markerView.setBackgroundResource(R.drawable.bg_target_marker)
                tvIndex?.visibility = View.VISIBLE
                markerView.alpha = targetAlpha
                val overlapsFirst = isPixelScanning && firstPt != null &&
                    hypot((pt.x - firstPt.x).toDouble(), (pt.y - firstPt.y).toDouble()) < targetSizePx
                markerView.visibility = when {
                    isHiddenByWhitelist -> View.GONE
                    overlapsFirst -> View.INVISIBLE
                    else -> View.VISIBLE
                }
            }

            val lp = markerView.layoutParams as WindowManager.LayoutParams
            // Preserve FLAG_LAYOUT_IN_SCREEN / FLAG_LAYOUT_NO_LIMITS; only toggle FLAG_NOT_TOUCHABLE (A1, A4)
            lp.flags = if (passThrough) {
                lp.flags or WindowManager.LayoutParams.FLAG_NOT_TOUCHABLE
            } else {
                lp.flags and WindowManager.LayoutParams.FLAG_NOT_TOUCHABLE.inv()
            }
            runCatching { windowManager.updateViewLayout(markerView, lp) }
        }

        swipeEndViews.forEach { (pt, endView) ->
            endView.alpha = targetAlpha
            val endX = pt.x + pt.swipeDx
            val endY = pt.y + pt.swipeDy
            val overlapsFirst = isPixelScanning && firstPt != null &&
                hypot((endX - firstPt.x).toDouble(), (endY - firstPt.y).toDouble()) < targetSizePx
            endView.visibility = when {
                isHiddenByWhitelist -> View.GONE
                overlapsFirst -> View.INVISIBLE
                else -> View.VISIBLE
            }

            val lp = endView.layoutParams as WindowManager.LayoutParams
            lp.flags = if (passThrough) {
                lp.flags or WindowManager.LayoutParams.FLAG_NOT_TOUCHABLE
            } else {
                lp.flags and WindowManager.LayoutParams.FLAG_NOT_TOUCHABLE.inv()
            }
            runCatching { windowManager.updateViewLayout(endView, lp) }
        }
    }

    // --------------------------------------------------------- Target Overlays CRUD + Swipe B-Markers
    private fun clearTargetOverlays() {
        targetViews.forEach { (_, v) -> runCatching { windowManager.removeView(v) } }
        targetViews.clear()
        swipeEndViews.forEach { (_, v) -> runCatching { windowManager.removeView(v) } }
        swipeEndViews.clear()
    }

    private fun rebuildTargetOverlays() {
        clearTargetOverlays()
        syncTargetsFromConfig()
        if (isHiddenByWhitelist) {
            applyWhitelistVisibility(false)
        }
    }

    private fun syncTargetsFromConfig() {
        val cfg = PresetRepository.activeConfig
        if (cfg.targets.isEmpty()) {
            cfg.targets.add(TargetPoint(id = 1, x = 500f, y = 900f))
        }
        cfg.targets.forEach { point ->
            attachTargetMarkerView(point)
            if (point.action == ActionType.SWIPE) {
                attachSwipeEndMarkerView(point)
            }
        }
        refreshSwipeArrows()
        applyTargetOverlayStates()
    }

    private fun addNewTargetOverlay() {
        val cfg = PresetRepository.activeConfig
        val nextIndex = cfg.targets.size + 1
        val offset = ((nextIndex - 1) % 6) * 70f
        val point = TargetPoint(
            id = nextIndex,
            x = 420f + offset,
            y = 750f + offset
        )
        cfg.targets.add(point)
        PresetRepository.saveDefault(this)
        attachTargetMarkerView(point)
        if (point.action == ActionType.SWIPE) {
            attachSwipeEndMarkerView(point)
        }
        refreshSwipeArrows()
        applyTargetOverlayStates()
    }

    private fun removeLastTargetOverlay() {
        if (targetViews.isEmpty()) return
        val (point, view) = targetViews.removeAt(targetViews.lastIndex)
        runCatching { windowManager.removeView(view) }
        removeSwipeEndViewFor(point)
        PresetRepository.activeConfig.targets.remove(point)
        PresetRepository.saveDefault(this)
        refreshSwipeArrows()
    }

    private fun removeSpecificTarget(point: TargetPoint) {
        val idx = targetViews.indexOfFirst { it.first === point }
        if (idx < 0) return
        val (_, view) = targetViews.removeAt(idx)
        runCatching { windowManager.removeView(view) }
        removeSwipeEndViewFor(point)
        PresetRepository.activeConfig.targets.remove(point)
        targetViews.forEachIndexed { i, (pt, markerView) ->
            pt.id = i + 1
            markerView.findViewById<TextView>(R.id.tvTargetIndex)?.text = pt.id.toString()
        }
        swipeEndViews.forEach { (pt, endView) ->
            (endView as? TextView)?.text = "${pt.id}B"
        }
        PresetRepository.saveDefault(this)
        refreshSwipeArrows()
    }

    private fun removeSwipeEndViewFor(point: TargetPoint) {
        val iter = swipeEndViews.iterator()
        while (iter.hasNext()) {
            val (pt, view) = iter.next()
            if (pt === point) {
                runCatching { windowManager.removeView(view) }
                iter.remove()
            }
        }
    }

    @SuppressLint("InflateParams", "ClickableViewAccessibility")
    private fun attachTargetMarkerView(point: TargetPoint) {
        val markerView = LayoutInflater.from(this).inflate(R.layout.view_target_marker, null)
        markerView.elevation = 0f
        val tvIndex = markerView.findViewById<TextView>(R.id.tvTargetIndex)
        tvIndex.text = if (point.action == ActionType.SWIPE) "${point.id}A" else point.id.toString()

        val density = resources.displayMetrics.density
        val targetSizePx = (TARGET_SIZE_DP * density).toInt()
        val halfSizePx = targetSizePx / 2
        val bHalfPx = (SWIPE_END_SIZE_DP * density).toInt() / 2
        val touchable = !(isAutoRunning || isTargetsLocked || isPixelScanning)
        val params = WindowManager.LayoutParams(
            targetSizePx,
            targetSizePx,
            WindowManager.LayoutParams.TYPE_APPLICATION_OVERLAY,
            createFullscreenOverlayFlags(touchable = touchable, noLimits = true),
            PixelFormat.TRANSLUCENT
        ).apply {
            gravity = Gravity.TOP or Gravity.START
            x = (point.x - halfSizePx).toInt()
            y = (point.y - halfSizePx).toInt()
        }
        applyFullscreenCutoutParams(params)

        var initX = 0
        var initY = 0
        var offsetX = 0
        var offsetY = 0
        var downX = 0f
        var downY = 0f
        var moved = false
        val loc = IntArray(2)

        markerView.setOnTouchListener { _, event ->
            if (isTargetsLocked || isAutoRunning || isPixelScanning) return@setOnTouchListener false
            when (event.actionMasked) {
                MotionEvent.ACTION_DOWN -> {
                    initX = params.x
                    initY = params.y
                    if (markerView.isAttachedToWindow && markerView.width > 0 && markerView.height > 0) {
                        markerView.getLocationOnScreen(loc)
                        offsetX = loc[0] - params.x
                        offsetY = loc[1] - params.y
                    } else {
                        offsetX = 0
                        offsetY = 0
                    }
                    downX = event.rawX
                    downY = event.rawY
                    moved = false
                    true
                }
                MotionEvent.ACTION_MOVE -> {
                    val dx = (event.rawX - downX).toInt()
                    val dy = (event.rawY - downY).toInt()
                    if (!moved && (abs(dx) >= DRAG_THRESHOLD_PX || abs(dy) >= DRAG_THRESHOLD_PX)) {
                        moved = true
                    }
                    if (moved) {
                        val (screenW, screenH) = getRealScreenSize()
                        val minCx = 0f
                        val maxCx = screenW.toFloat()
                        val minCy = 0f
                        val maxCy = screenH.toFloat()
                        val targetCx = (initX + dx + offsetX + halfSizePx).toFloat().coerceIn(minCx, maxCx)
                        val targetCy = (initY + dy + offsetY + halfSizePx).toFloat().coerceIn(minCy, maxCy)
                        params.x = (targetCx - halfSizePx - offsetX).toInt()
                        params.y = (targetCy - halfSizePx - offsetY).toInt()
                        runCatching { windowManager.updateViewLayout(markerView, params) }
                        point.x = targetCx
                        point.y = targetCy
                        if (point.action == ActionType.SWIPE) {
                            swipeEndViews.firstOrNull { it.first === point }?.second?.let { endView ->
                                val endLp = endView.layoutParams as WindowManager.LayoutParams
                                val endOffsetX: Int
                                val endOffsetY: Int
                                if (endView.isAttachedToWindow && endView.width > 0 && endView.height > 0) {
                                    endView.getLocationOnScreen(loc)
                                    endOffsetX = loc[0] - endLp.x
                                    endOffsetY = loc[1] - endLp.y
                                } else {
                                    endOffsetX = 0
                                    endOffsetY = 0
                                }
                                endLp.x = (point.x + point.swipeDx - bHalfPx - endOffsetX).toInt()
                                endLp.y = (point.y + point.swipeDy - bHalfPx - endOffsetY).toInt()
                                runCatching { windowManager.updateViewLayout(endView, endLp) }
                            }
                            refreshSwipeArrows()
                        }
                    }
                    true
                }
                MotionEvent.ACTION_UP -> {
                    if (moved) {
                        markerView.post {
                            if (markerView.isAttachedToWindow && markerView.width > 0 && markerView.height > 0) {
                                markerView.getLocationOnScreen(loc)
                                point.x = loc[0] + markerView.width / 2f
                                point.y = loc[1] + markerView.height / 2f
                            }
                            PresetRepository.saveDefault(this)
                            refreshSwipeArrows()
                        }
                    } else {
                        showTargetEditDialog(point)
                    }
                    true
                }
                else -> false
            }
        }

        targetViews.add(point to markerView)
        windowManager.addView(markerView, params)
    }

    @SuppressLint("ClickableViewAccessibility")
    private fun attachSwipeEndMarkerView(point: TargetPoint) {
        val density = resources.displayMetrics.density
        val sizePx = (SWIPE_END_SIZE_DP * density).toInt()
        val halfPx = sizePx / 2

        val badge = TextView(this).apply {
            text = "${point.id}B"
            gravity = Gravity.CENTER
            textSize = 11f
            elevation = 0f
            setTextColor(Color.parseColor("#090D16"))
            typeface = android.graphics.Typeface.DEFAULT_BOLD
            background = GradientDrawable().apply {
                shape = GradientDrawable.OVAL
                setColor(Color.parseColor("#F59E0B"))
                setStroke((2f * density).toInt(), Color.WHITE)
            }
        }

        val touchable = !(isAutoRunning || isTargetsLocked || isPixelScanning)
        val params = WindowManager.LayoutParams(
            sizePx,
            sizePx,
            WindowManager.LayoutParams.TYPE_APPLICATION_OVERLAY,
            createFullscreenOverlayFlags(touchable = touchable, noLimits = true),
            PixelFormat.TRANSLUCENT
        ).apply {
            gravity = Gravity.TOP or Gravity.START
            x = (point.x + point.swipeDx - halfPx).toInt()
            y = (point.y + point.swipeDy - halfPx).toInt()
        }
        applyFullscreenCutoutParams(params)

        var initX = 0
        var initY = 0
        var offsetX = 0
        var offsetY = 0
        var downX = 0f
        var downY = 0f
        var moved = false
        val loc = IntArray(2)

        badge.setOnTouchListener { _, event ->
            if (isTargetsLocked || isAutoRunning || isPixelScanning) return@setOnTouchListener false
            when (event.actionMasked) {
                MotionEvent.ACTION_DOWN -> {
                    initX = params.x
                    initY = params.y
                    if (badge.isAttachedToWindow && badge.width > 0 && badge.height > 0) {
                        badge.getLocationOnScreen(loc)
                        offsetX = loc[0] - params.x
                        offsetY = loc[1] - params.y
                    } else {
                        offsetX = 0
                        offsetY = 0
                    }
                    downX = event.rawX
                    downY = event.rawY
                    moved = false
                    true
                }
                MotionEvent.ACTION_MOVE -> {
                    val dx = (event.rawX - downX).toInt()
                    val dy = (event.rawY - downY).toInt()
                    if (!moved && (abs(dx) >= DRAG_THRESHOLD_PX || abs(dy) >= DRAG_THRESHOLD_PX)) {
                        moved = true
                    }
                    if (moved) {
                        val (screenW, screenH) = getRealScreenSize()
                        val endCx = (initX + dx + offsetX + halfPx).toFloat().coerceIn(0f, screenW.toFloat())
                        val endCy = (initY + dy + offsetY + halfPx).toFloat().coerceIn(0f, screenH.toFloat())
                        params.x = (endCx - halfPx - offsetX).toInt()
                        params.y = (endCy - halfPx - offsetY).toInt()
                        runCatching { windowManager.updateViewLayout(badge, params) }
                        point.swipeDx = endCx - point.x
                        point.swipeDy = endCy - point.y
                        refreshSwipeArrows()
                    }
                    true
                }
                MotionEvent.ACTION_UP -> {
                    if (moved) {
                        badge.post {
                            if (badge.isAttachedToWindow && badge.width > 0 && badge.height > 0) {
                                badge.getLocationOnScreen(loc)
                                point.swipeDx = (loc[0] + badge.width / 2f) - point.x
                                point.swipeDy = (loc[1] + badge.height / 2f) - point.y
                            }
                            PresetRepository.saveDefault(this)
                            refreshSwipeArrows()
                        }
                    } else {
                        showTargetEditDialog(point)
                    }
                    true
                }
                else -> false
            }
        }

        swipeEndViews.add(point to badge)
        windowManager.addView(badge, params)
    }

    @SuppressLint("InflateParams")
    private fun showTargetEditDialog(point: TargetPoint) {
        val dialogView = LayoutInflater.from(this).inflate(R.layout.dialog_target_edit, null)
        val spAction = dialogView.findViewById<Spinner>(R.id.spActionType)
        val etDelay = dialogView.findViewById<EditText>(R.id.etTargetDelay)
        val etRepeats = dialogView.findViewById<EditText>(R.id.etTargetRepeats)
        val etHold = dialogView.findViewById<EditText>(R.id.etTargetHold)
        val etSwipeDx = dialogView.findViewById<EditText>(R.id.etSwipeDx)
        val etSwipeDy = dialogView.findViewById<EditText>(R.id.etSwipeDy)
        val etSwipeDur = dialogView.findViewById<EditText>(R.id.etSwipeDuration)

        val actions = ActionType.entries
        val adapter = ArrayAdapter(
            this,
            android.R.layout.simple_spinner_dropdown_item,
            actions.map { it.displayName }
        )
        spAction.adapter = adapter
        spAction.setSelection(actions.indexOf(point.action).coerceAtLeast(0))

        etDelay.setText(point.delayMs.toString())
        etRepeats.setText(point.repeats.toString())
        etHold.setText(point.holdMs.toString())
        etSwipeDx.setText(point.swipeDx.toInt().toString())
        etSwipeDy.setText(point.swipeDy.toInt().toString())
        etSwipeDur.setText(point.swipeDurationMs.toString())

        val dialog = AlertDialog.Builder(this, android.R.style.Theme_Material_Dialog_Alert)
            .setTitle("Cài đặt Tâm ngắm #${point.id}")
            .setView(dialogView)
            .setPositiveButton("Lưu") { _, _ ->
                point.action = actions[spAction.selectedItemPosition]
                point.delayMs = etDelay.text.toString().toLongOrNull() ?: point.delayMs
                point.repeats = etRepeats.text.toString().toIntOrNull() ?: point.repeats
                point.holdMs = etHold.text.toString().toLongOrNull() ?: point.holdMs
                point.swipeDx = etSwipeDx.text.toString().toFloatOrNull() ?: point.swipeDx
                point.swipeDy = etSwipeDy.text.toString().toFloatOrNull() ?: point.swipeDy
                point.swipeDurationMs = etSwipeDur.text.toString().toLongOrNull() ?: point.swipeDurationMs
                point.normalized()
                PresetRepository.saveDefault(this)
                rebuildTargetOverlays()
            }
            .setNeutralButton("Xóa điểm") { _, _ ->
                removeSpecificTarget(point)
            }
            .setNegativeButton("Hủy", null)
            .create()

        dialog.window?.setType(WindowManager.LayoutParams.TYPE_APPLICATION_OVERLAY)
        dialog.show()
    }

    private fun removeAllOverlays() {
        closeQuickSettingsPopup()
        closeMacroRecorderOverlay()
        hideCountdownOverlay()
        floatingBarView?.let { runCatching { windowManager.removeView(it) } }
        floatingBarView = null
        miniBubbleView?.let { runCatching { windowManager.removeView(it) } }
        miniBubbleView = null
        clearTargetOverlays()
        swipeArrowView?.let { runCatching { windowManager.removeView(it) } }
        swipeArrowView = null
    }

    companion object {
        const val ACTION_START_PIXEL_TRIGGER = "com.autoclicker.android.ACTION_START_PIXEL_TRIGGER"
        const val ACTION_PICK_PIXEL_COLOR = "com.autoclicker.android.ACTION_PICK_PIXEL_COLOR"
        const val EXTRA_MP_RESULT_CODE = "extra_mp_result_code"
        const val EXTRA_MP_DATA = "extra_mp_data"

        private const val NOTIFICATION_ID = 1042
        private const val TARGET_SIZE_DP = 48
        private const val SWIPE_END_SIZE_DP = 36
        private const val MINI_BUBBLE_SIZE_DP = 40
        private const val MINI_BUBBLE_LONG_PRESS_MS = 450L
        private const val MACRO_LONG_PRESS_MS = 500L
        private const val RUNNING_TARGET_ALPHA = 0.25f
        private const val DRAG_THRESHOLD_PX = 10
        private const val QUICK_POPUP_WIDTH_DP = 316
        private const val QUICK_POPUP_MAX_HEIGHT_DP = 460

        @Volatile
        var isServiceRunning: Boolean = false
            private set
    }
}
