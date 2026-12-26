package com.autoclicker.android.service

import android.content.Context
import android.graphics.PixelFormat
import android.hardware.display.DisplayManager
import android.hardware.display.VirtualDisplay
import android.media.ImageReader
import android.media.projection.MediaProjection
import android.os.Build
import android.os.Handler
import android.os.HandlerThread
import android.util.DisplayMetrics
import android.view.WindowManager
import kotlin.math.abs

/**
 * Memory-optimized MediaProjection pixel color sampler for Android 8-15.
 * Uses a single reused ImageReader (maxImages=2) and immediately closes each frame.
 */
class PixelColorScanner(
    private val context: Context,
    private val mediaProjection: MediaProjection,
    private val onProjectionStopped: (() -> Unit)? = null
) {
    private val lock = Any()
    private var virtualDisplay: VirtualDisplay? = null
    private var imageReader: ImageReader? = null
    private var workerThread: HandlerThread? = null
    private var workerHandler: Handler? = null
    private var projectionCallback: MediaProjection.Callback? = null

    private var screenWidth = 1080
    private var screenHeight = 1920

    @Volatile
    private var stoppedByCaller = false

    @Volatile
    var isActive: Boolean = false
        private set

    private fun resolveDisplayMetrics(): Triple<Int, Int, Int> {
        val wm = context.getSystemService(Context.WINDOW_SERVICE) as WindowManager
        return if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.R) {
            val bounds = wm.maximumWindowMetrics.bounds
            val dpi = context.resources.configuration.densityDpi.coerceAtLeast(1)
            Triple(bounds.width().coerceAtLeast(1), bounds.height().coerceAtLeast(1), dpi)
        } else {
            val dm = DisplayMetrics()
            @Suppress("DEPRECATION")
            wm.defaultDisplay.getRealMetrics(dm)
            Triple(dm.widthPixels.coerceAtLeast(1), dm.heightPixels.coerceAtLeast(1), dm.densityDpi.coerceAtLeast(1))
        }
    }

    fun start() {
        synchronized(lock) {
            if (isActive) return
            stoppedByCaller = false
            val (w, h, dpi) = resolveDisplayMetrics()
            screenWidth = w
            screenHeight = h

            val thread = HandlerThread("AutoClick-PixelScanner").apply { start() }
            val handler = Handler(thread.looper)
            workerThread = thread
            workerHandler = handler

            val reader = ImageReader.newInstance(
                screenWidth,
                screenHeight,
                PixelFormat.RGBA_8888,
                2
            )
            imageReader = reader

            val callback = object : MediaProjection.Callback() {
                override fun onStop() {
                    val notify = !stoppedByCaller
                    stopInternal(stopProjection = false)
                    if (notify) {
                        onProjectionStopped?.invoke()
                    }
                }

                override fun onCapturedContentResize(width: Int, height: Int) {
                    resizeTo(width, height, context.resources.configuration.densityDpi)
                }
            }
            projectionCallback = callback
            mediaProjection.registerCallback(callback, handler)

            virtualDisplay = mediaProjection.createVirtualDisplay(
                "AutoClickPixelScanner",
                screenWidth,
                screenHeight,
                dpi,
                DisplayManager.VIRTUAL_DISPLAY_FLAG_AUTO_MIRROR,
                reader.surface,
                null,
                handler
            )
            isActive = true
        }
    }

    fun resizeIfNeeded() {
        val (w, h, dpi) = resolveDisplayMetrics()
        resizeTo(w, h, dpi)
    }

    private fun resizeTo(newWidth: Int, newHeight: Int, newDensityDpi: Int) {
        synchronized(lock) {
            if (!isActive) return
            val w = newWidth.coerceAtLeast(1)
            val h = newHeight.coerceAtLeast(1)
            val dpi = newDensityDpi.coerceAtLeast(1)
            if (w == screenWidth && h == screenHeight) return

            val newReader = ImageReader.newInstance(w, h, PixelFormat.RGBA_8888, 2)
            val oldReader = imageReader

            if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.UPSIDE_DOWN_CAKE) {
                // Android 14+ forbids calling createVirtualDisplay a second time on the same token.
                runCatching { virtualDisplay?.resize(w, h, dpi) }
                runCatching { virtualDisplay?.surface = newReader.surface }
            } else {
                runCatching { virtualDisplay?.release() }
                virtualDisplay = runCatching {
                    mediaProjection.createVirtualDisplay(
                        "AutoClickPixelScanner",
                        w,
                        h,
                        dpi,
                        DisplayManager.VIRTUAL_DISPLAY_FLAG_AUTO_MIRROR,
                        newReader.surface,
                        null,
                        workerHandler
                    )
                }.getOrNull()
            }

            imageReader = newReader
            screenWidth = w
            screenHeight = h
            runCatching { oldReader?.close() }
        }
    }

    /**
     * Reads the current RGB color at screen coordinates (x, y) without allocating a full Bitmap.
     */
    fun samplePixelRgb(x: Int, y: Int): Triple<Int, Int, Int>? {
        synchronized(lock) {
            if (!isActive) return null
            val reader = imageReader ?: return null
            val image = runCatching { reader.acquireLatestImage() }.getOrNull() ?: return null
            return try {
                val plane = image.planes[0]
                val buffer = plane.buffer
                val pixelStride = plane.pixelStride
                val rowStride = plane.rowStride

                val sx = x.coerceIn(0, image.width - 1)
                val sy = y.coerceIn(0, image.height - 1)
                val offset = sy * rowStride + sx * pixelStride
                if (offset + 2 >= buffer.limit()) return null

                val r = buffer.get(offset).toInt() and 0xFF
                val g = buffer.get(offset + 1).toInt() and 0xFF
                val b = buffer.get(offset + 2).toInt() and 0xFF
                Triple(r, g, b)
            } catch (_: Throwable) {
                null
            } finally {
                runCatching { image.close() }
            }
        }
    }

    fun stop() {
        stoppedByCaller = true
        stopInternal(stopProjection = true)
    }

    private fun stopInternal(stopProjection: Boolean) {
        synchronized(lock) {
            val wasActive = isActive || virtualDisplay != null || imageReader != null || workerThread != null
            isActive = false
            runCatching { virtualDisplay?.release() }
            virtualDisplay = null
            runCatching { imageReader?.close() }
            imageReader = null
            projectionCallback?.let { cb ->
                runCatching { mediaProjection.unregisterCallback(cb) }
            }
            projectionCallback = null
            if (stopProjection && wasActive) {
                runCatching { mediaProjection.stop() }
            }
            runCatching { workerThread?.quitSafely() }
            workerThread = null
            workerHandler = null
        }
    }

    companion object {
        fun rgbMatches(a: Triple<Int, Int, Int>, b: Triple<Int, Int, Int>, tolerance: Int = 15): Boolean {
            val tol = tolerance.coerceAtLeast(0)
            return abs(a.first - b.first) <= tol &&
                abs(a.second - b.second) <= tol &&
                abs(a.third - b.third) <= tol
        }
    }
}
