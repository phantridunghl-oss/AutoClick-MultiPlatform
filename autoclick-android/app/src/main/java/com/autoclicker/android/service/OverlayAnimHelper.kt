package com.autoclicker.android.service

import android.animation.ValueAnimator
import android.content.Context
import android.provider.Settings
import android.view.View
import android.view.WindowManager
import android.view.animation.DecelerateInterpolator

/**
 * Lightweight animation helper for Android overlay chrome (150-200ms).
 * Always respects the device's ANIMATOR_DURATION_SCALE accessibility setting.
 */
object OverlayAnimHelper {
    const val SHORT_DURATION_MS = 170L
    const val POPUP_DURATION_MS = 160L
    const val SNAP_DURATION_MS = 180L
    const val RUNNING_BAR_DIM_ALPHA = 0.35f

    private val decelerate = DecelerateInterpolator()

    fun getAnimatorScale(context: Context): Float {
        return runCatching {
            Settings.Global.getFloat(
                context.contentResolver,
                Settings.Global.ANIMATOR_DURATION_SCALE,
                1.0f
            )
        }.getOrDefault(1.0f)
    }

    fun effectiveDuration(context: Context, baseMs: Long): Long {
        val scale = getAnimatorScale(context)
        return if (scale <= 0f) 0L else (baseMs * scale).toLong().coerceAtLeast(0L)
    }

    fun animatePopupIn(view: View, durationMs: Long = POPUP_DURATION_MS) {
        view.animate().cancel()
        val effective = effectiveDuration(view.context, durationMs)
        if (effective <= 0L) {
            view.alpha = 1f
            view.scaleX = 1f
            view.scaleY = 1f
            return
        }
        view.alpha = 0f
        view.scaleX = 0.94f
        view.scaleY = 0.94f
        view.animate()
            .alpha(1f)
            .scaleX(1f)
            .scaleY(1f)
            .setDuration(effective)
            .setInterpolator(decelerate)
            .start()
    }

    fun animatePopupOut(view: View, durationMs: Long = POPUP_DURATION_MS, onEnd: () -> Unit) {
        view.animate().cancel()
        val effective = effectiveDuration(view.context, durationMs)
        if (effective <= 0L) {
            onEnd()
            return
        }
        view.animate()
            .alpha(0f)
            .scaleX(0.95f)
            .scaleY(0.95f)
            .setDuration(effective)
            .setInterpolator(decelerate)
            .withEndAction { onEnd() }
            .start()
    }

    fun snapToHorizontalEdge(
        view: View,
        params: WindowManager.LayoutParams,
        windowManager: WindowManager,
        targetX: Int,
        durationMs: Long = SNAP_DURATION_MS
    ): ValueAnimator? {
        val startX = params.x
        if (startX == targetX) return null
        val effective = effectiveDuration(view.context, durationMs)
        if (effective <= 0L) {
            params.x = targetX
            runCatching { windowManager.updateViewLayout(view, params) }
            return null
        }
        return ValueAnimator.ofInt(startX, targetX).apply {
            duration = effective
            interpolator = decelerate
            addUpdateListener { anim ->
                params.x = anim.animatedValue as Int
                runCatching { windowManager.updateViewLayout(view, params) }
            }
            start()
        }
    }
}
