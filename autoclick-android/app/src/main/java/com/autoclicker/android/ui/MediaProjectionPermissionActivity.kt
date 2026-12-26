package com.autoclicker.android.ui

import android.app.Activity
import android.content.Context
import android.content.Intent
import android.media.projection.MediaProjectionManager
import android.os.Build
import android.os.Bundle
import android.widget.Toast
import androidx.core.content.ContextCompat
import com.autoclicker.android.service.FloatingOverlayService

/**
 * Transparent helper activity that requests MediaProjection consent when user taps 🎨 on the floating bar,
 * then delivers the result token to FloatingOverlayService (Android 14/15 compliant).
 */
class MediaProjectionPermissionActivity : Activity() {

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        val mgr = getSystemService(Context.MEDIA_PROJECTION_SERVICE) as MediaProjectionManager
        @Suppress("DEPRECATION")
        startActivityForResult(mgr.createScreenCaptureIntent(), REQ_MEDIA_PROJECTION)
    }

    @Deprecated("Deprecated in Java")
    override fun onActivityResult(requestCode: Int, resultCode: Int, data: Intent?) {
        super.onActivityResult(requestCode, resultCode, data)
        if (requestCode == REQ_MEDIA_PROJECTION) {
            if (resultCode == RESULT_OK && data != null) {
                val forwardAction = intent?.getStringExtra(EXTRA_FORWARD_ACTION)
                    ?: FloatingOverlayService.ACTION_START_PIXEL_TRIGGER
                val svcIntent = Intent(this, FloatingOverlayService::class.java).apply {
                    action = forwardAction
                    putExtra(FloatingOverlayService.EXTRA_MP_RESULT_CODE, resultCode)
                    putExtra(FloatingOverlayService.EXTRA_MP_DATA, data)
                }
                if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.O) {
                    ContextCompat.startForegroundService(this, svcIntent)
                } else {
                    startService(svcIntent)
                }
            } else {
                Toast.makeText(this, "Đã hủy quyền quét màu màn hình.", Toast.LENGTH_SHORT).show()
            }
        }
        finish()
    }

    companion object {
        const val EXTRA_FORWARD_ACTION = "extra_forward_action"
        private const val REQ_MEDIA_PROJECTION = 4401
    }
}
