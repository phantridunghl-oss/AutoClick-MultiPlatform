package com.autoclicker.android.service

import android.annotation.SuppressLint
import android.content.Context
import android.graphics.Color
import android.graphics.PixelFormat
import android.os.Handler
import android.view.Gravity
import android.view.LayoutInflater
import android.view.MotionEvent
import android.view.View
import android.view.WindowManager
import android.widget.LinearLayout
import android.widget.TextView
import android.widget.Toast
import com.autoclicker.android.R
import com.autoclicker.android.data.PresetRepository
import kotlin.math.abs

/**
 * Manages the floating control bar, minimized floating bubble, and centered countdown overlay.
 */
class FloatingBarController(
    private val context: Context,
    private val windowManager: WindowManager,
    private val mainHandler: Handler,
    private val onPlayPauseClick: () -> Unit,
    private val onBurstClick: () -> Unit,
    private val onBurstLongClick: () -> Unit,
    private val onRecordMacroClick: () -> Unit,
    private val onPixelTriggerClick: () -> Unit,
    private val onAddTargetClick: () -> Unit,
    private val onRemoveTargetClick: () -> Unit,
    private val onToggleLockClick: () -> Unit,
    private val onQuickSettingsClick: () -> Unit,
    private val onCloseOverlayClick: () -> Unit,
    private val onBeforeMinimize: () -> Unit
) {
    private var floatingBarView: View? = null
    private var floatingBarParams: WindowManager.LayoutParams? = null
    private var miniBubbleView: View? = null
    private var miniBubbleParams: WindowManager.LayoutParams? = null
    private var countdownView: View? = null

    private var tvPlayPause: TextView? = null
    private var tvBurstTrigger: TextView? = null
    private var tvLockTargets: TextView? = null
    private var tvPixelTrigger: TextView? = null
    private var tvRecordMacro: TextView? = null
    private var controlsContainer: LinearLayout? = null

    private var isCollapsed = false
    private var isMinimizedToBubble = false

    fun attach() {
        setupFloatingBar()
        setupMiniBubble()
    }

    fun detach() {
        hideCountdownOverlay()
        floatingBarView?.let { runCatching { windowManager.removeView(it) } }
        floatingBarView = null
        floatingBarParams = null
        miniBubbleView?.let { runCatching { windowManager.removeView(it) } }
        miniBubbleView = null
        miniBubbleParams = null
        tvPlayPause = null
        tvBurstTrigger = null
        tvLockTargets = null
        tvPixelTrigger = null
        tvRecordMacro = null
        controlsContainer = null
    }

    @SuppressLint("InflateParams", "ClickableViewAccessibility")
    private fun setupFloatingBar() {
        val inflater = LayoutInflater.from(context)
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

        OverlayWindowHelper.attachOverlayDragListener(windowManager, floatingRoot, view, params, onTap = null)
        controlsContainer?.let {
            OverlayWindowHelper.attachOverlayDragListener(windowManager, it, view, params, onTap = null)
        }
        OverlayWindowHelper.attachOverlayDragListener(windowManager, btnCollapse, view, params) {
            isCollapsed = !isCollapsed
            controlsContainer?.visibility = if (isCollapsed) View.GONE else View.VISIBLE
        }

        tvPlayPause?.setOnClickListener { onPlayPauseClick() }
        tvBurstTrigger?.setOnClickListener { onBurstClick() }
        tvBurstTrigger?.setOnLongClickListener {
            onBurstLongClick()
            true
        }
        tvRecordMacro?.setOnClickListener { onRecordMacroClick() }
        tvPixelTrigger?.setOnClickListener { onPixelTriggerClick() }
        btnAdd.setOnClickListener { onAddTargetClick() }
        btnRemove.setOnClickListener { onRemoveTargetClick() }
        tvLockTargets?.setOnClickListener { onToggleLockClick() }
        btnQuickSettings.setOnClickListener { onQuickSettingsClick() }
        btnMinimize.setOnClickListener { minimizeToBubble() }
        btnClose.setOnClickListener { onCloseOverlayClick() }

        updatePlayStateUi(anyActive = false)
        updateBurstBadge()
        updateLockButtonUi(locked = false)
        updatePixelButtonUi(scanning = false)
        windowManager.addView(view, params)
    }

    @SuppressLint("InflateParams", "ClickableViewAccessibility")
    private fun setupMiniBubble() {
        val view = LayoutInflater.from(context).inflate(R.layout.view_mini_bubble, null)
        view.visibility = View.GONE
        miniBubbleView = view

        val bubbleSizePx = (MINI_BUBBLE_SIZE_DP * context.resources.displayMetrics.density).toInt()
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
                onBurstClick()
                Toast.makeText(
                    context,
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
                    if (!moved && (abs(dx) >= OverlayWindowHelper.DRAG_THRESHOLD_PX || abs(dy) >= OverlayWindowHelper.DRAG_THRESHOLD_PX)) {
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

    fun minimizeToBubble() {
        onBeforeMinimize()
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

    fun expandFromBubble() {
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

    fun setWhitelistVisible(visible: Boolean) {
        floatingBarView?.visibility = if (visible && !isMinimizedToBubble) View.VISIBLE else View.GONE
        miniBubbleView?.visibility = if (visible && isMinimizedToBubble) View.VISIBLE else View.GONE
    }

    fun updatePlayStateUi(anyActive: Boolean) {
        tvPlayPause?.text = if (anyActive) "❚❚" else "▶"
        tvPlayPause?.setBackgroundResource(
            if (anyActive) R.drawable.bg_floating_play_active else R.drawable.bg_floating_play_stopped
        )
        tvPlayPause?.setTextColor(Color.WHITE)
    }

    fun updateBurstBadge() {
        val count = PresetRepository.activeConfig.burst.count
        tvBurstTrigger?.text = if (count >= 1000) "⚡1K+" else "⚡$count"
    }

    fun updateLockButtonUi(locked: Boolean) {
        tvLockTargets?.text = if (locked) "🔒" else "🔓"
        tvLockTargets?.setTextColor(
            context.getColor(if (locked) R.color.accent_amber else R.color.text_primary)
        )
    }

    fun updatePixelButtonUi(scanning: Boolean) {
        tvPixelTrigger?.setBackgroundResource(
            if (scanning) R.drawable.bg_floating_play_active else R.drawable.bg_floating_btn
        )
    }

    fun updateRecordButtonUi(recording: Boolean) {
        tvRecordMacro?.setBackgroundResource(
            if (recording) R.drawable.bg_floating_play_stopped else R.drawable.bg_floating_btn
        )
    }

    @SuppressLint("InflateParams")
    fun updateCountdownOverlay(secondsLeft: Int) {
        if (secondsLeft <= 0) {
            hideCountdownOverlay()
            return
        }
        val view = countdownView ?: LayoutInflater.from(context).inflate(R.layout.view_countdown_overlay, null).also {
            countdownView = it
            val sizePx = (132 * context.resources.displayMetrics.density).toInt()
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

    fun hideCountdownOverlay() {
        countdownView?.let { runCatching { windowManager.removeView(it) } }
        countdownView = null
    }

    companion object {
        private const val MINI_BUBBLE_SIZE_DP = 40
        private const val MINI_BUBBLE_LONG_PRESS_MS = 450L
    }
}
