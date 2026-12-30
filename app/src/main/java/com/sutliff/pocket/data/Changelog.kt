package com.sutliff.pocket.data

import android.content.Context
import android.util.Log
import com.sutliff.pocket.BuildConfig
import kotlinx.serialization.Serializable
import kotlinx.serialization.decodeFromString
import kotlinx.serialization.json.Json

private const val TAG = "Changelog"

/** One release entry in assets/changelog.json. */
@Serializable
data class ChangelogEntry(
    val versionCode: Int,
    val versionName: String = "",
    val date: String = "",
    val changes: List<String> = emptyList()
)

private val json = Json { ignoreUnknownKeys = true }

/**
 * Load changelog entries from assets/changelog.json.
 * Returns empty list on any failure (missing asset, parse error) — fail-soft.
 */
fun loadChangelog(context: Context): List<ChangelogEntry> {
    return try {
        val text = context.assets.open("changelog.json").bufferedReader().use { it.readText() }
        json.decodeFromString<List<ChangelogEntry>>(text)
    } catch (e: Exception) {
        Log.w(TAG, "Failed to load changelog.json", e)
        emptyList()
    }
}

/**
 * Entries the user has not seen yet: versionCode > [lastSeenVersionCode] and
 * <= current BuildConfig.VERSION_CODE, sorted descending (newest first).
 */
fun unseenChangelogEntries(context: Context, lastSeenVersionCode: Int): List<ChangelogEntry> {
    val current = BuildConfig.VERSION_CODE
    return loadChangelog(context)
        .filter { it.versionCode > lastSeenVersionCode && it.versionCode <= current }
        .sortedByDescending { it.versionCode }
}

/** All entries sorted descending (newest first), for the "view anytime" screen. */
fun allChangelogEntries(context: Context): List<ChangelogEntry> {
    return loadChangelog(context).sortedByDescending { it.versionCode }
}
