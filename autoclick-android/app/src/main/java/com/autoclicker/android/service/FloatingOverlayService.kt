package com.autoclicker.android.service

import android.annotation.SuppressLint
import android.app.AlertDialog
import android.app.Notification
import android.app.NotificationChannel
import android.app.NotificationManager
import android.app.Service
import android.content.Context
import android.content.Intent
import android.content.pm.ServiceInfo
import android.graphics.Color
import android.graphics.PixelFormat
import android.graphics.drawable.GradientDrawable
import android.os.Build
import android.os.Handler
import android.os.IBinder
import android.os.Looper
import android.text.Editable
import android.text.TextWatcher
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
import com.autoclicker.android.model.StopConditionType
import com.autoclicker.android.model.TargetPoint
import com.autoclicker.android.model.VolumeTriggerMode
import com.autoclicker.android.util.AppUpdater
import kotlin.math.abs

class FloatingOverlayService : Service() {

    private lateinit var windowManager: WindowManager
    private val mainHandler = Handler(Looper.getMainLooper())

    private var floatingBarView: View? = null
    private var floatingBarParams: WindowManager.LayoutParams? = null
    private var miniBubbleView: View? = null
    private var miniBubbleParams: WindowManager.LayoutParams? = null
    private var quickSettingsView: View? = null
    private var quickSettingsParams: WindowManager.LayoutParams? = null
    private var swipeArrowView: SwipeArrowOverlayView? = null
    private val targetViews = mutableListOf<Pair<TargetPoint, View>>()
    private val swipeEndViews = mutableListOf<Pair<TargetPoint, View>>()

    private var isCollapsed = false
    private var isMinimizedToBubble = false
    private var isTargetsLocked = false
    private var isAutoRunning = false
    private var isHiddenByWhitelist = false

    private var tvPlayPause: TextView? = null
    private var tvBurstTrigger: TextView? = null
    private var tvLockTargets: TextView? = null
    private var controlsContainer: LinearLayout? = null

    override fun onBind(intent: Intent?): IBinder? = null

    override fun onCreate() {
        super.onCreate()
        isServiceRunning = true
        windowManager = getSystemService(Context.WINDOW_SERVICE) as WindowManager
        startForegroundNotification()
        setupSwipeArrowOverlay()
        setupFloatingBar()
        setupMiniBubble()
        syncTargetsFromConfig()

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
        updateBurstBadge()
        rebuildTargetOverlays()
        AutoClickAccessibilityService.currentForegroundPackage?.let {
            handleForegroundAppChanged(it)
        }
        return START_STICKY
    }

    override fun onDestroy() {
        AutoClickAccessibilityService.onVolumeDownTrigger = null
        AutoClickAccessibilityService.onForegroundAppChanged = null
        AutoClickAccessibilityService.instance?.stopExecution()
        removeAllOverlays()
        isServiceRunning = false
        super.onDestroy()
    }

    private fun startForegroundNotification() {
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
        val notification: Notification = NotificationCompat.Builder(this, channelId)
            .setContentTitle("AutoClicker Pro v${AppUpdater.CURRENT_VERSION} đang chạy")
            .setContentText("Thanh điều khiển nổi đang hiển thị trên màn hình")
            .setSmallIcon(R.drawable.ic_app_logo)
            .setOngoing(true)
            .build()

        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.UPSIDE_DOWN_CAKE) {
            startForeground(
                NOTIFICATION_ID,
                notification,
                ServiceInfo.FOREGROUND_SERVICE_TYPE_SPECIAL_USE
            )
        } else {
            startForeground(NOTIFICATION_ID, notification)
        }
    }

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
            AutoClickAccessibilityService.instance?.stopExecution { running ->
                updatePlayStateUi(running)
            }
            closeQuickSettingsPopup()
            applyWhitelistVisibility(false)
        } else if (allowed && isHiddenByWhitelist) {
            isHiddenByWhitelist = false
            applyWhitelistVisibility(true)
        }
    }

    private fun applyWhitelistVisibility(visible: Boolean) {
        val vis = if (visible) View.VISIBLE else View.GONE
        floatingBarView?.visibility = if (visible && !isMinimizedToBubble) View.VISIBLE else View.GONE
        miniBubbleView?.visibility = if (visible && isMinimizedToBubble) View.VISIBLE else View.GONE
        swipeArrowView?.visibility = vis
        targetViews.forEach { (_, v) -> v.visibility = vis }
        swipeEndViews.forEach { (_, v) -> v.visibility = vis }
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
            WindowManager.LayoutParams.FLAG_NOT_FOCUSABLE or
                WindowManager.LayoutParams.FLAG_NOT_TOUCHABLE or
                WindowManager.LayoutParams.FLAG_LAYOUT_IN_SCREEN,
            PixelFormat.TRANSLUCENT
        )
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
            y = 220
        }
        floatingBarParams = params

        val floatingRoot = view.findViewById<LinearLayout>(R.id.floatingRoot)
        val btnCollapse = view.findViewById<TextView>(R.id.btnCollapse)
        controlsContainer = view.findViewById(R.id.controlsContainer)
        tvPlayPause = view.findViewById(R.id.btnPlayPause)
        tvBurstTrigger = view.findViewById(R.id.btnBurstTrigger)
        val btnAdd = view.findViewById<TextView>(R.id.btnAddTarget)
        val btnRemove = view.findViewById<TextView>(R.id.btnRemoveTarget)
        tvLockTargets = view.findViewById(R.id.btnLockTargets)
        val btnQuickSettings = view.findViewById<TextView>(R.id.btnQuickSettings)
        val btnMinimize = view.findViewById<TextView>(R.id.btnMinimize)
        val btnClose = view.findViewById<TextView>(R.id.btnCloseOverlay)

        // Gắn kéo thả mượt lên cả khung nền LinearLayout gốc lẫn nút tay nắm trên cùng (☰)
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
        btnAdd.setOnClickListener { addNewTargetOverlay() }
        btnRemove.setOnClickListener { removeLastTargetOverlay() }
        tvLockTargets?.setOnClickListener { toggleLockTargets() }
        btnQuickSettings.setOnClickListener { toggleQuickSettingsPopup() }
        btnMinimize.setOnClickListener { minimizeToBubble() }
        btnClose.setOnClickListener { stopSelf() }

        updatePlayStateUi(false)
        updateBurstBadge()
        updateLockButtonUi()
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
        val btnApply = view.findViewById<TextView>(R.id.btnQuickApply)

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
            updateProfileChipHighlights(PresetRepository.activeProfileIndex)
            etCount.setText(cfg.burst.count.toString())
            etDelay.setText(cfg.burst.delayMs.toString())
            updateBurstChipHighlights(cfg.burst.count)
            updateStopModeChips(cfg.stopCondition.mode)
        }

        bindActiveConfigToPopup()

        etCount.addTextChangedListener(object : TextWatcher {
            override fun beforeTextChanged(s: CharSequence?, start: Int, count: Int, after: Int) = Unit
            override fun onTextChanged(s: CharSequence?, start: Int, before: Int, count: Int) = Unit
            override fun afterTextChanged(s: Editable?) {
                updateBurstChipHighlights(s?.toString()?.toIntOrNull())
            }
        })

        val editFields = listOf(etCount, etDelay, etStopValue)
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
            y = 220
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
            Toast.makeText(this, "Vui lòng bật Dịch vụ Hỗ trợ (Accessibility) trước!", Toast.LENGTH_SHORT).show()
            return
        }
        if (acc.isRunning) {
            acc.stopExecution { running -> updatePlayStateUi(running) }
        } else {
            closeQuickSettingsPopup()
            if (targetViews.isEmpty()) addNewTargetOverlay()
            acc.startLoop(PresetRepository.activeConfig) { running -> updatePlayStateUi(running) }
        }
    }

    private fun fireBurstOnFirstTarget() {
        val acc = AutoClickAccessibilityService.instance
        if (acc == null) {
            Toast.makeText(this, "Vui lòng bật Dịch vụ Hỗ trợ (Accessibility) trước!", Toast.LENGTH_SHORT).show()
            return
        }
        if (acc.isRunning) {
            acc.stopExecution { running -> updatePlayStateUi(running) }
            return
        }
        closeQuickSettingsPopup()
        if (targetViews.isEmpty()) addNewTargetOverlay()
        val firstTarget = PresetRepository.activeConfig.targets.firstOrNull() ?: return
        acc.triggerBurst(PresetRepository.activeConfig, firstTarget) { running ->
            updatePlayStateUi(running)
        }
    }

    private fun updatePlayStateUi(running: Boolean) {
        isAutoRunning = running
        tvPlayPause?.text = if (running) "❚❚" else "▶"
        tvPlayPause?.setBackgroundResource(
            if (running) R.drawable.bg_floating_play_active else R.drawable.bg_floating_play_stopped
        )
        tvPlayPause?.setTextColor(Color.WHITE)
        applyTargetOverlayStates()
    }

    private fun applyTargetOverlayStates() {
        val passThrough = isAutoRunning || isTargetsLocked
        val targetAlpha = if (isAutoRunning) RUNNING_TARGET_ALPHA else 1.0f

        swipeArrowView?.alpha = targetAlpha

        (targetViews + swipeEndViews).forEach { (_, markerView) ->
            markerView.alpha = targetAlpha
            val lp = markerView.layoutParams as WindowManager.LayoutParams
            lp.flags = if (passThrough) {
                WindowManager.LayoutParams.FLAG_NOT_FOCUSABLE or WindowManager.LayoutParams.FLAG_NOT_TOUCHABLE
            } else {
                WindowManager.LayoutParams.FLAG_NOT_FOCUSABLE
            }
            runCatching { windowManager.updateViewLayout(markerView, lp) }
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
        // Đánh lại số thứ tự 1, 2, 3... cho các tâm ngắm còn lại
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
        val tvIndex = markerView.findViewById<TextView>(R.id.tvTargetIndex)
        tvIndex.text = if (point.action == ActionType.SWIPE) "${point.id}A" else point.id.toString()

        // Ép cứng kích thước 48dp x 48dp trên WindowManager để tâm ngắm luôn tròn tuyệt đối
        val targetSizePx = (TARGET_SIZE_DP * resources.displayMetrics.density).toInt()
        val halfSizePx = targetSizePx / 2
        val params = WindowManager.LayoutParams(
            targetSizePx,
            targetSizePx,
            WindowManager.LayoutParams.TYPE_APPLICATION_OVERLAY,
            WindowManager.LayoutParams.FLAG_NOT_FOCUSABLE,
            PixelFormat.TRANSLUCENT
        ).apply {
            gravity = Gravity.TOP or Gravity.START
            x = (point.x - halfSizePx).toInt().coerceAtLeast(0)
            y = (point.y - halfSizePx).toInt().coerceAtLeast(0)
        }

        var initX = 0
        var initY = 0
        var downX = 0f
        var downY = 0f
        var moved = false

        markerView.setOnTouchListener { _, event ->
            if (isTargetsLocked || isAutoRunning) return@setOnTouchListener false
            when (event.actionMasked) {
                MotionEvent.ACTION_DOWN -> {
                    initX = params.x
                    initY = params.y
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
                        params.x = initX + dx
                        params.y = initY + dy
                        runCatching { windowManager.updateViewLayout(markerView, params) }
                        point.x = (params.x + halfSizePx).toFloat()
                        point.y = (params.y + halfSizePx).toFloat()
                        if (point.action == ActionType.SWIPE) {
                            refreshSwipeArrows()
                        }
                    }
                    true
                }
                MotionEvent.ACTION_UP -> {
                    if (moved) {
                        PresetRepository.saveDefault(this)
                        refreshSwipeArrows()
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
            setTextColor(Color.parseColor("#090D16"))
            typeface = android.graphics.Typeface.DEFAULT_BOLD
            background = GradientDrawable().apply {
                shape = GradientDrawable.OVAL
                setColor(Color.parseColor("#F59E0B"))
                setStroke((2f * density).toInt(), Color.WHITE)
            }
        }

        val params = WindowManager.LayoutParams(
            sizePx,
            sizePx,
            WindowManager.LayoutParams.TYPE_APPLICATION_OVERLAY,
            WindowManager.LayoutParams.FLAG_NOT_FOCUSABLE,
            PixelFormat.TRANSLUCENT
        ).apply {
            gravity = Gravity.TOP or Gravity.START
            x = (point.x + point.swipeDx - halfPx).toInt().coerceAtLeast(0)
            y = (point.y + point.swipeDy - halfPx).toInt().coerceAtLeast(0)
        }

        var initX = 0
        var initY = 0
        var downX = 0f
        var downY = 0f
        var moved = false

        badge.setOnTouchListener { _, event ->
            if (isTargetsLocked || isAutoRunning) return@setOnTouchListener false
            when (event.actionMasked) {
                MotionEvent.ACTION_DOWN -> {
                    initX = params.x
                    initY = params.y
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
                        params.x = initX + dx
                        params.y = initY + dy
                        runCatching { windowManager.updateViewLayout(badge, params) }
                        point.swipeDx = (params.x + halfPx) - point.x
                        point.swipeDy = (params.y + halfPx) - point.y
                        refreshSwipeArrows()
                    }
                    true
                }
                MotionEvent.ACTION_UP -> {
                    if (moved) {
                        PresetRepository.saveDefault(this)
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
        floatingBarView?.let { runCatching { windowManager.removeView(it) } }
        floatingBarView = null
        miniBubbleView?.let { runCatching { windowManager.removeView(it) } }
        miniBubbleView = null
        clearTargetOverlays()
        swipeArrowView?.let { runCatching { windowManager.removeView(it) } }
        swipeArrowView = null
    }

    companion object {
        private const val NOTIFICATION_ID = 1042
        private const val TARGET_SIZE_DP = 48
        private const val SWIPE_END_SIZE_DP = 36
        private const val MINI_BUBBLE_SIZE_DP = 40
        private const val MINI_BUBBLE_LONG_PRESS_MS = 450L
        private const val RUNNING_TARGET_ALPHA = 0.25f
        private const val DRAG_THRESHOLD_PX = 10
        private const val QUICK_POPUP_WIDTH_DP = 316
        private const val QUICK_POPUP_MAX_HEIGHT_DP = 460

        @Volatile
        var isServiceRunning: Boolean = false
            private set
    }
}
