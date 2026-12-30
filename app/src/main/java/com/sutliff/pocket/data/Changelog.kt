package com.sutliff.pocket.data

import android.content.Context
import android.util.Log
import com.sutliff.pocket.BuildConfig
import com.sutliff.pocket.tools.BoundedProcessOutput
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext
import kotlinx.serialization.Serializable
import kotlinx.serialization.decodeFromString
import kotlinx.serialization.json.Json

private const val TAG = "Changelog"

// Bundled release notes are a few KiB; 1 MiB is a generous ceiling so a
// bloated or corrupted asset cannot OOM the first-launch UI (task 127).
private const val MAX_CHANGELOG_BYTES = 1024 * 1024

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
 * Returns empty list on any failure (missing asset, parse error, oversized
 * asset) — fail-soft.
 *
 * Task 127: the asset is read through BoundedProcessOutput.readBounded (the
 * SeedConfig task-50 pattern) so a hostile/bloated bundled asset cannot OOM,
 * and the read runs on Dispatchers.IO because callers sit on the
 * composition/main dispatcher (ChatScreen init, WhatsNewScreen). A cancelled
 * load rethrows CancellationException instead of being mis-logged as a
 * parse failure.
 */
suspend fun loadChangelog(context: Context): List<ChangelogEntry> =
    withContext(Dispatchers.IO) {
        try {
            val read = context.assets.open("changelog.json").use { stream ->
                BoundedProcessOutput.readBounded(stream, maxBytes = MAX_CHANGELOG_BYTES)
            }
            if (read.truncated) {
                Log.w(TAG, "changelog.json exceeds $MAX_CHANGELOG_BYTES bytes; ignoring as malformed")
                emptyList()
            } else {
                json.decodeFromString<List<ChangelogEntry>>(read.text)
            }
        } catch (e: kotlinx.coroutines.CancellationException) {
            throw e
        } catch (e: Exception) {
            Log.w(TAG, "Failed to load changelog.json", e)
            emptyList()
        }
    }

/**
 * Entries the user has not seen yet: versionCode > [lastSeenVersionCode] and
 * <= current BuildConfig.VERSION_CODE, sorted descending (newest first).
 */
suspend fun unseenChangelogEntries(context: Context, lastSeenVersionCode: Int): List<ChangelogEntry> {
    val current = BuildConfig.VERSION_CODE
    return loadChangelog(context)
        .filter { it.versionCode > lastSeenVersionCode && it.versionCode <= current }
        .sortedByDescending { it.versionCode }
}

/** All entries sorted descending (newest first), for the "view anytime" screen. */
suspend fun allChangelogEntries(context: Context): List<ChangelogEntry> {
    return loadChangelog(context).sortedByDescending { it.versionCode }
}
