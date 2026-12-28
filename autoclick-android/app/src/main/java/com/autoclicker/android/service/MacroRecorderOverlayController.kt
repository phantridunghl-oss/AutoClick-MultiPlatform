package com.autoclicker.android.service

import android.annotation.SuppressLint
import android.app.AlertDialog
import android.content.Context
import android.graphics.PixelFormat
import android.os.SystemClock
import android.view.LayoutInflater
import android.view.MotionEvent
import android.view.View
import android.view.WindowManager
import android.widget.TextView
import android.widget.Toast
import com.autoclicker.android.R
import com.autoclicker.android.data.PresetRepository
import com.autoclicker.android.model.ActionType
import com.autoclicker.android.model.TargetPoint
import kotlin.math.hypot

/**
 * Full-screen transparent overlay that records taps, long presses (>=500ms), and swipes into TargetPoints.
 */
class MacroRecorderOverlayController(
    private val context: Context,
    private val windowManager: WindowManager,
    private val onBeforeStart: () -> Unit,
    private val onRecordingStateChanged: (Boolean) -> Unit,
    private val onTargetsSaved: () -> Unit
) {
    private var macroRecorderView: View? = null

    val isRecording: Boolean
        get() = macroRecorderView != null

    @SuppressLint("InflateParams", "ClickableViewAccessibility")
    fun toggleOrStart() {
        if (macroRecorderView != null) {
            close()
            return
        }
        onBeforeStart()

        val view = LayoutInflater.from(context).inflate(R.layout.view_macro_recorder_overlay, null)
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
            close()
            if (recordedPoints.isEmpty()) {
                Toast.makeText(context, "Chưa ghi được thao tác nào.", Toast.LENGTH_SHORT).show()
                return@setOnClickListener
            }
            val cfg = PresetRepository.activeConfig
            if (cfg.targets.isNotEmpty()) {
                val dialog = AlertDialog.Builder(context, android.R.style.Theme_Material_Dialog_Alert)
                    .setTitle("Lưu kịch bản vừa ghi?")
                    .setMessage(
                        "Kịch bản hiện tại đang có ${cfg.targets.size} điểm. " +
                            "Bạn có muốn xóa kịch bản cũ và thay thế bằng ${recordedPoints.size} bước mới không?"
                    )
                    .setPositiveButton("Thay thế") { _, _ ->
                        cfg.targets.clear()
                        cfg.targets.addAll(recordedPoints)
                        PresetRepository.updateConfig(cfg, context)
                        onTargetsSaved()
                        Toast.makeText(
                            context,
                            "✅ Đã lưu ${recordedPoints.size} bước mới — bấm ▶ để phát lại!",
                            Toast.LENGTH_SHORT
                        ).show()
                    }
                    .setNeutralButton("Nối thêm") { _, _ ->
                        cfg.targets.addAll(recordedPoints)
                        PresetRepository.updateConfig(cfg, context)
                        onTargetsSaved()
                        Toast.makeText(
                            context,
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
                PresetRepository.updateConfig(cfg, context)
                onTargetsSaved()
                Toast.makeText(
                    context,
                    "✅ Đã ghi ${recordedPoints.size} bước vào kịch bản — bấm ▶ để phát lại!",
                    Toast.LENGTH_SHORT
                ).show()
            }
        }

        btnCancel.setOnClickListener {
            close()
        }

        val params = WindowManager.LayoutParams(
            WindowManager.LayoutParams.MATCH_PARENT,
            WindowManager.LayoutParams.MATCH_PARENT,
            WindowManager.LayoutParams.TYPE_APPLICATION_OVERLAY,
            OverlayWindowHelper.createFullscreenOverlayFlags(touchable = true, noLimits = false),
            PixelFormat.TRANSLUCENT
        )
        OverlayWindowHelper.applyFullscreenCutoutParams(params)
        windowManager.addView(view, params)
        onRecordingStateChanged(true)
    }

    fun close() {
        macroRecorderView?.let { runCatching { windowManager.removeView(it) } }
        macroRecorderView = null
        onRecordingStateChanged(false)
    }

    companion object {
        private const val MACRO_LONG_PRESS_MS = 500L
    }
}
