package com.autoclicker.android.data

import android.content.Context
import com.autoclicker.android.model.AppConfig
import com.google.gson.GsonBuilder
import java.io.File

object PresetRepository {
    private val gson = GsonBuilder().setPrettyPrinting().create()
    private const val DEFAULT_FILE = "autoclick_active_config.json"

    @Volatile
    var activeConfig: AppConfig = AppConfig()
        private set

    fun updateConfig(config: AppConfig, context: Context? = null) {
        activeConfig = config.normalized()
        context?.let { saveDefault(it) }
    }

    fun toJson(config: AppConfig = activeConfig): String {
        return gson.toJson(config.normalized())
    }

    fun fromJson(json: String): AppConfig {
        val parsed = gson.fromJson(json, AppConfig::class.java) ?: AppConfig()
        return parsed.normalized()
    }

    fun saveDefault(context: Context) {
        runCatching {
            val file = File(context.filesDir, DEFAULT_FILE)
            file.writeText(toJson(activeConfig), Charsets.UTF_8)
        }
    }

    fun loadDefault(context: Context): AppConfig {
        val file = File(context.filesDir, DEFAULT_FILE)
        if (!file.exists()) return activeConfig
        return runCatching {
            val loaded = fromJson(file.readText(Charsets.UTF_8))
            activeConfig = loaded
            loaded
        }.getOrDefault(activeConfig)
    }
}
