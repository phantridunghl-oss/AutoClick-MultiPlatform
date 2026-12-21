package com.autoclicker.android.util

import android.content.Context
import android.content.Intent
import android.net.Uri
import android.os.Build
import android.provider.Settings
import androidx.core.content.FileProvider
import org.json.JSONObject
import java.io.File
import java.io.FileOutputStream
import java.net.HttpURLConnection
import java.net.URL

object AppUpdater {
    const val CURRENT_VERSION = "1.4.1"
    const val LATEST_RELEASE_URL =
        "https://api.github.com/repos/phantridunghl-oss/AutoClick-MultiPlatform/releases/latest"

    data class UpdateInfo(
        val hasUpdate: Boolean,
        val tagName: String,
        val downloadUrl: String,
        val htmlUrl: String
    )

    private fun parseVersion(tag: String): List<Int> {
        val cleaned = tag.trim().removePrefix("v").removePrefix("V")
        val nums = Regex("\\d+").findAll(cleaned).mapNotNull { it.value.toIntOrNull() }.toList()
        return if (nums.isEmpty()) listOf(0) else nums
    }

    fun isNewerVersion(latestTag: String, currentVersion: String = CURRENT_VERSION): Boolean {
        val latest = parseVersion(latestTag)
        val current = parseVersion(currentVersion)
        val maxLen = maxOf(latest.size, current.size)
        for (i in 0 until maxLen) {
            val l = latest.getOrElse(i) { 0 }
            val c = current.getOrElse(i) { 0 }
            if (l != c) return l > c
        }
        return false
    }

    fun checkLatestRelease(currentVersion: String = CURRENT_VERSION): UpdateInfo? {
        return runCatching {
            val conn = (URL(LATEST_RELEASE_URL).openConnection() as HttpURLConnection).apply {
                requestMethod = "GET"
                connectTimeout = 8000
                readTimeout = 8000
                setRequestProperty("Accept", "application/vnd.github+json")
                setRequestProperty("User-Agent", "AutoClickerPro-Android/$currentVersion")
            }
            try {
                if (conn.responseCode !in 200..299) return@runCatching null
                val body = conn.inputStream.bufferedReader(Charsets.UTF_8).use { it.readText() }
                val json = JSONObject(body)
                val tagName = json.optString("tag_name", "").trim()
                val htmlUrl = json.optString("html_url", "").trim()
                val assets = json.optJSONArray("assets")

                var apkUrl = ""
                if (assets != null) {
                    for (i in 0 until assets.length()) {
                        val obj = assets.optJSONObject(i) ?: continue
                        val name = obj.optString("name", "")
                        if (name.equals("AutoClicker-Android.apk", ignoreCase = true)) {
                            apkUrl = obj.optString("browser_download_url", "")
                            break
                        }
                    }
                    if (apkUrl.isBlank()) {
                        for (i in 0 until assets.length()) {
                            val obj = assets.optJSONObject(i) ?: continue
                            val name = obj.optString("name", "")
                            if (name.endsWith(".apk", ignoreCase = true)) {
                                apkUrl = obj.optString("browser_download_url", "")
                                break
                            }
                        }
                    }
                }

                UpdateInfo(
                    hasUpdate = tagName.isNotBlank() && isNewerVersion(tagName, currentVersion),
                    tagName = tagName,
                    downloadUrl = apkUrl,
                    htmlUrl = htmlUrl
                )
            } finally {
                conn.disconnect()
            }
        }.getOrNull()
    }

    fun downloadApk(
        context: Context,
        downloadUrl: String,
        onProgress: (Int) -> Unit
    ): File {
        val outFile = File(context.cacheDir, "AutoClicker-Android-update.apk")
        if (outFile.exists()) outFile.delete()

        val conn = (URL(downloadUrl).openConnection() as HttpURLConnection).apply {
            requestMethod = "GET"
            instanceFollowRedirects = true
            connectTimeout = 15000
            readTimeout = 60000
            setRequestProperty("User-Agent", "AutoClickerPro-Android/$CURRENT_VERSION")
        }
        try {
            val total = conn.contentLengthLong.coerceAtLeast(0L)
            var downloaded = 0L
            conn.inputStream.use { input ->
                FileOutputStream(outFile).use { output ->
                    val buffer = ByteArray(16 * 1024)
                    while (true) {
                        val read = input.read(buffer)
                        if (read <= 0) break
                        output.write(buffer, 0, read)
                        downloaded += read
                        if (total > 0L) {
                            onProgress(((downloaded * 100L) / total).toInt().coerceIn(0, 100))
                        }
                    }
                    output.flush()
                }
            }
        } finally {
            conn.disconnect()
        }
        return outFile
    }

    fun installApk(context: Context, apkFile: File): Boolean {
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.O) {
            if (!context.packageManager.canRequestPackageInstalls()) {
                val permIntent = Intent(
                    Settings.ACTION_MANAGE_UNKNOWN_APP_SOURCES,
                    Uri.parse("package:${context.packageName}")
                ).apply {
                    addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)
                }
                context.startActivity(permIntent)
                return false
            }
        }
        val uri = FileProvider.getUriForFile(
            context,
            "${context.packageName}.fileprovider",
            apkFile
        )
        val installIntent = Intent(Intent.ACTION_VIEW).apply {
            setDataAndType(uri, "application/vnd.android.package-archive")
            addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION or Intent.FLAG_ACTIVITY_NEW_TASK)
        }
        context.startActivity(installIntent)
        return true
    }
}
