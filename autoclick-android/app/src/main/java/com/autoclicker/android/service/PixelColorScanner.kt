package com.autoclicker.android.service

import android.content.Context
import android.graphics.PixelFormat
import android.hardware.display.DisplayManager
import android.hardware.display.VirtualDisplay
import android.media.ImageReader
import android.media.projection.MediaProjection
import android.os.Handler
import android.os.HandlerThread
import kotlin.math.abs

/**
 * Memory-optimized MediaProjection pixel color sampler for Android 8-15.
 * Uses a single reused ImageReader (maxImages=2) and immediately closes each frame.
 */
class PixelColorScanner(
    private val context: Context,
    private val mediaProjection: MediaProjection
) {
    private var virtualDisplay: VirtualDisplay? = null
    private var imageReader: ImageReader? = null
    private var workerThread: HandlerThread? = null
    private var workerHandler: Handler? = null

    private var screenWidth = 1080
    private var screenHeight = 1920

    @Volatile
    var isActive: Boolean = false
        private set

    fun start() {
        if (isActive) return
        val dm = context.resources.displayMetrics
        screenWidth = dm.widthPixels.coerceAtLeast(1)
        screenHeight = dm.heightPixels.coerceAtLeast(1)

        workerThread = HandlerThread("AutoClick-PixelScanner").apply { start() }
        workerHandler = Handler(workerThread!!.looper)

        imageReader = ImageReader.newInstance(
            screenWidth,
            screenHeight,
            PixelFormat.RGBA_8888,
            2
        )

        mediaProjection.registerCallback(object : MediaProjection.Callback() {
            override fun onStop() {
                stop()
            }
        }, workerHandler)

        virtualDisplay = mediaProjection.createVirtualDisplay(
            "AutoClickPixelScanner",
            screenWidth,
            screenHeight,
            dm.densityDpi,
            DisplayManager.VIRTUAL_DISPLAY_FLAG_AUTO_MIRROR,
            imageReader!!.surface,
            null,
            workerHandler
        )
        isActive = true
    }

    /**
     * Reads the current RGB color at screen coordinates (x, y) without allocating a full Bitmap.
     */
    fun samplePixelRgb(x: Int, y: Int): Triple<Int, Int, Int>? {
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

    fun stop() {
        isActive = false
        runCatching { virtualDisplay?.release() }
        virtualDisplay = null
        runCatching { imageReader?.close() }
        imageReader = null
        runCatching { mediaProjection.stop() }
        runCatching { workerThread?.quitSafely() }
        workerThread = null
        workerHandler = null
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
