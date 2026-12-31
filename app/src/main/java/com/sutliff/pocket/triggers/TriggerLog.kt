package com.sutliff.pocket.triggers

import android.content.Context
import android.util.Log
import com.sutliff.pocket.data.CorruptQuarantinePolicy
import com.sutliff.pocket.tools.AtomicFileWrite
import com.sutliff.pocket.tools.BoundedFileRead
import com.sutliff.pocket.tools.StaleTempPolicy
import kotlinx.serialization.Serializable
import kotlinx.serialization.decodeFromString
import kotlinx.serialization.encodeToString
import kotlinx.serialization.json.Json
import java.io.File

/**
 * Small on-device activity log for notification triggers so the user can see
 * "wtf it's doing" from Settings (and we can debug over ADB via the file).
 * Bounded to the most recent [MAX] entries. No notification bodies beyond a
 * short preview; no PII beyond the source package name.
 */
object TriggerLog {
    private const val MAX = 100
    private const val FILE = "trigger_log.json"
    private const val TAG = "TriggerLog"
    private val json = Json { ignoreUnknownKeys = true }
    private val lock = Any()

    @Serializable
    data class Entry(
        val ts: Long,
        val event: String,
        val pkg: String = "",
        val preview: String = "",
        val detail: String = ""
    )

    fun append(context: Context, entry: Entry) {
        try {
            synchronized(lock) {
                val f = file(context)
                val list = readUnlocked(f).toMutableList()
                list.add(TriggerLogPolicy.cap(entry))
                val trimmed = if (list.size > MAX) list.takeLast(MAX) else list
                AtomicFileWrite.writeTextAtomic(f, json.encodeToString(trimmed))
            }
        } catch (e: kotlinx.coroutines.CancellationException) {
            throw e
        } catch (_: Exception) {
            // never crash the trigger path because of logging
        }
    }

    fun read(context: Context): List<Entry> = try {
        synchronized(lock) { readUnlocked(file(context)) }
    } catch (e: kotlinx.coroutines.CancellationException) {
        throw e
    } catch (_: Exception) { emptyList() }

    fun clear(context: Context) {
        try { synchronized(lock) { file(context).delete() } } catch (e: kotlinx.coroutines.CancellationException) {
            throw e
        } catch (_: Exception) {}
    }

    private fun file(context: Context): File = File(context.filesDir, FILE)

    private fun readUnlocked(f: File): List<Entry> {
        // Best-effort GC of AtomicFileWrite temps orphaned by process death (task 131).
        StaleTempPolicy.pruneStaleTemps(f.parentFile)
        if (!f.exists()) return emptyList()
        return try {
            json.decodeFromString<List<Entry>>(BoundedFileRead.readTextBounded(f))
        } catch (e: kotlinx.coroutines.CancellationException) {
            throw e
        } catch (_: Exception) {
            // Quarantine the unreadable/oversized log so it is preserved for inspection and
            // cannot be silently overwritten by the next append().
            quarantineCorrupt(f)
            emptyList()
        }
    }

    private fun quarantineCorrupt(target: File) {
        try {
            if (!target.exists()) return
            val quarantined = File(target.parentFile, target.name + ".corrupt." + System.currentTimeMillis())
            if (target.renameTo(quarantined)) {
                Log.w(TAG, "quarantined corrupt trigger log ${target.name} -> ${quarantined.name}")
            } else {
                // Best effort: remove the corrupt/oversized file so future reads/appends can recover.
                target.delete()
                Log.w(TAG, "deleted corrupt trigger log ${target.name} (quarantine rename failed)")
            }
            CorruptQuarantinePolicy.pruneCorruptSiblings(target)
        } catch (e: kotlinx.coroutines.CancellationException) {
            throw e
        } catch (_: Exception) {
            // Best effort: never throw into trigger/logging paths.
        }
    }
}
