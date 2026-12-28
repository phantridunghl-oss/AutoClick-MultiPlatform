package com.autoclicker.android.ui

import android.app.AlertDialog
import android.content.Intent
import android.content.pm.PackageManager
import android.content.res.ColorStateList
import android.net.Uri
import android.os.Build
import android.os.Bundle
import android.provider.Settings
import android.view.View
import android.widget.Toast
import androidx.activity.result.contract.ActivityResultContracts
import androidx.appcompat.app.AppCompatActivity
import androidx.core.content.ContextCompat
import com.autoclicker.android.R
import com.autoclicker.android.data.PresetRepository
import com.autoclicker.android.databinding.ActivityMainBinding
import com.autoclicker.android.model.AppWhitelistConfig
import com.autoclicker.android.model.StopConditionType
import com.autoclicker.android.model.VolumeTriggerMode
import com.autoclicker.android.service.AutoClickAccessibilityService
import com.autoclicker.android.service.FloatingOverlayService
import com.autoclicker.android.service.OverlayAnimHelper
import com.autoclicker.android.util.AppUpdater
import kotlin.concurrent.thread

class MainActivity : AppCompatActivity() {

    private lateinit var binding: ActivityMainBinding
    private var pendingUpdate: AppUpdater.UpdateInfo? = null
    private var isDownloadingUpdate = false
    private var isAdvancedExpanded = false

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

        binding.tvAppVersion.text = "v${AppUpdater.CURRENT_VERSION}"
        PresetRepository.loadProfiles(this)
        bindConfigToUi()
        setupListeners()
        checkForUpdates(silent = true)
    }

    override fun onResume() {
        super.onResume()
        refreshStatusUi()
        bindConfigToUi()
    }

    private fun setupListeners() {
        binding.btnCheckUpdate.setOnClickListener {
            checkForUpdates(silent = false)
        }

        binding.btnUpdateNow.setOnClickListener {
            startUpdateDownload()
        }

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

        binding.btnToggleAdvanced.setOnClickListener {
            toggleAdvancedSection()
        }

        binding.swBatteryGuard.setOnCheckedChangeListener { _, _ ->
            syncUiToConfig()
        }

        binding.rgVolumeTrigger.setOnCheckedChangeListener { _, _ ->
            syncUiToConfig()
        }

        binding.btnPickWhitelistApps.setOnClickListener {
            showWhitelistAppPicker()
        }

        val profileChips = listOf(
            binding.btnMainProfile1 to 0,
            binding.btnMainProfile2 to 1,
            binding.btnMainProfile3 to 2
        )
        profileChips.forEach { (chip, idx) ->
            chip.setOnClickListener {
                syncUiToConfig()
                PresetRepository.switchProfile(idx, this)
                bindConfigToUi()
                Toast.makeText(this, "Đã chuyển sang Profile P${idx + 1}", Toast.LENGTH_SHORT).show()
            }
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

    private fun toggleAdvancedSection() {
        isAdvancedExpanded = !isAdvancedExpanded
        val content = binding.layoutAdvancedContent
        val dur = OverlayAnimHelper.effectiveDuration(this, OverlayAnimHelper.SHORT_DURATION_MS)
        binding.ivAdvancedChevron.setImageResource(
            if (isAdvancedExpanded) R.drawable.ic_chevron_up else R.drawable.ic_chevron_down
        )
        content.animate().cancel()
        if (isAdvancedExpanded) {
            content.visibility = View.VISIBLE
            if (dur <= 0L) {
                content.alpha = 1f
            } else {
                content.alpha = 0f
                content.animate().alpha(1f).setDuration(dur).start()
            }
        } else {
            if (dur <= 0L) {
                content.visibility = View.GONE
            } else {
                content.animate()
                    .alpha(0f)
                    .setDuration(dur)
                    .withEndAction {
                        if (!isAdvancedExpanded) content.visibility = View.GONE
                    }
                    .start()
            }
        }
    }

    private fun checkForUpdates(silent: Boolean) {
        thread(name = "AutoClick-UpdateCheck") {
            val info = AppUpdater.checkLatestRelease(AppUpdater.CURRENT_VERSION)
            runOnUiThread {
                if (info == null) {
                    if (!silent) {
                        Toast.makeText(this, "Không thể kiểm tra cập nhật lúc này.", Toast.LENGTH_SHORT).show()
                    }
                    return@runOnUiThread
                }
                if (info.hasUpdate && info.downloadUrl.isNotBlank()) {
                    pendingUpdate = info
                    binding.tvUpdateMessage.text = "Có bản mới ${info.tagName}"
                    binding.btnUpdateNow.isEnabled = true
                    binding.btnUpdateNow.text = "Cập nhật ngay"
                    binding.pbUpdateDownload.visibility = View.GONE
                    binding.cardUpdateBanner.visibility = View.VISIBLE
                } else if (!silent) {
                    Toast.makeText(
                        this,
                        "Bạn đang dùng phiên bản mới nhất (v${AppUpdater.CURRENT_VERSION}).",
                        Toast.LENGTH_SHORT
                    ).show()
                }
            }
        }
    }

    private fun startUpdateDownload() {
        val info = pendingUpdate ?: return
        if (isDownloadingUpdate || info.downloadUrl.isBlank()) return
        isDownloadingUpdate = true
        binding.btnUpdateNow.isEnabled = false
        binding.btnUpdateNow.text = "Đang tải..."
        binding.pbUpdateDownload.progress = 0
        binding.pbUpdateDownload.visibility = View.VISIBLE

        thread(name = "AutoClick-UpdateDownload") {
            runCatching {
                val apkFile = AppUpdater.downloadApk(this, info.downloadUrl) { pct ->
                    runOnUiThread {
                        binding.pbUpdateDownload.progress = pct
                        binding.tvUpdateMessage.text = "Đang tải ${info.tagName}... $pct%"
                    }
                }
                runOnUiThread {
                    isDownloadingUpdate = false
                    binding.btnUpdateNow.isEnabled = true
                    binding.btnUpdateNow.text = "Cài đặt lại"
                    val launched = AppUpdater.installApk(this, apkFile)
                    if (!launched) {
                        Toast.makeText(
                            this,
                            "Hãy cấp quyền 'Cài đặt ứng dụng không rõ nguồn gốc', sau đó bấm Cài đặt lại.",
                            Toast.LENGTH_LONG
                        ).show()
                    }
                }
            }.onFailure { err ->
                runOnUiThread {
                    isDownloadingUpdate = false
                    binding.btnUpdateNow.isEnabled = true
                    binding.btnUpdateNow.text = "Thử lại"
                    binding.pbUpdateDownload.visibility = View.GONE
                    Toast.makeText(this, "Lỗi tải cập nhật: ${err.message}", Toast.LENGTH_LONG).show()
                }
            }
        }
    }

    private fun showWhitelistAppPicker() {
        val pm = packageManager
        val mainIntent = Intent(Intent.ACTION_MAIN, null).apply {
            addCategory(Intent.CATEGORY_LAUNCHER)
        }
        val resolveInfos = if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.TIRAMISU) {
            pm.queryIntentActivities(mainIntent, PackageManager.ResolveInfoFlags.of(0L))
        } else {
            @Suppress("DEPRECATION")
            pm.queryIntentActivities(mainIntent, 0)
        }

        val apps = resolveInfos
            .mapNotNull { ri ->
                val pkg = ri.activityInfo?.packageName ?: return@mapNotNull null
                if (pkg == packageName) return@mapNotNull null
                val label = ri.loadLabel(pm).toString()
                label to pkg
            }
            .distinctBy { it.second }
            .sortedBy { it.first.lowercase() }

        if (apps.isEmpty()) {
            Toast.makeText(this, "Không tìm thấy danh sách app để chọn.", Toast.LENGTH_SHORT).show()
            return
        }

        val currentSelected = binding.etWhitelistPackages.text.toString()
            .split(",")
            .map { it.trim() }
            .filter { it.isNotEmpty() }
            .toMutableSet()

        val labels = apps.map { "${it.first}\n(${it.second})" }.toTypedArray()
        val checked = BooleanArray(apps.size) { i -> currentSelected.contains(apps[i].second) }

        AlertDialog.Builder(this)
            .setTitle("Chọn app/game được phép hiện thanh nổi")
            .setMultiChoiceItems(labels, checked) { _, which, isChecked ->
                val pkg = apps[which].second
                if (isChecked) currentSelected.add(pkg) else currentSelected.remove(pkg)
            }
            .setPositiveButton("Lưu") { _, _ ->
                binding.etWhitelistPackages.setText(currentSelected.joinToString(", "))
                binding.swAppWhitelist.isChecked = currentSelected.isNotEmpty()
                syncUiToConfig()
            }
            .setNegativeButton("Hủy", null)
            .show()
    }

    private fun updateProfileChipHighlights(activeIdx: Int) {
        val chips = listOf(
            binding.btnMainProfile1 to 0,
            binding.btnMainProfile2 to 1,
            binding.btnMainProfile3 to 2
        )
        chips.forEach { (chip, idx) ->
            val active = idx == activeIdx
            if (active) {
                chip.setBackgroundResource(R.drawable.bg_segmented_active)
                chip.setTextColor(0xFFFFFFFF.toInt())
            } else {
                chip.background = null
                chip.setTextColor(getColor(R.color.text_secondary))
            }
        }
    }

    private fun syncUiToConfig() {
        val cfg = PresetRepository.activeConfig
        cfg.countdownSeconds = (binding.etCountdownSeconds.text.toString().toIntOrNull() ?: 0).coerceIn(0, 60)
        cfg.batteryGuardEnabled = binding.swBatteryGuard.isChecked

        cfg.burst.count = binding.etBurstCount.text.toString().toIntOrNull() ?: 100
        cfg.burst.delayMs = binding.etBurstDelay.text.toString().toLongOrNull() ?: 10L

        cfg.stopCondition.mode = when (binding.rgStopMode.checkedRadioButtonId) {
            R.id.rbStopCycles -> StopConditionType.CYCLES
            R.id.rbStopDuration -> StopConditionType.DURATION
            R.id.rbStopClicks -> StopConditionType.MAX_CLICKS
            else -> StopConditionType.INFINITE
        }
        cfg.stopCondition.maxCycles = binding.etStopCycles.text.toString().toIntOrNull() ?: 100
        cfg.stopCondition.durationSeconds = binding.etStopSeconds.text.toString().toLongOrNull() ?: 60L
        cfg.stopCondition.maxClicks = binding.etStopClicks.text.toString().toIntOrNull() ?: 500

        cfg.antiDetection.enabled = binding.swAntiDetection.isChecked
        cfg.antiDetection.timeJitterMs = binding.etJitterMs.text.toString().toLongOrNull() ?: 15L
        cfg.antiDetection.posJitterPx = binding.etJitterPx.text.toString().toIntOrNull() ?: 5

        cfg.volumeTriggerMode = when (binding.rgVolumeTrigger.checkedRadioButtonId) {
            R.id.rbVolToggle -> VolumeTriggerMode.TOGGLE_AUTO
            R.id.rbVolBurst -> VolumeTriggerMode.BURST_CLICK
            else -> VolumeTriggerMode.OFF
        }

        val packages = binding.etWhitelistPackages.text.toString()
            .split(",")
            .map { it.trim() }
            .filter { it.isNotEmpty() }
            .distinct()
            .toMutableList()
        cfg.appWhitelist = AppWhitelistConfig(
            enabled = binding.swAppWhitelist.isChecked,
            allowedPackages = packages
        )

        PresetRepository.updateConfig(cfg, this)
    }

    private fun bindConfigToUi() {
        val cfg = PresetRepository.activeConfig
        binding.etCountdownSeconds.setText(cfg.countdownSeconds.toString())
        binding.swBatteryGuard.isChecked = cfg.batteryGuardEnabled

        binding.etBurstCount.setText(cfg.burst.count.toString())
        binding.etBurstDelay.setText(cfg.burst.delayMs.toString())

        when (cfg.stopCondition.mode) {
            StopConditionType.INFINITE -> binding.rbStopInfinite.isChecked = true
            StopConditionType.CYCLES -> binding.rbStopCycles.isChecked = true
            StopConditionType.DURATION -> binding.rbStopDuration.isChecked = true
            StopConditionType.MAX_CLICKS -> binding.rbStopClicks.isChecked = true
        }
        binding.etStopCycles.setText(cfg.stopCondition.maxCycles.toString())
        binding.etStopSeconds.setText(cfg.stopCondition.durationSeconds.toString())
        binding.etStopClicks.setText(cfg.stopCondition.maxClicks.toString())

        binding.swAntiDetection.isChecked = cfg.antiDetection.enabled
        binding.etJitterMs.setText(cfg.antiDetection.timeJitterMs.toString())
        binding.etJitterPx.setText(cfg.antiDetection.posJitterPx.toString())

        when (cfg.volumeTriggerMode ?: VolumeTriggerMode.OFF) {
            VolumeTriggerMode.TOGGLE_AUTO -> binding.rbVolToggle.isChecked = true
            VolumeTriggerMode.BURST_CLICK -> binding.rbVolBurst.isChecked = true
            VolumeTriggerMode.OFF -> binding.rbVolOff.isChecked = true
        }

        val wl = cfg.appWhitelist ?: AppWhitelistConfig()
        binding.swAppWhitelist.isChecked = wl.enabled
        binding.etWhitelistPackages.setText(wl.allowedPackages.joinToString(", "))

        updateProfileChipHighlights(PresetRepository.activeProfileIndex)
    }

    private fun refreshStatusUi() {
        val hasOverlay = Settings.canDrawOverlays(this)
        val hasAcc = AutoClickAccessibilityService.isConnected()

        binding.viewAccessibilityDot.setBackgroundResource(
            if (hasAcc) R.drawable.bg_status_dot_on else R.drawable.bg_status_dot_off
        )
        binding.tvAccessibilityStatus.text =
            if (hasAcc) "Trợ năng: Đang hoạt động"
            else "Trợ năng: Chưa bật"
        binding.tvAccessibilityStatus.setTextColor(
            getColor(if (hasAcc) R.color.accent_green else R.color.text_primary)
        )
        binding.btnGrantAccessibility.text = if (hasAcc) "Cài đặt" else "Bật ngay"
        binding.btnGrantAccessibility.backgroundTintList = ColorStateList.valueOf(
            getColor(if (hasAcc) R.color.surface_elevated else R.color.accent_cyan)
        )
        binding.btnGrantAccessibility.setTextColor(
            getColor(if (hasAcc) R.color.text_primary else R.color.accent_cyan_text)
        )

        binding.viewOverlayDot.setBackgroundResource(
            if (hasOverlay) R.drawable.bg_status_dot_on else R.drawable.bg_status_dot_off
        )
        binding.tvOverlayStatus.text =
            if (hasOverlay) "Hiển thị nổi: Đã cấp"
            else "Hiển thị nổi: Chưa cấp"
        binding.tvOverlayStatus.setTextColor(
            getColor(if (hasOverlay) R.color.accent_green else R.color.text_primary)
        )

        val running = FloatingOverlayService.isServiceRunning
        when {
            running -> {
                binding.layoutHeroStatusBadge.setBackgroundResource(R.drawable.bg_status_badge_running)
                binding.ivHeroStatusIcon.setImageResource(R.drawable.ic_play)
                binding.ivHeroStatusIcon.setColorFilter(getColor(R.color.accent_green))
                binding.tvHeroStatus.text = "Đang bật thanh nổi"
                binding.tvHeroStatus.setTextColor(getColor(R.color.accent_green))

                binding.btnToggleOverlay.text = "TẮT THANH ĐIỀU KHIỂN NỔI"
                binding.btnToggleOverlay.setIconResource(R.drawable.ic_stop)
                binding.btnToggleOverlay.setTextColor(0xFFFFFFFF.toInt())
                binding.btnToggleOverlay.iconTint = ColorStateList.valueOf(0xFFFFFFFF.toInt())
                binding.btnToggleOverlay.backgroundTintList = ColorStateList.valueOf(getColor(R.color.accent_red))
            }
            !hasAcc || !hasOverlay -> {
                binding.layoutHeroStatusBadge.setBackgroundResource(R.drawable.bg_status_badge_warning)
                binding.ivHeroStatusIcon.setImageResource(R.drawable.ic_warning)
                binding.ivHeroStatusIcon.setColorFilter(getColor(R.color.accent_amber))
                binding.tvHeroStatus.text = "Thiếu quyền hệ thống"
                binding.tvHeroStatus.setTextColor(getColor(R.color.accent_amber))

                binding.btnToggleOverlay.text = "BẬT THANH ĐIỀU KHIỂN NỔI"
                binding.btnToggleOverlay.setIconResource(R.drawable.ic_play)
                binding.btnToggleOverlay.setTextColor(getColor(R.color.accent_cyan_text))
                binding.btnToggleOverlay.iconTint = ColorStateList.valueOf(getColor(R.color.accent_cyan_text))
                binding.btnToggleOverlay.backgroundTintList = ColorStateList.valueOf(getColor(R.color.accent_cyan))
            }
            else -> {
                binding.layoutHeroStatusBadge.setBackgroundResource(R.drawable.bg_status_badge_idle)
                binding.ivHeroStatusIcon.setImageResource(R.drawable.ic_stop)
                binding.ivHeroStatusIcon.setColorFilter(getColor(R.color.text_muted))
                binding.tvHeroStatus.text = "Đã dừng • Sẵn sàng"
                binding.tvHeroStatus.setTextColor(getColor(R.color.text_secondary))

                binding.btnToggleOverlay.text = "BẬT THANH ĐIỀU KHIỂN NỔI"
                binding.btnToggleOverlay.setIconResource(R.drawable.ic_play)
                binding.btnToggleOverlay.setTextColor(getColor(R.color.accent_cyan_text))
                binding.btnToggleOverlay.iconTint = ColorStateList.valueOf(getColor(R.color.accent_cyan_text))
                binding.btnToggleOverlay.backgroundTintList = ColorStateList.valueOf(getColor(R.color.accent_cyan))
            }
        }
    }
}
