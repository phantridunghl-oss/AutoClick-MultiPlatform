package com.autoclicker.android.service

import android.content.Context
import android.content.Intent
import android.media.projection.MediaProjectionManager
import android.os.Handler
import android.widget.Toast
import com.autoclicker.android.data.PresetRepository
import com.autoclicker.android.model.ColorMatcher
import com.autoclicker.android.model.PixelTriggerConfig
import com.autoclicker.android.model.PixelTriggerMode
import com.autoclicker.android.ui.MediaProjectionPermissionActivity
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Job
import kotlinx.coroutines.delay
import kotlinx.coroutines.isActive
import kotlinx.coroutines.launch

/**
 * Coordinates MediaProjection pixel color picking and live color-trigger scanning.
 * Preserves A2/A5/A6/A7 and v1.4.3 MATCH_COLOR sample-color guard.
 */
class PixelTriggerController(
    private val context: Context,
    private val mainHandler: Handler,
    private val serviceScope: CoroutineScope,
    private val onEnsureTarget: () -> Unit,
    private val onSyncMarkers: () -> Unit,
    private val onSetOverlaysHiddenForPick: (Boolean) -> Unit,
    private val onSampleColorPicked: (r: Int, g: Int, b: Int) -> Unit,
    private val onUpdateNotification: (includeMediaProjection: Boolean) -> Unit,
    private val onScanStateChanged: (scanning: Boolean) -> Unit,
    private val onPlayStateChanged: (running: Boolean) -> Unit
) {
    private var pixelScanner: PixelColorScanner? = null
    private var pixelWatchJob: Job? = null
    private var pixelPickJob: Job? = null

    @Volatile
    private var pixelScanGeneration: Long = 0L

    @Volatile
    var isPixelScanning: Boolean = false
        private set

    fun onConfigurationChanged() {
        pixelScanner?.resizeIfNeeded()
    }

    fun showPickColorRequiredToast() {
        Toast.makeText(
            context,
            "🎨 Chưa lấy màu mẫu! Mở ⚙ Cài đặt nhanh → 🎯 Lấy màu #1 trước khi quét Khớp màu.",
            Toast.LENGTH_LONG
        ).show()
    }

    fun togglePixelTriggerButton() {
        if (isPixelScanning) {
            stopPixelColorTrigger()
            Toast.makeText(context, "Đã tắt mắt quét màu điểm ảnh.", Toast.LENGTH_SHORT).show()
            return
        }
        if (AutoClickAccessibilityService.instance == null) {
            Toast.makeText(context, "Vui lòng bật Dịch vụ Hỗ trợ (Accessibility) trước!", Toast.LENGTH_SHORT).show()
            return
        }
        val pxCfg = (PresetRepository.activeConfig.pixelTrigger ?: PixelTriggerConfig()).normalized()
        PresetRepository.activeConfig.pixelTrigger = pxCfg
        if (pxCfg.mode == PixelTriggerMode.MATCH_COLOR && !pxCfg.hasSampleColor()) {
            showPickColorRequiredToast()
            return
        }
        onEnsureTarget()
        val permIntent = Intent(context, MediaProjectionPermissionActivity::class.java).apply {
            addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)
            putExtra(
                MediaProjectionPermissionActivity.EXTRA_FORWARD_ACTION,
                FloatingOverlayService.ACTION_START_PIXEL_TRIGGER
            )
        }
        context.startActivity(permIntent)
    }

    fun requestPickPixelColorAtFirstTarget() {
        onEnsureTarget()
        onSyncMarkers()
        val activeScanner = pixelScanner
        if (activeScanner != null && activeScanner.isActive) {
            val target = PresetRepository.activeConfig.targets.firstOrNull() ?: return
            pixelPickJob?.cancel()
            pixelPickJob = serviceScope.launch {
                val sx = target.x.toInt()
                val sy = target.y.toInt()
                mainHandler.post { onSetOverlaysHiddenForPick(true) }
                delay(150L)
                var sampled: Triple<Int, Int, Int>? = null
                for (attempt in 0 until 8) {
                    sampled = activeScanner.samplePixelRgb(sx, sy)
                    if (sampled != null) break
                    delay(80L)
                }
                val result = sampled
                mainHandler.post {
                    onSetOverlaysHiddenForPick(false)
                    applyPickedPixelColor(result)
                }
            }
        } else {
            val permIntent = Intent(context, MediaProjectionPermissionActivity::class.java).apply {
                addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)
                putExtra(
                    MediaProjectionPermissionActivity.EXTRA_FORWARD_ACTION,
                    FloatingOverlayService.ACTION_PICK_PIXEL_COLOR
                )
            }
            context.startActivity(permIntent)
        }
    }

    fun pickPixelColorOnceWithProjection(resultCode: Int, data: Intent) {
        onEnsureTarget()
        onSyncMarkers()
        val target = PresetRepository.activeConfig.targets.firstOrNull() ?: return
        onUpdateNotification(true)

        val mpMgr = context.getSystemService(Context.MEDIA_PROJECTION_SERVICE) as MediaProjectionManager
        val projection = runCatching { mpMgr.getMediaProjection(resultCode, data) }.getOrNull()
        if (projection == null) {
            if (!isPixelScanning) {
                runCatching { onUpdateNotification(false) }
            }
            Toast.makeText(context, "Không thể lấy màu (MediaProjection thất bại).", Toast.LENGTH_SHORT).show()
            return
        }

        val tempScanner = PixelColorScanner(context, projection)
        tempScanner.start()
        val sx = target.x.toInt()
        val sy = target.y.toInt()

        pixelPickJob?.cancel()
        pixelPickJob = serviceScope.launch {
            mainHandler.post { onSetOverlaysHiddenForPick(true) }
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
                    runCatching { onUpdateNotification(false) }
                }
                onSetOverlaysHiddenForPick(false)
                applyPickedPixelColor(result)
            }
        }
    }

    private fun applyPickedPixelColor(rgb: Triple<Int, Int, Int>?) {
        if (rgb == null) {
            Toast.makeText(context, "Không đọc được màu tại Tâm #1. Hãy thử lại!", Toast.LENGTH_SHORT).show()
            return
        }
        val cfg = PresetRepository.activeConfig
        val px = (cfg.pixelTrigger ?: PixelTriggerConfig()).also { cfg.pixelTrigger = it }
        px.targetR = rgb.first.coerceIn(0, 255)
        px.targetG = rgb.second.coerceIn(0, 255)
        px.targetB = rgb.third.coerceIn(0, 255)
        px.colorConfigured = true
        px.colorPicked = true
        PresetRepository.updateConfig(cfg, context)
        onSampleColorPicked(px.targetR, px.targetG, px.targetB)
        Toast.makeText(
            context,
            "🎨 Đã lấy màu Tâm #1: ${ColorMatcher.formatHexColor(px.targetR, px.targetG, px.targetB)}",
            Toast.LENGTH_SHORT
        ).show()
    }

    fun startPixelColorTrigger(resultCode: Int, data: Intent) {
        stopPixelColorTrigger(updateNotification = false)
        onSyncMarkers()
        onUpdateNotification(true)

        val mpMgr = context.getSystemService(Context.MEDIA_PROJECTION_SERVICE) as MediaProjectionManager
        val projection = runCatching { mpMgr.getMediaProjection(resultCode, data) }.getOrNull()
        if (projection == null) {
            runCatching { onUpdateNotification(false) }
            Toast.makeText(context, "Không thể khởi tạo MediaProjection.", Toast.LENGTH_SHORT).show()
            return
        }

        val target = PresetRepository.activeConfig.targets.firstOrNull() ?: run {
            runCatching { projection.stop() }
            runCatching { onUpdateNotification(false) }
            return
        }
        val pxCfg = (PresetRepository.activeConfig.pixelTrigger ?: PixelTriggerConfig()).normalized()
        PresetRepository.activeConfig.pixelTrigger = pxCfg
        if (pxCfg.mode == PixelTriggerMode.MATCH_COLOR && !pxCfg.hasSampleColor()) {
            runCatching { projection.stop() }
            runCatching { onUpdateNotification(false) }
            showPickColorRequiredToast()
            return
        }
        val myGen = ++pixelScanGeneration

        val scanner = PixelColorScanner(context, projection) {
            mainHandler.post {
                if (pixelScanGeneration == myGen && isPixelScanning) {
                    stopPixelColorTrigger()
                    Toast.makeText(
                        context,
                        "⚠ Hệ thống đã dừng quyền quét màu màn hình.",
                        Toast.LENGTH_LONG
                    ).show()
                }
            }
        }
        scanner.start()
        pixelScanner = scanner
        isPixelScanning = true
        onScanStateChanged(true)

        val startMsg = if (pxCfg.mode == PixelTriggerMode.COLOR_CHANGED) {
            "🎨 Quét đổi màu tại Tâm #1 (${target.x.toInt()}, ${target.y.toInt()})"
        } else {
            val hex = ColorMatcher.formatHexColor(pxCfg.targetR, pxCfg.targetG, pxCfg.targetB)
            "🎨 Quét khớp màu $hex tại Tâm #1 (${target.x.toInt()}, ${target.y.toInt()})"
        }
        Toast.makeText(context, startMsg, Toast.LENGTH_SHORT).show()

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
                        wasMatching = ColorMatcher.rgbMatches(cur, targetRgb, curTol)
                        delay(50L)
                        continue
                    }

                    val triggered = when (curMode) {
                        PixelTriggerMode.COLOR_CHANGED -> ColorMatcher.rgbChanged(baseline, cur, curTol)
                        PixelTriggerMode.MATCH_COLOR -> {
                            val (rising, nowMatching) = ColorMatcher.shouldTriggerMatchColor(
                                current = cur,
                                target = targetRgb,
                                tolerance = curTol,
                                wasMatching = wasMatching
                            )
                            wasMatching = nowMatching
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
                                    onPlayStateChanged(running)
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

    fun stopPixelColorTrigger(updateNotification: Boolean = true) {
        val wasScanning = isPixelScanning || pixelScanner != null
        pixelScanGeneration++
        isPixelScanning = false
        pixelWatchJob?.cancel()
        pixelWatchJob = null
        val scanner = pixelScanner
        pixelScanner = null
        scanner?.stop()
        onScanStateChanged(false)
        if (wasScanning && updateNotification) {
            runCatching { onUpdateNotification(false) }
        }
    }

    fun destroy() {
        pixelPickJob?.cancel()
        pixelPickJob = null
        stopPixelColorTrigger(updateNotification = false)
    }
}
