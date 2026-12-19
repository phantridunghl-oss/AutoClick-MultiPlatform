package com.autoclicker.android.ui

import android.content.Intent
import android.net.Uri
import android.os.Build
import android.os.Bundle
import android.provider.Settings
import android.widget.Toast
import androidx.activity.result.contract.ActivityResultContracts
import androidx.appcompat.app.AppCompatActivity
import androidx.core.content.ContextCompat
import com.autoclicker.android.R
import com.autoclicker.android.data.PresetRepository
import com.autoclicker.android.databinding.ActivityMainBinding
import com.autoclicker.android.model.StopConditionType
import com.autoclicker.android.model.VolumeTriggerMode
import com.autoclicker.android.service.AutoClickAccessibilityService
import com.autoclicker.android.service.FloatingOverlayService

class MainActivity : AppCompatActivity() {

    private lateinit var binding: ActivityMainBinding

    private val savePresetLauncher =
        registerForActivityResult(ActivityResultContracts.CreateDocument("application/json")) { uri ->
            if (uri == null) return@registerForActivityResult
            syncUiToConfig()
            runCatching {
                contentResolver.openOutputStream(uri)?.use { out ->
                    out.write(PresetRepository.toJson().toByteArray(Charsets.UTF_8))
                }
                Toast.makeText(this, "Đã lưu Preset JSON thành công!", Toast.LENGTH_SHORT).show()
            }.onFailure {
                Toast.makeText(this, "Lỗi lưu Preset: ${it.message}", Toast.LENGTH_SHORT).show()
            }
        }

    private val loadPresetLauncher =
        registerForActivityResult(ActivityResultContracts.OpenDocument()) { uri ->
            if (uri == null) return@registerForActivityResult
            runCatching {
                val json = contentResolver.openInputStream(uri)?.bufferedReader()?.use { it.readText() }
                    ?: return@registerForActivityResult
                val cfg = PresetRepository.fromJson(json)
                PresetRepository.updateConfig(cfg, this)
                bindConfigToUi()
                Toast.makeText(this, "Đã tải Preset JSON (${cfg.targets.size} điểm)!", Toast.LENGTH_SHORT).show()
            }.onFailure {
                Toast.makeText(this, "Lỗi đọc Preset: ${it.message}", Toast.LENGTH_SHORT).show()
            }
        }

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        binding = ActivityMainBinding.inflate(layoutInflater)
        setContentView(binding.root)

        PresetRepository.loadDefault(this)
        bindConfigToUi()
        setupListeners()
    }

    override fun onResume() {
        super.onResume()
        refreshStatusUi()
    }

    private fun setupListeners() {
        binding.btnGrantOverlay.setOnClickListener {
            val intent = Intent(
                Settings.ACTION_MANAGE_OVERLAY_PERMISSION,
                Uri.parse("package:$packageName")
            )
            startActivity(intent)
        }

        binding.btnGrantAccessibility.setOnClickListener {
            startActivity(Intent(Settings.ACTION_ACCESSIBILITY_SETTINGS))
        }

        binding.btnBurst10.setOnClickListener { binding.etBurstCount.setText("10") }
        binding.btnBurst50.setOnClickListener { binding.etBurstCount.setText("50") }
        binding.btnBurst100.setOnClickListener { binding.etBurstCount.setText("100") }

        binding.rgVolumeTrigger.setOnCheckedChangeListener { _, _ ->
            syncUiToConfig()
        }

        binding.btnSavePreset.setOnClickListener {
            savePresetLauncher.launch("autoclick_preset.json")
        }

        binding.btnLoadPreset.setOnClickListener {
            loadPresetLauncher.launch(arrayOf("application/json", "text/plain"))
        }

        binding.btnToggleOverlay.setOnClickListener {
            if (FloatingOverlayService.isServiceRunning) {
                stopService(Intent(this, FloatingOverlayService::class.java))
                binding.btnToggleOverlay.postDelayed({ refreshStatusUi() }, 150)
                return@setOnClickListener
            }

            if (!Settings.canDrawOverlays(this)) {
                Toast.makeText(this, "Hãy cấp quyền hiển thị trên ứng dụng khác trước!", Toast.LENGTH_SHORT).show()
                binding.btnGrantOverlay.performClick()
                return@setOnClickListener
            }

            syncUiToConfig()
            val svcIntent = Intent(this, FloatingOverlayService::class.java)
            if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.O) {
                ContextCompat.startForegroundService(this, svcIntent)
            } else {
                startService(svcIntent)
            }
            binding.btnToggleOverlay.postDelayed({ refreshStatusUi() }, 200)
        }
    }

    private fun syncUiToConfig() {
        val cfg = PresetRepository.activeConfig
        cfg.burst.count = binding.etBurstCount.text.toString().toIntOrNull() ?: 100
        cfg.burst.delayMs = binding.etBurstDelay.text.toString().toLongOrNull() ?: 10L

        cfg.stopCondition.mode = when (binding.rgStopMode.checkedRadioButtonId) {
            R.id.rbStopCycles -> StopConditionType.CYCLES
            R.id.rbStopDuration -> StopConditionType.DURATION
            else -> StopConditionType.INFINITE
        }
        cfg.stopCondition.maxCycles = binding.etStopCycles.text.toString().toIntOrNull() ?: 100
        cfg.stopCondition.durationSeconds = binding.etStopSeconds.text.toString().toLongOrNull() ?: 60L

        cfg.antiDetection.enabled = binding.swAntiDetection.isChecked
        cfg.antiDetection.timeJitterMs = binding.etJitterMs.text.toString().toLongOrNull() ?: 15L
        cfg.antiDetection.posJitterPx = binding.etJitterPx.text.toString().toIntOrNull() ?: 5

        cfg.volumeTriggerMode = when (binding.rgVolumeTrigger.checkedRadioButtonId) {
            R.id.rbVolToggle -> VolumeTriggerMode.TOGGLE_AUTO
            R.id.rbVolBurst -> VolumeTriggerMode.BURST_CLICK
            else -> VolumeTriggerMode.OFF
        }

        PresetRepository.updateConfig(cfg, this)
    }

    private fun bindConfigToUi() {
        val cfg = PresetRepository.activeConfig
        binding.etBurstCount.setText(cfg.burst.count.toString())
        binding.etBurstDelay.setText(cfg.burst.delayMs.toString())

        when (cfg.stopCondition.mode) {
            StopConditionType.INFINITE -> binding.rbStopInfinite.isChecked = true
            StopConditionType.CYCLES -> binding.rbStopCycles.isChecked = true
            StopConditionType.DURATION -> binding.rbStopDuration.isChecked = true
        }
        binding.etStopCycles.setText(cfg.stopCondition.maxCycles.toString())
        binding.etStopSeconds.setText(cfg.stopCondition.durationSeconds.toString())

        binding.swAntiDetection.isChecked = cfg.antiDetection.enabled
        binding.etJitterMs.setText(cfg.antiDetection.timeJitterMs.toString())
        binding.etJitterPx.setText(cfg.antiDetection.posJitterPx.toString())

        when (cfg.volumeTriggerMode ?: VolumeTriggerMode.OFF) {
            VolumeTriggerMode.TOGGLE_AUTO -> binding.rbVolToggle.isChecked = true
            VolumeTriggerMode.BURST_CLICK -> binding.rbVolBurst.isChecked = true
            VolumeTriggerMode.OFF -> binding.rbVolOff.isChecked = true
        }
    }

    private fun refreshStatusUi() {
        val hasOverlay = Settings.canDrawOverlays(this)
        val hasAcc = AutoClickAccessibilityService.isConnected()

        binding.tvOverlayStatus.text =
            if (hasOverlay) "Hiển thị trên ứng dụng khác: ✓ Đã cấp"
            else "Hiển thị trên ứng dụng khác: ✕ Chưa cấp"
        binding.tvOverlayStatus.setTextColor(
            getColor(if (hasOverlay) R.color.accent_green else R.color.text_primary)
        )

        binding.tvAccessibilityStatus.text =
            if (hasAcc) "Dịch vụ Hỗ trợ (Accessibility): ✓ Đang hoạt động"
            else "Dịch vụ Hỗ trợ (Accessibility): ✕ Chưa bật"
        binding.tvAccessibilityStatus.setTextColor(
            getColor(if (hasAcc) R.color.accent_green else R.color.text_primary)
        )

        val running = FloatingOverlayService.isServiceRunning
        binding.btnToggleOverlay.text =
            if (running) "■ Tắt Thanh Điều Khiển Nổi"
            else "▶ Bật Thanh Điều Khiển Nổi (Overlay)"
        binding.btnToggleOverlay.setBackgroundColor(
            getColor(if (running) R.color.accent_red else R.color.accent_green)
        )
    }
}
