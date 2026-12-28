package com.autoclicker.android.service

import android.annotation.SuppressLint
import android.app.AlertDialog
import android.content.Context
import android.graphics.Color
import android.graphics.PixelFormat
import android.graphics.drawable.GradientDrawable
import android.view.Gravity
import android.view.LayoutInflater
import android.view.MotionEvent
import android.view.View
import android.view.WindowManager
import android.widget.ArrayAdapter
import android.widget.EditText
import android.widget.Spinner
import android.widget.TextView
import android.widget.Toast
import com.autoclicker.android.R
import com.autoclicker.android.data.PresetRepository
import com.autoclicker.android.model.ActionType
import com.autoclicker.android.model.TargetPoint
import kotlin.math.abs
import kotlin.math.hypot

/**
 * Manages target marker overlays, swipe B-end markers, swipe arrows, lock state, and edit dialog.
 * Preserves unified screen coordinate flags (A1), hollow scan ring (A2), and touch pass-through (A4).
 */
class TargetOverlayController(
    private val context: Context,
    private val windowManager: WindowManager,
    private val isAutoRunningProvider: () -> Boolean,
    private val isPixelScanningProvider: () -> Boolean,
    private val isHiddenByWhitelistProvider: () -> Boolean,
    private val onLockChanged: (Boolean) -> Unit
) {
    private var swipeArrowView: SwipeArrowOverlayView? = null
    private val targetViews = mutableListOf<Pair<TargetPoint, View>>()
    private val swipeEndViews = mutableListOf<Pair<TargetPoint, View>>()

    var isTargetsLocked: Boolean = false
        private set

    fun attachArrowOverlay() {
        val arrow = SwipeArrowOverlayView(context)
        val params = WindowManager.LayoutParams(
            WindowManager.LayoutParams.MATCH_PARENT,
            WindowManager.LayoutParams.MATCH_PARENT,
            WindowManager.LayoutParams.TYPE_APPLICATION_OVERLAY,
            OverlayWindowHelper.createFullscreenOverlayFlags(touchable = false, noLimits = false),
            PixelFormat.TRANSLUCENT
        )
        OverlayWindowHelper.applyFullscreenCutoutParams(params)
        swipeArrowView = arrow
        windowManager.addView(arrow, params)
    }

    fun detachAll() {
        clearTargetOverlays()
        swipeArrowView?.let { runCatching { windowManager.removeView(it) } }
        swipeArrowView = null
    }

    fun hasTargets(): Boolean = targetViews.isNotEmpty()

    fun ensureAtLeastOneTarget() {
        if (targetViews.isEmpty()) addNewTargetOverlay()
    }

    fun toggleLockTargets() {
        isTargetsLocked = !isTargetsLocked
        onLockChanged(isTargetsLocked)
        applyTargetOverlayStates()
        val msg = if (isTargetsLocked) "🔒 Đã khóa vị trí tâm ngắm" else "🔓 Đã mở khóa tâm ngắm"
        Toast.makeText(context, msg, Toast.LENGTH_SHORT).show()
    }

    fun syncPointsFromAttachedMarkers() {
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

    fun setHiddenForColorPick(hidden: Boolean) {
        if (hidden) {
            swipeArrowView?.visibility = View.INVISIBLE
            targetViews.forEach { (_, v) -> v.visibility = View.INVISIBLE }
            swipeEndViews.forEach { (_, v) -> v.visibility = View.INVISIBLE }
        } else if (isHiddenByWhitelistProvider()) {
            setWhitelistVisible(false)
        } else {
            applyTargetOverlayStates()
        }
    }

    fun setWhitelistVisible(visible: Boolean) {
        if (!visible) {
            swipeArrowView?.visibility = View.GONE
            targetViews.forEach { (_, v) -> v.visibility = View.GONE }
            swipeEndViews.forEach { (_, v) -> v.visibility = View.GONE }
        } else {
            applyTargetOverlayStates()
        }
    }

    fun refreshSwipeArrows() {
        swipeArrowView?.setTargets(PresetRepository.activeConfig.targets.toList())
    }

    fun applyTargetOverlayStates() {
        val isAutoRunning = isAutoRunningProvider()
        val isPixelScanning = isPixelScanningProvider()
        val isHiddenByWhitelist = isHiddenByWhitelistProvider()
        val passThrough = isAutoRunning || isTargetsLocked || isPixelScanning
        val targetAlpha = if (isAutoRunning) RUNNING_TARGET_ALPHA else 1.0f
        val targetSizePx = (TARGET_SIZE_DP * context.resources.displayMetrics.density).toInt()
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

    fun clearTargetOverlays() {
        targetViews.forEach { (_, v) -> runCatching { windowManager.removeView(v) } }
        targetViews.clear()
        swipeEndViews.forEach { (_, v) -> runCatching { windowManager.removeView(v) } }
        swipeEndViews.clear()
    }

    fun rebuildTargetOverlays() {
        clearTargetOverlays()
        syncTargetsFromConfig()
        if (isHiddenByWhitelistProvider()) {
            setWhitelistVisible(false)
        }
    }

    fun syncTargetsFromConfig() {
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

    fun addNewTargetOverlay() {
        val cfg = PresetRepository.activeConfig
        val nextIndex = cfg.targets.size + 1
        val offset = ((nextIndex - 1) % 6) * 70f
        val point = TargetPoint(
            id = nextIndex,
            x = 420f + offset,
            y = 750f + offset
        )
        cfg.targets.add(point)
        PresetRepository.saveDefault(context)
        attachTargetMarkerView(point)
        if (point.action == ActionType.SWIPE) {
            attachSwipeEndMarkerView(point)
        }
        refreshSwipeArrows()
        applyTargetOverlayStates()
    }

    fun removeLastTargetOverlay() {
        if (targetViews.isEmpty()) return
        val (point, view) = targetViews.removeAt(targetViews.lastIndex)
        runCatching { windowManager.removeView(view) }
        removeSwipeEndViewFor(point)
        PresetRepository.activeConfig.targets.remove(point)
        PresetRepository.saveDefault(context)
        refreshSwipeArrows()
    }

    fun removeSpecificTarget(point: TargetPoint) {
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
        PresetRepository.saveDefault(context)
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
        val markerView = LayoutInflater.from(context).inflate(R.layout.view_target_marker, null)
        markerView.elevation = 0f
        val tvIndex = markerView.findViewById<TextView>(R.id.tvTargetIndex)
        tvIndex.text = if (point.action == ActionType.SWIPE) "${point.id}A" else point.id.toString()

        val density = context.resources.displayMetrics.density
        val targetSizePx = (TARGET_SIZE_DP * density).toInt()
        val halfSizePx = targetSizePx / 2
        val bHalfPx = (SWIPE_END_SIZE_DP * density).toInt() / 2
        val touchable = !(isAutoRunningProvider() || isTargetsLocked || isPixelScanningProvider())
        val params = WindowManager.LayoutParams(
            targetSizePx,
            targetSizePx,
            WindowManager.LayoutParams.TYPE_APPLICATION_OVERLAY,
            OverlayWindowHelper.createFullscreenOverlayFlags(touchable = touchable, noLimits = true),
            PixelFormat.TRANSLUCENT
        ).apply {
            gravity = Gravity.TOP or Gravity.START
            x = (point.x - halfSizePx).toInt()
            y = (point.y - halfSizePx).toInt()
        }
        OverlayWindowHelper.applyFullscreenCutoutParams(params)

        var initX = 0
        var initY = 0
        var offsetX = 0
        var offsetY = 0
        var downX = 0f
        var downY = 0f
        var moved = false
        val loc = IntArray(2)

        markerView.setOnTouchListener { _, event ->
            if (isTargetsLocked || isAutoRunningProvider() || isPixelScanningProvider()) {
                return@setOnTouchListener false
            }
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
                    if (!moved && (abs(dx) >= OverlayWindowHelper.DRAG_THRESHOLD_PX || abs(dy) >= OverlayWindowHelper.DRAG_THRESHOLD_PX)) {
                        moved = true
                    }
                    if (moved) {
                        val (screenW, screenH) = OverlayWindowHelper.getRealScreenSize(windowManager)
                        val targetCx = (initX + dx + offsetX + halfSizePx).toFloat().coerceIn(0f, screenW.toFloat())
                        val targetCy = (initY + dy + offsetY + halfSizePx).toFloat().coerceIn(0f, screenH.toFloat())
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
                            PresetRepository.saveDefault(context)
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
        val density = context.resources.displayMetrics.density
        val sizePx = (SWIPE_END_SIZE_DP * density).toInt()
        val halfPx = sizePx / 2

        val badge = TextView(context).apply {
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

        val touchable = !(isAutoRunningProvider() || isTargetsLocked || isPixelScanningProvider())
        val params = WindowManager.LayoutParams(
            sizePx,
            sizePx,
            WindowManager.LayoutParams.TYPE_APPLICATION_OVERLAY,
            OverlayWindowHelper.createFullscreenOverlayFlags(touchable = touchable, noLimits = true),
            PixelFormat.TRANSLUCENT
        ).apply {
            gravity = Gravity.TOP or Gravity.START
            x = (point.x + point.swipeDx - halfPx).toInt()
            y = (point.y + point.swipeDy - halfPx).toInt()
        }
        OverlayWindowHelper.applyFullscreenCutoutParams(params)

        var initX = 0
        var initY = 0
        var offsetX = 0
        var offsetY = 0
        var downX = 0f
        var downY = 0f
        var moved = false
        val loc = IntArray(2)

        badge.setOnTouchListener { _, event ->
            if (isTargetsLocked || isAutoRunningProvider() || isPixelScanningProvider()) {
                return@setOnTouchListener false
            }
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
                    if (!moved && (abs(dx) >= OverlayWindowHelper.DRAG_THRESHOLD_PX || abs(dy) >= OverlayWindowHelper.DRAG_THRESHOLD_PX)) {
                        moved = true
                    }
                    if (moved) {
                        val (screenW, screenH) = OverlayWindowHelper.getRealScreenSize(windowManager)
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
                            PresetRepository.saveDefault(context)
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
    fun showTargetEditDialog(point: TargetPoint) {
        val dialogView = LayoutInflater.from(context).inflate(R.layout.dialog_target_edit, null)
        val spAction = dialogView.findViewById<Spinner>(R.id.spActionType)
        val etDelay = dialogView.findViewById<EditText>(R.id.etTargetDelay)
        val etRepeats = dialogView.findViewById<EditText>(R.id.etTargetRepeats)
        val etHold = dialogView.findViewById<EditText>(R.id.etTargetHold)
        val etSwipeDx = dialogView.findViewById<EditText>(R.id.etSwipeDx)
        val etSwipeDy = dialogView.findViewById<EditText>(R.id.etSwipeDy)
        val etSwipeDur = dialogView.findViewById<EditText>(R.id.etSwipeDuration)

        val actions = ActionType.entries
        val adapter = ArrayAdapter(
            context,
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

        val dialog = AlertDialog.Builder(context, android.R.style.Theme_Material_Dialog_Alert)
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
                PresetRepository.saveDefault(context)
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

    companion object {
        private const val TARGET_SIZE_DP = 48
        private const val SWIPE_END_SIZE_DP = 36
        private const val RUNNING_TARGET_ALPHA = 0.25f
    }
}
