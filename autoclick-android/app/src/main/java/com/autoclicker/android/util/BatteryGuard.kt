package com.autoclicker.android.util

import android.content.BroadcastReceiver
import android.content.Context
import android.content.Intent
import android.content.IntentFilter
import android.os.BatteryManager

/**
 * Monitors device battery percentage and temperature.
 * Automatically triggers safety callback when battery < 15% or temperature > 45.0°C.
 */
class BatteryGuard(
    private val context: Context,
    private val onUnsafeBattery: (reason: String) -> Unit
) {
    private var isRegistered = false
    private var lastAlertMs = 0L

    private val receiver = object : BroadcastReceiver() {
        override fun onReceive(ctx: Context?, intent: Intent?) {
            if (intent?.action != Intent.ACTION_BATTERY_CHANGED) return
            val level = intent.getIntExtra(BatteryManager.EXTRA_LEVEL, -1)
            val scale = intent.getIntExtra(BatteryManager.EXTRA_SCALE, 100).coerceAtLeast(1)
            val pct = if (level >= 0) (level * 100) / scale else 100
            val tempTenths = intent.getIntExtra(BatteryManager.EXTRA_TEMPERATURE, 0)
            val tempC = tempTenths / 10f

            val now = System.currentTimeMillis()
            if (now - lastAlertMs < ALERT_COOLDOWN_MS) return

            if (pct < MIN_BATTERY_PERCENT) {
                lastAlertMs = now
                onUnsafeBattery("Pin yếu ($pct% < 15%) — đã tự ngắt Auto để bảo vệ máy!")
            } else if (tempC > MAX_TEMP_CELSIUS) {
                lastAlertMs = now
                onUnsafeBattery("Máy quá nóng (${String.format("%.1f", tempC)}°C > 45°C) — đã tự ngắt Auto!")
            }
        }
    }

    fun start() {
        if (isRegistered) return
        runCatching {
            context.registerReceiver(receiver, IntentFilter(Intent.ACTION_BATTERY_CHANGED))
            isRegistered = true
        }
    }

    fun stop() {
        if (!isRegistered) return
        runCatching { context.unregisterReceiver(receiver) }
        isRegistered = false
    }

    companion object {
        const val MIN_BATTERY_PERCENT = 15
        const val MAX_TEMP_CELSIUS = 45.0f
        private const val ALERT_COOLDOWN_MS = 15_000L
    }
}
