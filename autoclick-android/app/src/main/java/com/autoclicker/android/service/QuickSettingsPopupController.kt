package com.autoclicker.android.service

import android.annotation.SuppressLint
import android.content.Context
import android.graphics.Color
import android.graphics.PixelFormat
import android.graphics.drawable.GradientDrawable
import android.text.Editable
import android.text.TextWatcher
import android.view.Gravity
import android.view.LayoutInflater
import android.view.MotionEvent
import android.view.View
import android.view.WindowManager
import android.view.inputmethod.EditorInfo
import android.view.inputmethod.InputMethodManager
import android.widget.EditText
import android.widget.ImageView
import android.widget.LinearLayout
import android.widget.ScrollView
import android.widget.TextView
import android.widget.Toast
import com.autoclicker.android.R
import com.autoclicker.android.data.PresetRepository
import com.autoclicker.android.model.ColorMatcher
import com.autoclicker.android.model.PixelTriggerConfig
import com.autoclicker.android.model.PixelTriggerMode
import com.autoclicker.android.model.StopConditionType

/**
 * Manages the in-overlay Quick Settings popup (profiles & burst, pixel trigger, stop condition).
 */
class QuickSettingsPopupController(
    private val context: Context,
    private val windowManager: WindowManager,
    private val onBurstBadgeChanged: () -> Unit,
    private val onTargetsRebuilt: () -> Unit,
    private val onRequestPickPixelColor: () -> Unit,
    private val isPixelScanningProvider: () -> Boolean,
    private val onStopPixelScan: () -> Unit,
    private val onShowPickColorRequired: () -> Unit
) {
    private var quickSettingsView: View? = null
    private var quickSettingsParams: WindowManager.LayoutParams? = null
    private var quickPopupScroll: ScrollView? = null
    private var viewQuickPixelSwatch: View? = null
    private var tvQuickPixelHex: TextView? = null
    private var isClosing = false

    val isShowing: Boolean
        get() = quickSettingsView != null && !isClosing

    fun toggle() {
        if (quickSettingsView != null && !isClosing) {
            close()
        } else if (quickSettingsView == null) {
            show()
        }
    }

    fun onConfigurationChanged() {
        val view = quickSettingsView ?: return
        val params = quickSettingsParams ?: return
        val dm = context.resources.displayMetrics
        val popupWidthPx = minOf(
            (QUICK_POPUP_WIDTH_DP * dm.density).toInt(),
            (dm.widthPixels - 24).coerceAtLeast(1)
        )
        params.width = popupWidthPx
        params.x = ((dm.widthPixels - popupWidthPx) / 2).coerceAtLeast(12)
        params.y = (dm.heightPixels / 10).coerceAtLeast(24)
        runCatching { windowManager.updateViewLayout(view, params) }
        applyScrollMaxHeight()
    }

    private fun applyScrollMaxHeight() {
        val scrollView = quickPopupScroll ?: return
        val dm = context.resources.displayMetrics
        val maxScrollHeightPx = (dm.heightPixels * 0.62f).toInt()
            .coerceAtLeast((MIN_SCROLL_HEIGHT_DP * dm.density).toInt())
        scrollView.post {
            val lp = scrollView.layoutParams ?: return@post
            val contentHeight = scrollView.getChildAt(0)?.height ?: scrollView.height
            val targetH = if (contentHeight > maxScrollHeightPx) {
                maxScrollHeightPx
            } else {
                WindowManager.LayoutParams.WRAP_CONTENT
            }
            if (lp.height != targetH) {
                lp.height = targetH
                scrollView.layoutParams = lp
                scrollView.requestLayout()
            }
        }
    }

    fun setHiddenForColorPick(hidden: Boolean) {
        // Keep instant (no animation) so pixel sampling never captures the popup or waits
        quickSettingsView?.visibility = if (hidden) View.INVISIBLE else View.VISIBLE
    }

    fun updatePixelColorSwatchUi(r: Int, g: Int, b: Int, hasColor: Boolean = true) {
        val density = context.resources.displayMetrics.density
        if (!hasColor) {
            viewQuickPixelSwatch?.background = GradientDrawable().apply {
                shape = GradientDrawable.RECTANGLE
                cornerRadius = 6f * density
                setColor(Color.TRANSPARENT)
                setStroke((1f * density).toInt().coerceAtLeast(1), 0xFF64748B.toInt())
            }
            tvQuickPixelHex?.text = "Chưa lấy màu"
            return
        }
        viewQuickPixelSwatch?.background = GradientDrawable().apply {
            shape = GradientDrawable.RECTANGLE
            cornerRadius = 6f * density
            setColor(Color.rgb(r.coerceIn(0, 255), g.coerceIn(0, 255), b.coerceIn(0, 255)))
            setStroke((1f * density).toInt().coerceAtLeast(1), Color.WHITE)
        }
        tvQuickPixelHex?.text = ColorMatcher.formatHexColor(r, g, b)
    }

    @SuppressLint("InflateParams", "ClickableViewAccessibility")
    fun show() {
        if (quickSettingsView != null) return
        isClosing = false
        val view = LayoutInflater.from(context).inflate(R.layout.view_quick_settings_popup, null)
        quickSettingsView = view

        val dm = context.resources.displayMetrics
        val popupWidthPx = minOf(
            (QUICK_POPUP_WIDTH_DP * dm.density).toInt(),
            (dm.widthPixels - 24).coerceAtLeast(1)
        )

        val params = WindowManager.LayoutParams(
            popupWidthPx,
            WindowManager.LayoutParams.WRAP_CONTENT,
            WindowManager.LayoutParams.TYPE_APPLICATION_OVERLAY,
            WindowManager.LayoutParams.FLAG_NOT_FOCUSABLE,
            PixelFormat.TRANSLUCENT
        ).apply {
            gravity = Gravity.TOP or Gravity.START
            x = ((dm.widthPixels - popupWidthPx) / 2).coerceAtLeast(12)
            y = (dm.heightPixels / 10).coerceAtLeast(24)
        }
        quickSettingsParams = params

        val header = view.findViewById<LinearLayout>(R.id.quickPopupHeader)
        val scrollView = view.findViewById<ScrollView>(R.id.quickPopupScroll)
        val btnClose = view.findViewById<ImageView>(R.id.btnQuickClose)
        val btnProfile1 = view.findViewById<TextView>(R.id.btnProfile1)
        val btnProfile2 = view.findViewById<TextView>(R.id.btnProfile2)
        val btnProfile3 = view.findViewById<TextView>(R.id.btnProfile3)
        val btn10 = view.findViewById<TextView>(R.id.btnQuickBurst10)
        val btn50 = view.findViewById<TextView>(R.id.btnQuickBurst50)
        val btn100 = view.findViewById<TextView>(R.id.btnQuickBurst100)
        val etCount = view.findViewById<EditText>(R.id.etQuickBurstCount)
        val btnDelayMinus5 = view.findViewById<TextView>(R.id.btnDelayMinus5)
        val btnDelayPlus5 = view.findViewById<TextView>(R.id.btnDelayPlus5)
        val etDelay = view.findViewById<EditText>(R.id.etQuickBurstDelay)
        val btnStopInfinite = view.findViewById<TextView>(R.id.btnStopInfinite)
        val btnStopCycles = view.findViewById<TextView>(R.id.btnStopCycles)
        val btnStopDuration = view.findViewById<TextView>(R.id.btnStopDuration)
        val tvStopLabel = view.findViewById<TextView>(R.id.tvQuickStopValueLabel)
        val etStopValue = view.findViewById<EditText>(R.id.etQuickStopValue)
        val btnPixelModeChanged = view.findViewById<TextView>(R.id.btnPixelModeChanged)
        val btnPixelModeMatch = view.findViewById<TextView>(R.id.btnPixelModeMatch)
        val swatchView = view.findViewById<View>(R.id.viewQuickPixelSwatch)
        val tvPixelHex = view.findViewById<TextView>(R.id.tvQuickPixelHex)
        val btnPickColor = view.findViewById<TextView>(R.id.btnQuickPickColor)
        val etPixelTolerance = view.findViewById<EditText>(R.id.etQuickPixelTolerance)
        val btnPixelActionTap = view.findViewById<TextView>(R.id.btnPixelActionTap)
        val btnPixelActionBurst = view.findViewById<TextView>(R.id.btnPixelActionBurst)
        val btnApply = view.findViewById<TextView>(R.id.btnQuickApply)

        quickPopupScroll = scrollView
        viewQuickPixelSwatch = swatchView
        tvQuickPixelHex = tvPixelHex

        OverlayWindowHelper.attachOverlayDragListener(windowManager, header, view, params, onTap = null)
        applyScrollMaxHeight()

        var selectedStopMode = PresetRepository.activeConfig.stopCondition.mode
        var selectedPixelMode = (PresetRepository.activeConfig.pixelTrigger ?: PixelTriggerConfig()).mode
        var selectedPixelBurst = (PresetRepository.activeConfig.pixelTrigger ?: PixelTriggerConfig()).triggerBurst

        fun updateProfileChipHighlights(activeIdx: Int) {
            val chips = listOf(btnProfile1 to 0, btnProfile2 to 1, btnProfile3 to 2)
            chips.forEach { (chip, idx) ->
                val active = idx == activeIdx
                if (active) {
                    chip.setBackgroundResource(R.drawable.bg_segmented_active)
                    chip.setTextColor(0xFFFFFFFF.toInt())
                } else {
                    chip.background = null
                    chip.setTextColor(context.getColor(R.color.text_secondary))
                }
            }
        }

        fun updateBurstChipHighlights(countVal: Int?) {
            val chips = listOf(btn10 to 10, btn50 to 50, btn100 to 100)
            chips.forEach { (chip, preset) ->
                val active = countVal == preset
                chip.setBackgroundResource(
                    if (active) R.drawable.bg_chip_selected else R.drawable.bg_chip_unselected
                )
                chip.setTextColor(if (active) 0xFFFFFFFF.toInt() else 0xFFF8FAFC.toInt())
            }
        }

        fun updatePixelModeChips(mode: PixelTriggerMode) {
            selectedPixelMode = mode
            val mapping = listOf(
                btnPixelModeChanged to PixelTriggerMode.COLOR_CHANGED,
                btnPixelModeMatch to PixelTriggerMode.MATCH_COLOR
            )
            mapping.forEach { (chip, m) ->
                val active = m == mode
                if (active) {
                    chip.setBackgroundResource(R.drawable.bg_segmented_active)
                    chip.setTextColor(0xFFFFFFFF.toInt())
                } else {
                    chip.background = null
                    chip.setTextColor(context.getColor(R.color.text_secondary))
                }
            }
        }

        fun updatePixelActionChips(triggerBurst: Boolean) {
            selectedPixelBurst = triggerBurst
            val mapping = listOf(
                btnPixelActionTap to false,
                btnPixelActionBurst to true
            )
            mapping.forEach { (chip, isBurst) ->
                val active = isBurst == triggerBurst
                if (active) {
                    chip.setBackgroundResource(R.drawable.bg_segmented_active)
                    chip.setTextColor(0xFFFFFFFF.toInt())
                } else {
                    chip.background = null
                    chip.setTextColor(context.getColor(R.color.text_secondary))
                }
            }
        }

        fun updateStopModeChips(mode: StopConditionType) {
            val cfg = PresetRepository.activeConfig
            selectedStopMode = mode
            val mapping = listOf(
                btnStopInfinite to StopConditionType.INFINITE,
                btnStopCycles to StopConditionType.CYCLES,
                btnStopDuration to StopConditionType.DURATION
            )
            mapping.forEach { (chip, m) ->
                val active = m == mode
                if (active) {
                    chip.setBackgroundResource(R.drawable.bg_segmented_active)
                    chip.setTextColor(0xFFFFFFFF.toInt())
                } else {
                    chip.background = null
                    chip.setTextColor(context.getColor(R.color.text_secondary))
                }
            }
            when (mode) {
                StopConditionType.INFINITE -> {
                    tvStopLabel.text = "Không giới hạn"
                    etStopValue.isEnabled = false
                    etStopValue.alpha = 0.4f
                    etStopValue.setText("")
                }
                StopConditionType.CYCLES -> {
                    tvStopLabel.text = "Số chu kỳ:"
                    etStopValue.isEnabled = true
                    etStopValue.alpha = 1.0f
                    etStopValue.setText(cfg.stopCondition.maxCycles.toString())
                }
                StopConditionType.DURATION -> {
                    tvStopLabel.text = "Số giây:"
                    etStopValue.isEnabled = true
                    etStopValue.alpha = 1.0f
                    etStopValue.setText(cfg.stopCondition.durationSeconds.toString())
                }
                StopConditionType.MAX_CLICKS -> {
                    tvStopLabel.text = "Tổng clicks:"
                    etStopValue.isEnabled = true
                    etStopValue.alpha = 1.0f
                    etStopValue.setText(cfg.stopCondition.maxClicks.toString())
                }
            }
        }

        fun bindActiveConfigToPopup() {
            val cfg = PresetRepository.activeConfig
            val px = (cfg.pixelTrigger ?: PixelTriggerConfig()).normalized().also { cfg.pixelTrigger = it }
            updateProfileChipHighlights(PresetRepository.activeProfileIndex)
            etCount.setText(cfg.burst.count.toString())
            etDelay.setText(cfg.burst.delayMs.toString())
            updateBurstChipHighlights(cfg.burst.count)
            updateStopModeChips(cfg.stopCondition.mode)
            updatePixelModeChips(px.mode)
            updatePixelActionChips(px.triggerBurst)
            etPixelTolerance.setText(px.tolerance.toString())
            updatePixelColorSwatchUi(px.targetR, px.targetG, px.targetB, px.hasSampleColor())
        }

        bindActiveConfigToPopup()

        etCount.addTextChangedListener(object : TextWatcher {
            override fun beforeTextChanged(s: CharSequence?, start: Int, count: Int, after: Int) = Unit
            override fun onTextChanged(s: CharSequence?, start: Int, before: Int, count: Int) = Unit
            override fun afterTextChanged(s: Editable?) {
                updateBurstChipHighlights(s?.toString()?.toIntOrNull())
            }
        })

        val editFields = listOf(etCount, etDelay, etStopValue, etPixelTolerance)
        editFields.forEach { et ->
            et.setOnTouchListener { v, event ->
                if (event.action == MotionEvent.ACTION_DOWN) {
                    setQuickPopupFocusable(true, v)
                }
                false
            }
            et.setOnEditorActionListener { v, actionId, _ ->
                if (actionId == EditorInfo.IME_ACTION_DONE) {
                    setQuickPopupFocusable(false, v)
                    true
                } else {
                    false
                }
            }
        }

        fun applyNow(closeAfter: Boolean) {
            val cfg = PresetRepository.activeConfig
            setQuickPopupFocusable(false, null)
            cfg.burst.count = (etCount.text.toString().toIntOrNull() ?: cfg.burst.count).coerceIn(1, 10000)
            cfg.burst.delayMs = (etDelay.text.toString().toLongOrNull() ?: cfg.burst.delayMs).coerceAtLeast(0L)
            cfg.stopCondition.mode = selectedStopMode
            val stopVal = etStopValue.text.toString().toLongOrNull()
            when {
                selectedStopMode == StopConditionType.CYCLES && stopVal != null ->
                    cfg.stopCondition.maxCycles = stopVal.toInt().coerceAtLeast(1)
                selectedStopMode == StopConditionType.DURATION && stopVal != null ->
                    cfg.stopCondition.durationSeconds = stopVal.coerceAtLeast(1L)
                selectedStopMode == StopConditionType.MAX_CLICKS && stopVal != null ->
                    cfg.stopCondition.maxClicks = stopVal.toInt().coerceAtLeast(1)
            }
            val px = (cfg.pixelTrigger ?: PixelTriggerConfig()).also { cfg.pixelTrigger = it }
            px.mode = selectedPixelMode
            px.triggerBurst = selectedPixelBurst
            px.tolerance = (etPixelTolerance.text.toString().toIntOrNull() ?: px.tolerance).coerceIn(0, 100)
            PresetRepository.updateConfig(cfg, context)
            onBurstBadgeChanged()
            if (closeAfter) {
                close()
                Toast.makeText(
                    context,
                    "Đã áp dụng: Burst ${cfg.burst.count}x • ${cfg.burst.delayMs}ms",
                    Toast.LENGTH_SHORT
                ).show()
            }
        }

        val profileSwitchers = listOf(btnProfile1 to 0, btnProfile2 to 1, btnProfile3 to 2)
        profileSwitchers.forEach { (chip, idx) ->
            chip.setOnClickListener {
                setQuickPopupFocusable(false, null)
                PresetRepository.switchProfile(idx, context)
                bindActiveConfigToPopup()
                onTargetsRebuilt()
                onBurstBadgeChanged()
                Toast.makeText(context, "Đã chuyển sang Profile P${idx + 1}", Toast.LENGTH_SHORT).show()
            }
        }

        btn10.setOnClickListener {
            etCount.setText("10")
            applyNow(false)
        }
        btn50.setOnClickListener {
            etCount.setText("50")
            applyNow(false)
        }
        btn100.setOnClickListener {
            etCount.setText("100")
            applyNow(false)
        }

        btnDelayMinus5.setOnClickListener {
            val cur = etDelay.text.toString().toLongOrNull() ?: PresetRepository.activeConfig.burst.delayMs
            val next = (cur - 5L).coerceAtLeast(0L)
            etDelay.setText(next.toString())
            applyNow(false)
        }
        btnDelayPlus5.setOnClickListener {
            val cur = etDelay.text.toString().toLongOrNull() ?: PresetRepository.activeConfig.burst.delayMs
            val next = cur + 5L
            etDelay.setText(next.toString())
            applyNow(false)
        }

        btnStopInfinite.setOnClickListener {
            setQuickPopupFocusable(false, null)
            updateStopModeChips(StopConditionType.INFINITE)
        }
        btnStopCycles.setOnClickListener {
            setQuickPopupFocusable(false, null)
            updateStopModeChips(StopConditionType.CYCLES)
        }
        btnStopDuration.setOnClickListener {
            setQuickPopupFocusable(false, null)
            updateStopModeChips(StopConditionType.DURATION)
        }

        btnPixelModeChanged.setOnClickListener {
            setQuickPopupFocusable(false, null)
            updatePixelModeChips(PixelTriggerMode.COLOR_CHANGED)
            applyNow(false)
        }
        btnPixelModeMatch.setOnClickListener {
            setQuickPopupFocusable(false, null)
            updatePixelModeChips(PixelTriggerMode.MATCH_COLOR)
            applyNow(false)
            if (isPixelScanningProvider() && !(PresetRepository.activeConfig.pixelTrigger?.hasSampleColor() == true)) {
                onStopPixelScan()
                onShowPickColorRequired()
            }
        }
        btnPixelActionTap.setOnClickListener {
            setQuickPopupFocusable(false, null)
            updatePixelActionChips(false)
            applyNow(false)
        }
        btnPixelActionBurst.setOnClickListener {
            setQuickPopupFocusable(false, null)
            updatePixelActionChips(true)
            applyNow(false)
        }
        btnPickColor.setOnClickListener {
            setQuickPopupFocusable(false, null)
            onRequestPickPixelColor()
        }

        btnApply.setOnClickListener { applyNow(true) }
        btnClose.setOnClickListener { close() }

        windowManager.addView(view, params)
        OverlayAnimHelper.animatePopupIn(view, OverlayAnimHelper.POPUP_DURATION_MS)
    }

    private fun setQuickPopupFocusable(focusable: Boolean, targetEdit: View?) {
        val view = quickSettingsView ?: return
        val params = quickSettingsParams ?: return
        val imm = context.getSystemService(Context.INPUT_METHOD_SERVICE) as InputMethodManager

        if (focusable) {
            if ((params.flags and WindowManager.LayoutParams.FLAG_NOT_FOCUSABLE) != 0) {
                params.flags = params.flags and WindowManager.LayoutParams.FLAG_NOT_FOCUSABLE.inv()
                runCatching { windowManager.updateViewLayout(view, params) }
            }
            targetEdit?.post {
                targetEdit.requestFocus()
                imm.showSoftInput(targetEdit, InputMethodManager.SHOW_IMPLICIT)
            }
        } else {
            val token = targetEdit?.windowToken ?: view.windowToken
            if (token != null) {
                imm.hideSoftInputFromWindow(token, 0)
            }
            if ((params.flags and WindowManager.LayoutParams.FLAG_NOT_FOCUSABLE) == 0) {
                params.flags = params.flags or WindowManager.LayoutParams.FLAG_NOT_FOCUSABLE
                runCatching { windowManager.updateViewLayout(view, params) }
            }
        }
    }

    fun close(immediate: Boolean = false) {
        val view = quickSettingsView ?: return
        if (isClosing && !immediate) return
        setQuickPopupFocusable(false, null)
        if (immediate) {
            view.animate().cancel()
            runCatching { windowManager.removeView(view) }
            if (quickSettingsView === view) {
                quickSettingsView = null
                quickSettingsParams = null
                quickPopupScroll = null
                viewQuickPixelSwatch = null
                tvQuickPixelHex = null
            }
            isClosing = false
            return
        }
        isClosing = true
        OverlayAnimHelper.animatePopupOut(view, OverlayAnimHelper.POPUP_DURATION_MS) {
            runCatching { windowManager.removeView(view) }
            if (quickSettingsView === view) {
                quickSettingsView = null
                quickSettingsParams = null
                quickPopupScroll = null
                viewQuickPixelSwatch = null
                tvQuickPixelHex = null
            }
            isClosing = false
        }
    }

    companion object {
        private const val QUICK_POPUP_WIDTH_DP = 320
        private const val MIN_SCROLL_HEIGHT_DP = 180
    }
}
