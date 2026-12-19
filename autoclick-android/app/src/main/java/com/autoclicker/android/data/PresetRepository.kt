package com.autoclicker.android.data

import android.content.Context
import com.autoclicker.android.model.AppConfig
import com.google.gson.GsonBuilder
import java.io.File

data class ProfilesStore(
    var activeProfileIndex: Int = 0,
    var profiles: MutableList<AppConfig> = mutableListOf(AppConfig(), AppConfig(), AppConfig())
)

object PresetRepository {
    private val gson = GsonBuilder().setPrettyPrinting().create()
    private const val DEFAULT_FILE = "autoclick_active_config.json"
    private const val PROFILES_FILE = "profiles_v120.json"
    const val PROFILE_COUNT = 3

    @Volatile
    var activeProfileIndex: Int = 0
        private set

    private var profiles: MutableList<AppConfig> =
        MutableList(PROFILE_COUNT) { AppConfig() }

    @Volatile
    var activeConfig: AppConfig = profiles[0]
        private set

    private fun ensureProfiles() {
        while (profiles.size < PROFILE_COUNT) {
            profiles.add(AppConfig())
        }
        activeProfileIndex = activeProfileIndex.coerceIn(0, PROFILE_COUNT - 1)
        activeConfig = profiles[activeProfileIndex].normalized()
    }

    fun updateConfig(config: AppConfig, context: Context? = null) {
        val normalized = config.normalized()
        ensureProfiles()
        profiles[activeProfileIndex] = normalized
        activeConfig = normalized
        context?.let { saveProfiles(it) }
    }

    fun switchProfile(index: Int, context: Context): AppConfig {
        val safeIdx = index.coerceIn(0, PROFILE_COUNT - 1)
        ensureProfiles()
        profiles[activeProfileIndex] = activeConfig.normalized()
        activeProfileIndex = safeIdx
        activeConfig = profiles[activeProfileIndex].normalized()
        saveProfiles(context)
        return activeConfig
    }

    fun toJson(config: AppConfig = activeConfig): String {
        return gson.toJson(config.normalized())
    }

    fun fromJson(json: String): AppConfig {
        val parsed = gson.fromJson(json, AppConfig::class.java) ?: AppConfig()
        return parsed.normalized()
    }

    fun saveProfiles(context: Context) {
        runCatching {
            ensureProfiles()
            profiles[activeProfileIndex] = activeConfig.normalized()
            val store = ProfilesStore(
                activeProfileIndex = activeProfileIndex,
                profiles = profiles
            )
            val file = File(context.filesDir, PROFILES_FILE)
            file.writeText(gson.toJson(store), Charsets.UTF_8)
        }
    }

    fun loadProfiles(context: Context): AppConfig {
        val file = File(context.filesDir, PROFILES_FILE)
        if (file.exists()) {
            val loaded = runCatching {
                val store = gson.fromJson(file.readText(Charsets.UTF_8), ProfilesStore::class.java)
                if (store != null && store.profiles.isNotEmpty()) {
                    profiles = store.profiles.map { it.normalized() }.toMutableList()
                    activeProfileIndex = store.activeProfileIndex.coerceIn(0, PROFILE_COUNT - 1)
                    ensureProfiles()
                }
                activeConfig
            }.getOrNull()
            if (loaded != null) return loaded
        }

        // Migrate legacy single config into P1 on first v1.2.0 launch
        val legacy = File(context.filesDir, DEFAULT_FILE)
        if (legacy.exists()) {
            runCatching {
                val cfg = fromJson(legacy.readText(Charsets.UTF_8))
                profiles[0] = cfg
                activeProfileIndex = 0
                activeConfig = cfg
                saveProfiles(context)
            }
        } else {
            ensureProfiles()
        }
        return activeConfig
    }

    fun saveDefault(context: Context) {
        saveProfiles(context)
    }

    fun loadDefault(context: Context): AppConfig {
        return loadProfiles(context)
    }
}
