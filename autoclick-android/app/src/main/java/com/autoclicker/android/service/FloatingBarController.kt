package com.autoclicker.android.service

import android.animation.ValueAnimator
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
import android.widget.ImageView
import android.widget.LinearLayout
import android.widget.TextView
import android.widget.Toast
import com.autoclicker.android.R
import com.autoclicker.android.data.PresetRepository
import kotlin.math.abs

/**
 * Manages the 48dp vector floating bar (with auto edge-snap, collapse animation, and running dim
 * that keeps Stop at full opacity), minimized bubble, and centered countdown overlay.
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
    private var floatingRootView: LinearLayout? = null
    private var floatingBarView: View? = null
    private var floatingBarParams: WindowManager.LayoutParams? = null
    private var miniBubbleView: View? = null
    private var miniBubbleParams: WindowManager.LayoutParams? = null
    private var countdownView: View? = null

    private var ivPlayPause: ImageView? = null
    private var btnBurstTrigger: View? = null
    private var tvBurstCountBadge: TextView? = null
    private var ivLockTargets: ImageView? = null
    private var ivPixelTrigger: ImageView? = null
    private var ivRecordMacro: ImageView? = null
    private var controlsContainer: LinearLayout? = null

    private var barSnapAnimator: ValueAnimator? = null
    private var bubbleSnapAnimator: ValueAnimator? = null
    private var isCollapsed = false
    private var isMinimizedToBubble = false
    private var isAnyActive = false

    fun attach() {
        setupFloatingBar()
        setupMiniBubble()
    }

    fun detach() {
        barSnapAnimator?.cancel()
        barSnapAnimator = null
        bubbleSnapAnimator?.cancel()
        bubbleSnapAnimator = null
        hideCountdownOverlay()
        floatingBarView?.let { runCatching { windowManager.removeView(it) } }
        floatingBarView = null
        floatingRootView = null
        floatingBarParams = null
        miniBubbleView?.let { runCatching { windowManager.removeView(it) } }
        miniBubbleView = null
        miniBubbleParams = null
        ivPlayPause = null
        btnBurstTrigger = null
        tvBurstCountBadge = null
        ivLockTargets = null
        ivPixelTrigger = null
        ivRecordMacro = null
        controlsContainer = null
    }

    fun onConfigurationChanged() {
        val bar = floatingBarView
        val barLp = floatingBarParams
        if (bar != null && barLp != null && bar.visibility == View.VISIBLE) {
            clampY(barLp, bar.height)
            snapBarToEdge(bar, barLp, animate = false)
        }
        val bubble = miniBubbleView
        val bubbleLp = miniBubbleParams
        if (bubble != null && bubbleLp != null && bubble.visibility == View.VISIBLE) {
            clampY(bubbleLp, bubble.height)
            snapBubbleToEdge(bubble, bubbleLp, animate = false)
        }
    }

    private fun edgeMarginPx(): Int = (EDGE_MARGIN_DP * context.resources.displayMetrics.density).toInt()

    private fun clampY(params: WindowManager.LayoutParams, viewHeight: Int) {
        val dm = context.resources.displayMetrics
        val margin = edgeMarginPx()
        val maxY = (dm.heightPixels - viewHeight.coerceAtLeast(1) - margin).coerceAtLeast(margin)
        params.y = params.y.coerceIn(margin, maxY)
    }

    private fun computeEdgeTargetX(params: WindowManager.LayoutParams, viewWidth: Int): Int {
        val dm = context.resources.displayMetrics
        val margin = edgeMarginPx()
        val effectiveWidth = if (viewWidth > 0) viewWidth else (60 * dm.density).toInt()
        val centerX = params.x + effectiveWidth / 2
        return if (centerX < dm.widthPixels / 2) {
            margin
        } else {
            (dm.widthPixels - effectiveWidth - margin).coerceAtLeast(margin)
        }
    }

    private fun snapBarToEdge(view: View, params: WindowManager.LayoutParams, animate: Boolean = true) {
        barSnapAnimator?.cancel()
        clampY(params, view.height)
        val targetX = computeEdgeTargetX(params, view.width)
        if (!animate) {
            params.x = targetX
            runCatching { windowManager.updateViewLayout(view, params) }
            return
        }
        barSnapAnimator = OverlayAnimHelper.snapToHorizontalEdge(view, params, windowManager, targetX)
    }

    private fun snapBubbleToEdge(view: View, params: WindowManager.LayoutParams, animate: Boolean = true) {
        bubbleSnapAnimator?.cancel()
        clampY(params, view.height)
        val targetX = computeEdgeTargetX(params, view.width)
        if (!animate) {
            params.x = targetX
            runCatching { windowManager.updateViewLayout(view, params) }
            return
        }
        bubbleSnapAnimator = OverlayAnimHelper.snapToHorizontalEdge(view, params, windowManager, targetX)
    }

    @SuppressLint("ClickableViewAccessibility")
    private fun attachSnappingDragListener(
        touchView: View,
        windowView: View,
        params: WindowManager.LayoutParams,
        isBubble: Boolean,
        onTap: (() -> Unit)?
    ) {
        var initialX = 0
        var initialY = 0
        var downX = 0f
        var downY = 0f
        var moved = false

        touchView.setOnTouchListener { _, event ->
            when (event.actionMasked) {
                MotionEvent.ACTION_DOWN -> {
                    if (isBubble) bubbleSnapAnimator?.cancel() else barSnapAnimator?.cancel()
                    initialX = params.x
                    initialY = params.y
                    downX = event.rawX
                    downY = event.rawY
                    moved = false
                    true
                }
                MotionEvent.ACTION_MOVE -> {
                    val dx = (event.rawX - downX).toInt()
                    val dy = (event.rawY - downY).toInt()
                    if (!moved && (abs(dx) >= OverlayWindowHelper.DRAG_THRESHOLD_PX || abs(dy) >= OverlayWindowHelper.DRAG_THRESHOLD_PX)) {
                        moved = true
                    }
                    if (moved) {
                        params.x = initialX + dx
                        params.y = initialY + dy
                        clampY(params, windowView.height)
                        runCatching { windowManager.updateViewLayout(windowView, params) }
                    }
                    true
                }
                MotionEvent.ACTION_UP -> {
                    if (!moved) {
                        onTap?.invoke()
                    } else {
                        if (isBubble) {
                            snapBubbleToEdge(windowView, params, animate = true)
                        } else {
                            snapBarToEdge(windowView, params, animate = true)
                        }
                    }
                    true
                }
                else -> false
            }
        }
    }

    @SuppressLint("InflateParams", "ClickableViewAccessibility")
    private fun setupFloatingBar() {
        val inflater = LayoutInflater.from(context)
        val view = inflater.inflate(R.layout.view_floating_bar, null)
        floatingBarView = view

        val margin = edgeMarginPx()
        val params = WindowManager.LayoutParams(
            WindowManager.LayoutParams.WRAP_CONTENT,
            WindowManager.LayoutParams.WRAP_CONTENT,
            WindowManager.LayoutParams.TYPE_APPLICATION_OVERLAY,
            WindowManager.LayoutParams.FLAG_NOT_FOCUSABLE,
            PixelFormat.TRANSLUCENT
        ).apply {
            gravity = Gravity.TOP or Gravity.START
            x = margin
            y = (160 * context.resources.displayMetrics.density).toInt()
        }
        floatingBarParams = params

        val floatingRoot = view.findViewById<LinearLayout>(R.id.floatingRoot)
        floatingRootView = floatingRoot
        val btnCollapse = view.findViewById<ImageView>(R.id.btnCollapse)
        controlsContainer = view.findViewById(R.id.controlsContainer)
        ivPlayPause = view.findViewById(R.id.btnPlayPause)
        btnBurstTrigger = view.findViewById(R.id.btnBurstTrigger)
        tvBurstCountBadge = view.findViewById(R.id.tvBurstCountBadge)
        ivRecordMacro = view.findViewById(R.id.btnRecordMacro)
        ivPixelTrigger = view.findViewById(R.id.btnPixelTrigger)
        val btnAdd = view.findViewById<ImageView>(R.id.btnAddTarget)
        val btnRemove = view.findViewById<ImageView>(R.id.btnRemoveTarget)
        ivLockTargets = view.findViewById(R.id.btnLockTargets)
        val btnQuickSettings = view.findViewById<ImageView>(R.id.btnQuickSettings)
        val btnMinimize = view.findViewById<ImageView>(R.id.btnMinimize)
        val btnClose = view.findViewById<ImageView>(R.id.btnCloseOverlay)

        attachSnappingDragListener(floatingRoot, view, params, isBubble = false, onTap = null)
        controlsContainer?.let {
            attachSnappingDragListener(it, view, params, isBubble = false, onTap = null)
        }
        attachSnappingDragListener(btnCollapse, view, params, isBubble = false) {
            toggleCollapsedAnimated()
        }

        ivPlayPause?.setOnClickListener { onPlayPauseClick() }
        btnBurstTrigger?.setOnClickListener { onBurstClick() }
        btnBurstTrigger?.setOnLongClickListener {
            onBurstLongClick()
            true
        }
        ivRecordMacro?.setOnClickListener { onRecordMacroClick() }
        ivPixelTrigger?.setOnClickListener { onPixelTriggerClick() }
        btnAdd.setOnClickListener { onAddTargetClick() }
        btnRemove.setOnClickListener { onRemoveTargetClick() }
        ivLockTargets?.setOnClickListener { onToggleLockClick() }
        btnQuickSettings.setOnClickListener { onQuickSettingsClick() }
        btnMinimize.setOnClickListener { minimizeToBubble() }
        btnClose.setOnClickListener { onCloseOverlayClick() }

        updatePlayStateUi(anyActive = false)
        updateBurstBadge()
        updateLockButtonUi(locked = false)
        updatePixelButtonUi(scanning = false)
        windowManager.addView(view, params)
    }

    private fun toggleCollapsedAnimated() {
        val cc = controlsContainer ?: return
        isCollapsed = !isCollapsed
        val targetAlpha = if (isAnyActive) OverlayAnimHelper.RUNNING_BAR_DIM_ALPHA else 1f
        val duration = OverlayAnimHelper.effectiveDuration(context, OverlayAnimHelper.SHORT_DURATION_MS)
        cc.animate().cancel()

        if (isCollapsed) {
            if (duration <= 0L) {
                cc.visibility = View.GONE
                return
            }
            cc.animate()
                .alpha(0f)
                .scaleY(0.88f)
                .setDuration(duration)
                .withEndAction {
                    if (isCollapsed) cc.visibility = View.GONE
                }
                .start()
        } else {
            cc.visibility = View.VISIBLE
            if (duration <= 0L) {
                cc.alpha = targetAlpha
                cc.scaleY = 1f
                return
            }
            cc.alpha = 0f
            cc.scaleY = 0.88f
            cc.animate()
                .alpha(targetAlpha)
                .scaleY(1f)
                .setDuration(duration)
                .start()
        }
    }

    @SuppressLint("InflateParams", "ClickableViewAccessibility")
    private fun setupMiniBubble() {
        val view = LayoutInflater.from(context).inflate(R.layout.view_mini_bubble, null)
        view.visibility = View.GONE
        miniBubbleView = view

        val bubbleSizePx = (MINI_BUBBLE_SIZE_DP * context.resources.displayMetrics.density).toInt()
        val margin = edgeMarginPx()
        val params = WindowManager.LayoutParams(
            bubbleSizePx,
            bubbleSizePx,
            WindowManager.LayoutParams.TYPE_APPLICATION_OVERLAY,
            WindowManager.LayoutParams.FLAG_NOT_FOCUSABLE,
            PixelFormat.TRANSLUCENT
        ).apply {
            gravity = Gravity.TOP or Gravity.START
            x = margin
            y = (160 * context.resources.displayMetrics.density).toInt()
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
                    "Burst ${PresetRepository.activeConfig.burst.count}x!",
                    Toast.LENGTH_SHORT
                ).show()
            }
        }

        view.setOnTouchListener { _, event ->
            when (event.actionMasked) {
                MotionEvent.ACTION_DOWN -> {
                    bubbleSnapAnimator?.cancel()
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
                        clampY(params, view.height)
                        runCatching { windowManager.updateViewLayout(view, params) }
                    }
                    true
                }
                MotionEvent.ACTION_UP -> {
                    mainHandler.removeCallbacks(longPressRunnable)
                    if (!moved && !longPressTriggered) {
                        expandFromBubble()
                    } else if (moved) {
                        snapBubbleToEdge(view, params, animate = true)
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
        snapBubbleToEdge(bubble, bubbleLp, animate = false)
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
        bar.post { snapBarToEdge(bar, barLp, animate = true) }
    }

    fun setWhitelistVisible(visible: Boolean) {
        floatingBarView?.visibility = if (visible && !isMinimizedToBubble) View.VISIBLE else View.GONE
        miniBubbleView?.visibility = if (visible && isMinimizedToBubble) View.VISIBLE else View.GONE
    }

    fun updatePlayStateUi(anyActive: Boolean) {
        isAnyActive = anyActive
        // Keep Stop button 100% opaque and unmistakable even while secondary tools dim
        ivPlayPause?.alpha = 1f
        ivPlayPause?.setImageResource(if (anyActive) R.drawable.ic_stop else R.drawable.ic_play)
        ivPlayPause?.setBackgroundResource(
            if (anyActive) R.drawable.bg_floating_play_active else R.drawable.bg_floating_play_stopped
        )
        ivPlayPause?.setColorFilter(
            if (anyActive) Color.WHITE else context.getColor(R.color.accent_cyan_text)
        )

        val dimAlpha = if (anyActive) OverlayAnimHelper.RUNNING_BAR_DIM_ALPHA else 1f
        val bgAlpha = if (anyActive) 96 else 235
        floatingRootView?.background?.mutate()?.alpha = bgAlpha
        controlsContainer?.let { cc ->
            if (cc.visibility == View.VISIBLE) {
                val dur = OverlayAnimHelper.effectiveDuration(context, OverlayAnimHelper.SHORT_DURATION_MS)
                cc.animate().cancel()
                if (dur <= 0L) cc.alpha = dimAlpha else cc.animate().alpha(dimAlpha).setDuration(dur).start()
            } else {
                cc.alpha = dimAlpha
            }
        }
    }

    fun updateBurstBadge() {
        val count = PresetRepository.activeConfig.burst.count
        tvBurstCountBadge?.text = if (count >= 1000) "1K+" else count.toString()
    }

    fun updateLockButtonUi(locked: Boolean) {
        ivLockTargets?.setImageResource(if (locked) R.drawable.ic_lock else R.drawable.ic_unlock)
        ivLockTargets?.setColorFilter(
            context.getColor(if (locked) R.color.accent_amber else R.color.text_primary)
        )
    }

    fun updatePixelButtonUi(scanning: Boolean) {
        ivPixelTrigger?.setBackgroundResource(
            if (scanning) R.drawable.bg_floating_play_active else R.drawable.bg_floating_btn
        )
        ivPixelTrigger?.setColorFilter(
            if (scanning) Color.WHITE else context.getColor(R.color.accent_cyan)
        )
    }

    fun updateRecordButtonUi(recording: Boolean) {
        ivRecordMacro?.setBackgroundResource(
            if (recording) R.drawable.bg_floating_play_active else R.drawable.bg_floating_btn
        )
        ivRecordMacro?.setColorFilter(
            if (recording) Color.WHITE else context.getColor(R.color.accent_red)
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
        private const val MINI_BUBBLE_SIZE_DP = 48
        private const val EDGE_MARGIN_DP = 8
        private const val MINI_BUBBLE_LONG_PRESS_MS = 450L
    }
}
