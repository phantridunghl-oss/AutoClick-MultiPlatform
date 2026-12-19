package com.autoclicker.android.service

import android.content.Context
import android.graphics.Canvas
import android.graphics.Color
import android.graphics.DashPathEffect
import android.graphics.Paint
import android.graphics.Path
import android.view.View
import com.autoclicker.android.model.ActionType
import com.autoclicker.android.model.TargetPoint
import kotlin.math.atan2
import kotlin.math.cos
import kotlin.math.sin

class SwipeArrowOverlayView(context: Context) : View(context) {

    private val density = context.resources.displayMetrics.density
    private var targets: List<TargetPoint> = emptyList()
    private val screenLoc = IntArray(2)

    private val linePaint = Paint(Paint.ANTI_ALIAS_FLAG).apply {
        color = Color.parseColor("#F59E0B")
        strokeWidth = 3f * density
        style = Paint.Style.STROKE
        strokeCap = Paint.Cap.ROUND
        pathEffect = DashPathEffect(floatArrayOf(10f * density, 6f * density), 0f)
    }

    private val headPaint = Paint(Paint.ANTI_ALIAS_FLAG).apply {
        color = Color.parseColor("#F59E0B")
        style = Paint.Style.FILL
    }

    private val headPath = Path()

    fun setTargets(points: List<TargetPoint>) {
        targets = points
        invalidate()
    }

    override fun onDraw(canvas: Canvas) {
        super.onDraw(canvas)
        getLocationOnScreen(screenLoc)
        val ox = screenLoc[0].toFloat()
        val oy = screenLoc[1].toFloat()
        val arrowLen = 13f * density
        val arrowAngle = Math.toRadians(28.0)

        for (pt in targets) {
            if (pt.action != ActionType.SWIPE) continue
            val sx = pt.x - ox
            val sy = pt.y - oy
            val ex = pt.x + pt.swipeDx - ox
            val ey = pt.y + pt.swipeDy - oy

            canvas.drawLine(sx, sy, ex, ey, linePaint)

            val angle = atan2((ey - sy).toDouble(), (ex - sx).toDouble())
            val x1 = (ex - arrowLen * cos(angle - arrowAngle)).toFloat()
            val y1 = (ey - arrowLen * sin(angle - arrowAngle)).toFloat()
            val x2 = (ex - arrowLen * cos(angle + arrowAngle)).toFloat()
            val y2 = (ey - arrowLen * sin(angle + arrowAngle)).toFloat()

            headPath.reset()
            headPath.moveTo(ex, ey)
            headPath.lineTo(x1, y1)
            headPath.lineTo(x2, y2)
            headPath.close()
            canvas.drawPath(headPath, headPaint)
        }
    }
}
