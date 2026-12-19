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
import android.graphics.PixelFormat
import android.os.Build
import android.os.IBinder
import android.view.Gravity
import android.view.LayoutInflater
import android.view.MotionEvent
import android.view.View
import android.view.WindowManager
import android.widget.ArrayAdapter
import android.widget.EditText
import android.widget.LinearLayout
import android.widget.Spinner
import android.widget.TextView
import android.widget.Toast
import androidx.core.app.NotificationCompat
import com.autoclicker.android.R
import com.autoclicker.android.data.PresetRepository
import com.autoclicker.android.model.ActionType
import com.autoclicker.android.model.TargetPoint
import kotlin.math.abs

class FloatingOverlayService : Service() {

    private lateinit var windowManager: WindowManager
    private var floatingBarView: View? = null
    private var floatingBarParams: WindowManager.LayoutParams? = null
    private val targetViews = mutableListOf<Pair<TargetPoint, View>>()

    private var isCollapsed = false
    private var tvPlayPause: TextView? = null
    private var tvBurstTrigger: TextView? = null
    private var controlsContainer: LinearLayout? = null

    override fun onBind(intent: Intent?): IBinder? = null

    override fun onCreate() {
        super.onCreate()
        isServiceRunning = true
        windowManager = getSystemService(Context.WINDOW_SERVICE) as WindowManager
        startForegroundNotification()
        setupFloatingBar()
        syncTargetsFromConfig()
    }

    override fun onStartCommand(intent: Intent?, flags: Int, startId: Int): Int {
        updateBurstBadge()
        return START_STICKY
    }

    override fun onDestroy() {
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
            .setContentTitle("AutoClicker Pro đang chạy")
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
            y = 260
        }
        floatingBarParams = params

        val btnCollapse = view.findViewById<TextView>(R.id.btnCollapse)
        controlsContainer = view.findViewById(R.id.controlsContainer)
        tvPlayPause = view.findViewById(R.id.btnPlayPause)
        tvBurstTrigger = view.findViewById(R.id.btnBurstTrigger)
        val btnAdd = view.findViewById<TextView>(R.id.btnAddTarget)
        val btnRemove = view.findViewById<TextView>(R.id.btnRemoveTarget)
        val btnClose = view.findViewById<TextView>(R.id.btnCloseOverlay)

        // Drag floating bar via collapse handle
        var initialX = 0
        var initialY = 0
        var downX = 0f
        var downY = 0f
        var moved = false

        btnCollapse.setOnTouchListener { _, event ->
            when (event.action) {
                MotionEvent.ACTION_DOWN -> {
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
                    if (abs(dx) > 8 || abs(dy) > 8) {
                        moved = true
                        params.x = initialX + dx
                        params.y = initialY + dy
                        windowManager.updateViewLayout(view, params)
                    }
                    true
                }
                MotionEvent.ACTION_UP -> {
                    if (!moved) {
                        isCollapsed = !isCollapsed
                        controlsContainer?.visibility = if (isCollapsed) View.GONE else View.VISIBLE
                    }
                    true
                }
                else -> false
            }
        }

        tvPlayPause?.setOnClickListener { togglePlayPause() }
        tvBurstTrigger?.setOnClickListener { fireBurstOnFirstTarget() }
        btnAdd.setOnClickListener { addNewTargetOverlay() }
        btnRemove.setOnClickListener { removeLastTargetOverlay() }
        btnClose.setOnClickListener { stopSelf() }

        updateBurstBadge()
        windowManager.addView(view, params)
    }

    private fun updateBurstBadge() {
        val count = PresetRepository.activeConfig.burst.count
        tvBurstTrigger?.text = "⚡${count}x"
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
        if (targetViews.isEmpty()) addNewTargetOverlay()
        val firstTarget = PresetRepository.activeConfig.targets.firstOrNull() ?: return
        acc.triggerBurst(PresetRepository.activeConfig, firstTarget) { running ->
            updatePlayStateUi(running)
        }
    }

    private fun updatePlayStateUi(running: Boolean) {
        tvPlayPause?.text = if (running) "❚❚" else "▶"
        tvPlayPause?.setTextColor(
            getColor(if (running) R.color.accent_red else R.color.accent_green)
        )
        // Make target markers non-touchable while clicking so taps pass through to underlying app
        targetViews.forEach { (_, markerView) ->
            val lp = markerView.layoutParams as WindowManager.LayoutParams
            lp.flags = if (running) {
                WindowManager.LayoutParams.FLAG_NOT_FOCUSABLE or WindowManager.LayoutParams.FLAG_NOT_TOUCHABLE
            } else {
                WindowManager.LayoutParams.FLAG_NOT_FOCUSABLE
            }
            runCatching { windowManager.updateViewLayout(markerView, lp) }
        }
    }

    private fun syncTargetsFromConfig() {
        val cfg = PresetRepository.activeConfig
        if (cfg.targets.isEmpty()) {
            cfg.targets.add(TargetPoint(id = 1, x = 500f, y = 900f))
        }
        cfg.targets.forEach { point -> attachTargetMarkerView(point) }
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
    }

    private fun removeLastTargetOverlay() {
        if (targetViews.isEmpty()) return
        val (point, view) = targetViews.removeAt(targetViews.lastIndex)
        runCatching { windowManager.removeView(view) }
        PresetRepository.activeConfig.targets.remove(point)
        PresetRepository.saveDefault(this)
    }

    @SuppressLint("InflateParams", "ClickableViewAccessibility")
    private fun attachTargetMarkerView(point: TargetPoint) {
        val markerView = LayoutInflater.from(this).inflate(R.layout.view_target_marker, null)
        val tvIndex = markerView.findViewById<TextView>(R.id.tvTargetIndex)
        tvIndex.text = point.id.toString()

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
            when (event.action) {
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
                    if (abs(dx) > 6 || abs(dy) > 6) {
                        moved = true
                        params.x = initX + dx
                        params.y = initY + dy
                        windowManager.updateViewLayout(markerView, params)
                        point.x = (params.x + halfSizePx).toFloat()
                        point.y = (params.y + halfSizePx).toFloat()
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

        targetViews.add(point to markerView)
        windowManager.addView(markerView, params)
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
            }
            .setNegativeButton("Hủy", null)
            .create()

        dialog.window?.setType(WindowManager.LayoutParams.TYPE_APPLICATION_OVERLAY)
        dialog.show()
    }

    private fun removeAllOverlays() {
        floatingBarView?.let { runCatching { windowManager.removeView(it) } }
        floatingBarView = null
        targetViews.forEach { (_, v) -> runCatching { windowManager.removeView(v) } }
        targetViews.clear()
    }

    companion object {
        private const val NOTIFICATION_ID = 1042
        private const val TARGET_SIZE_DP = 48

        @Volatile
        var isServiceRunning: Boolean = false
            private set
    }
}
