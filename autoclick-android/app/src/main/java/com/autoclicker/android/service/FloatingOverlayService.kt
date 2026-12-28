package com.autoclicker.android.service

import android.app.Activity
import android.app.Notification
import android.app.NotificationChannel
import android.app.NotificationManager
import android.app.Service
import android.content.Context
import android.content.Intent
import android.content.pm.ServiceInfo
import android.content.res.Configuration
import android.os.Build
import android.os.Handler
import android.os.IBinder
import android.os.Looper
import android.view.WindowManager
import android.widget.Toast
import androidx.core.app.NotificationCompat
import com.autoclicker.android.R
import com.autoclicker.android.data.PresetRepository
import com.autoclicker.android.model.VolumeTriggerMode
import com.autoclicker.android.util.AppUpdater
import com.autoclicker.android.util.BatteryGuard
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.SupervisorJob
import kotlinx.coroutines.cancel

/**
 * Slim coordinator service delegating overlay UI and features to dedicated controllers:
 * FloatingBarController, TargetOverlayController, QuickSettingsPopupController,
 * PixelTriggerController, and MacroRecorderOverlayController.
 */
class FloatingOverlayService : Service() {

    private lateinit var windowManager: WindowManager
    private val mainHandler = Handler(Looper.getMainLooper())
    private val serviceScope = CoroutineScope(SupervisorJob() + Dispatchers.Default)

    private lateinit var floatingBarController: FloatingBarController
    private lateinit var targetOverlayController: TargetOverlayController
    private lateinit var quickSettingsController: QuickSettingsPopupController
    private lateinit var pixelTriggerController: PixelTriggerController
    private lateinit var macroRecorderController: MacroRecorderOverlayController

    private var batteryGuard: BatteryGuard? = null
    private var isAutoRunning = false
    private var isHiddenByWhitelist = false

    override fun onBind(intent: Intent?): IBinder? = null

    override fun onCreate() {
        super.onCreate()
        isServiceRunning = true
        windowManager = getSystemService(Context.WINDOW_SERVICE) as WindowManager
        startForegroundNotification(includeMediaProjection = false)

        // Initialize all 5 controllers before attaching any overlay views.
        floatingBarController = FloatingBarController(
            context = this,
            windowManager = windowManager,
            mainHandler = mainHandler,
            onPlayPauseClick = ::togglePlayPause,
            onBurstClick = ::fireBurstOnFirstTarget,
            onBurstLongClick = { quickSettingsController.toggle() },
            onRecordMacroClick = { macroRecorderController.toggleOrStart() },
            onPixelTriggerClick = { pixelTriggerController.togglePixelTriggerButton() },
            onAddTargetClick = { targetOverlayController.addNewTargetOverlay() },
            onRemoveTargetClick = { targetOverlayController.removeLastTargetOverlay() },
            onToggleLockClick = { targetOverlayController.toggleLockTargets() },
            onQuickSettingsClick = { quickSettingsController.toggle() },
            onCloseOverlayClick = { stopSelf() },
            onBeforeMinimize = { quickSettingsController.close() }
        )

        targetOverlayController = TargetOverlayController(
            context = this,
            windowManager = windowManager,
            isAutoRunningProvider = { isAutoRunning },
            isPixelScanningProvider = { pixelTriggerController.isPixelScanning },
            isHiddenByWhitelistProvider = { isHiddenByWhitelist },
            onLockChanged = { locked -> floatingBarController.updateLockButtonUi(locked) }
        )

        quickSettingsController = QuickSettingsPopupController(
            context = this,
            windowManager = windowManager,
            onBurstBadgeChanged = { floatingBarController.updateBurstBadge() },
            onTargetsRebuilt = { targetOverlayController.rebuildTargetOverlays() },
            onRequestPickPixelColor = { pixelTriggerController.requestPickPixelColorAtFirstTarget() },
            isPixelScanningProvider = { pixelTriggerController.isPixelScanning },
            onStopPixelScan = { pixelTriggerController.stopPixelColorTrigger() },
            onShowPickColorRequired = { pixelTriggerController.showPickColorRequiredToast() }
        )

        pixelTriggerController = PixelTriggerController(
            context = this,
            mainHandler = mainHandler,
            serviceScope = serviceScope,
            onEnsureTarget = { targetOverlayController.ensureAtLeastOneTarget() },
            onSyncMarkers = { targetOverlayController.syncPointsFromAttachedMarkers() },
            onSetOverlaysHiddenForPick = { hidden ->
                quickSettingsController.setHiddenForColorPick(hidden)
                targetOverlayController.setHiddenForColorPick(hidden)
            },
            onSampleColorPicked = { r, g, b ->
                quickSettingsController.updatePixelColorSwatchUi(r, g, b, hasColor = true)
            },
            onUpdateNotification = { includeMp ->
                startForegroundNotification(includeMediaProjection = includeMp)
            },
            onScanStateChanged = { scanning ->
                floatingBarController.updatePixelButtonUi(scanning)
                updatePlayStateUi(isAutoRunning)
            },
            onPlayStateChanged = ::updatePlayStateUi
        )

        macroRecorderController = MacroRecorderOverlayController(
            context = this,
            windowManager = windowManager,
            onBeforeStart = {
                quickSettingsController.close()
                stopAllActiveTasks()
            },
            onRecordingStateChanged = { recording ->
                floatingBarController.updateRecordButtonUi(recording)
            },
            onTargetsSaved = { targetOverlayController.rebuildTargetOverlays() }
        )

        targetOverlayController.attachArrowOverlay()
        floatingBarController.attach()
        targetOverlayController.syncTargetsFromConfig()

        batteryGuard = BatteryGuard(this) { reason ->
            if (!PresetRepository.activeConfig.batteryGuardEnabled) return@BatteryGuard
            mainHandler.post {
                val wasActive = isAutoRunning || pixelTriggerController.isPixelScanning ||
                    (AutoClickAccessibilityService.instance?.isRunning == true)
                stopAllActiveTasks()
                if (wasActive) {
                    Toast.makeText(this, reason, Toast.LENGTH_LONG).show()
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
                    pixelTriggerController.startPixelColorTrigger(resultCode, mpData)
                }
                return START_STICKY
            }
            ACTION_PICK_PIXEL_COLOR -> {
                val resultCode = intent.getIntExtra(EXTRA_MP_RESULT_CODE, Activity.RESULT_CANCELED)
                @Suppress("DEPRECATION")
                val mpData: Intent? = intent.getParcelableExtra(EXTRA_MP_DATA)
                if (resultCode == Activity.RESULT_OK && mpData != null) {
                    pixelTriggerController.pickPixelColorOnceWithProjection(resultCode, mpData)
                }
                return START_STICKY
            }
        }

        floatingBarController.updateBurstBadge()
        targetOverlayController.rebuildTargetOverlays()
        AutoClickAccessibilityService.currentForegroundPackage?.let {
            handleForegroundAppChanged(it)
        }
        return START_STICKY
    }

    override fun onConfigurationChanged(newConfig: Configuration) {
        super.onConfigurationChanged(newConfig)
        pixelTriggerController.onConfigurationChanged()
        targetOverlayController.refreshSwipeArrows()
        floatingBarController.onConfigurationChanged()
        quickSettingsController.onConfigurationChanged()
    }

    override fun onDestroy() {
        batteryGuard?.stop()
        batteryGuard = null
        pixelTriggerController.destroy()
        stopAllActiveTasks(updateNotification = false)
        macroRecorderController.close()
        serviceScope.cancel()
        AutoClickAccessibilityService.onVolumeDownTrigger = null
        AutoClickAccessibilityService.onForegroundAppChanged = null
        quickSettingsController.close(immediate = true)
        floatingBarController.detach()
        targetOverlayController.detachAll()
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

    private fun stopAllActiveTasks(updateNotification: Boolean = true) {
        pixelTriggerController.stopPixelColorTrigger(updateNotification = updateNotification)
        AutoClickAccessibilityService.instance?.stopExecution { _ ->
            updatePlayStateUi(false)
        }
        floatingBarController.hideCountdownOverlay()
        updatePlayStateUi(false)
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
            stopAllActiveTasks()
            quickSettingsController.close()
            applyWhitelistVisibility(false)
        } else if (allowed && isHiddenByWhitelist) {
            isHiddenByWhitelist = false
            applyWhitelistVisibility(true)
        }
    }

    private fun applyWhitelistVisibility(visible: Boolean) {
        floatingBarController.setWhitelistVisible(visible)
        targetOverlayController.setWhitelistVisible(visible)
    }

    private fun togglePlayPause() {
        val acc = AutoClickAccessibilityService.instance
        if (acc == null) {
            if (pixelTriggerController.isPixelScanning || isAutoRunning) {
                stopAllActiveTasks()
                return
            }
            Toast.makeText(this, "Vui lòng bật Dịch vụ Hỗ trợ (Accessibility) trước!", Toast.LENGTH_SHORT).show()
            return
        }
        if (acc.isRunning || isAutoRunning || pixelTriggerController.isPixelScanning) {
            stopAllActiveTasks()
        } else {
            quickSettingsController.close()
            targetOverlayController.ensureAtLeastOneTarget()
            targetOverlayController.syncPointsFromAttachedMarkers()
            acc.startLoop(
                config = PresetRepository.activeConfig,
                onCountdownTick = { sec -> floatingBarController.updateCountdownOverlay(sec) },
                onStateChanged = ::updatePlayStateUi
            )
        }
    }

    private fun fireBurstOnFirstTarget() {
        val acc = AutoClickAccessibilityService.instance
        if (acc == null) {
            if (pixelTriggerController.isPixelScanning || isAutoRunning) {
                stopAllActiveTasks()
                return
            }
            Toast.makeText(this, "Vui lòng bật Dịch vụ Hỗ trợ (Accessibility) trước!", Toast.LENGTH_SHORT).show()
            return
        }
        if (acc.isRunning || isAutoRunning || pixelTriggerController.isPixelScanning) {
            stopAllActiveTasks()
            return
        }
        quickSettingsController.close()
        targetOverlayController.ensureAtLeastOneTarget()
        targetOverlayController.syncPointsFromAttachedMarkers()
        val firstTarget = PresetRepository.activeConfig.targets.firstOrNull() ?: return
        acc.triggerBurst(
            config = PresetRepository.activeConfig,
            targetPoint = firstTarget,
            onCountdownTick = { sec -> floatingBarController.updateCountdownOverlay(sec) },
            onStateChanged = ::updatePlayStateUi
        )
    }

    private fun updatePlayStateUi(running: Boolean) {
        isAutoRunning = running
        val anyActive = isAutoRunning || pixelTriggerController.isPixelScanning
        floatingBarController.updatePlayStateUi(anyActive)
        targetOverlayController.applyTargetOverlayStates()
    }

    companion object {
        const val ACTION_START_PIXEL_TRIGGER = "com.autoclicker.android.ACTION_START_PIXEL_TRIGGER"
        const val ACTION_PICK_PIXEL_COLOR = "com.autoclicker.android.ACTION_PICK_PIXEL_COLOR"
        const val EXTRA_MP_RESULT_CODE = "extra_mp_result_code"
        const val EXTRA_MP_DATA = "extra_mp_data"

        private const val NOTIFICATION_ID = 1042

        @Volatile
        var isServiceRunning: Boolean = false
            private set
    }
}
