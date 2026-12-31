package com.sutliff.pocket.data

import android.content.Context
import android.util.Log
import com.sutliff.pocket.tools.AtomicFileWrite
import com.sutliff.pocket.tools.BoundedFileRead
import com.sutliff.pocket.tools.StaleTempPolicy
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext
import kotlinx.serialization.decodeFromString
import kotlinx.serialization.encodeToString
import kotlinx.serialization.json.Json
import java.io.File

/**
 * Durable outbox for messages composed while offline (or while a backlog existed).
 *
 * Stored as JSON in filesDir/outbox.json — same storage style as the session store, so queued
 * messages survive app restarts and process death. Writes are atomic (tmp file + rename) so a
 * crash mid-write can never corrupt/lose the queue.
 *
 * Writes are capped via [OutboxPolicy] (max messages + per-message text) so the serialized
 * outbox stays under the bounded-read cap. If an on-disk file is oversized/corrupt, load()
 * quarantines it (renames to *.corrupt.<ts>) instead of silently returning empty and letting the
 * next add() overwrite/lose it.
 *
 * Every public operation is `suspend` and dispatches its file IO internally via
 * `withContext(Dispatchers.IO)` (task 111, completing the task-110 dispatcher move), so the
 * chat UI (Main) never blocks on the bounded read / atomic write. The actual work lives in
 * `@Synchronized` private sync impls invoked inside the IO block: the coroutine never suspends
 * while holding the monitor (no suspension points inside the sync impls), so the original
 * synchronized semantics -- including reentrant nested load() calls on the IO thread -- are
 * preserved exactly.
 */
class OutboxStore(context: Context) {

    private val json = Json { ignoreUnknownKeys = true }
    private val file = File(context.filesDir, "outbox.json")
    private val tag = "OutboxStore"

    suspend fun load(): List<QueuedMessage> = withContext(Dispatchers.IO) { loadSync() }

    @Synchronized
    private fun loadSync(): List<QueuedMessage> {
        // Best-effort GC of AtomicFileWrite temps orphaned by process death (task 131).
        StaleTempPolicy.pruneStaleTemps(file.parentFile)
        if (!file.exists()) return emptyList()
        return try {
            json.decodeFromString<List<QueuedMessage>>(BoundedFileRead.readTextBounded(file))
        } catch (e: kotlinx.coroutines.CancellationException) {
            throw e
        } catch (e: Exception) {
            // Quarantine the unreadable/oversized store so it is preserved for inspection and
            // cannot poison future loads; then start fresh. Do NOT just return empty while leaving
            // the bad file in place — that would let the next add() overwrite it silently.
            quarantineCorrupt(file)
            emptyList()
        }
    }

    suspend fun entriesFor(sessionId: String): List<QueuedMessage> =
        withContext(Dispatchers.IO) { entriesForSync(sessionId) }

    @Synchronized
    private fun entriesForSync(sessionId: String): List<QueuedMessage> =
        loadSync().filter { it.sessionId == sessionId }.sortedBy { it.timestamp }

    suspend fun add(message: QueuedMessage): Boolean {
        return withContext(Dispatchers.IO) { addSync(message) }
    }

    @Synchronized
    private fun addSync(message: QueuedMessage): Boolean {
        return write(loadSync() + message)
    }

    suspend fun remove(message: QueuedMessage) {
        withContext(Dispatchers.IO) { removeSync(message) }
    }

    @Synchronized
    private fun removeSync(message: QueuedMessage) {
        write(
            loadSync().filterNot {
                it.timestamp == message.timestamp && it.sessionId == message.sessionId && it.text == message.text
            }
        )
    }

    suspend fun removeForSession(sessionId: String) {
        withContext(Dispatchers.IO) { removeForSessionSync(sessionId) }
    }

    @Synchronized
    private fun removeForSessionSync(sessionId: String) {
        write(loadSync().filterNot { it.sessionId == sessionId })
    }

    private fun write(messages: List<QueuedMessage>): Boolean {
        return try {
            val capped = OutboxPolicy.trim(messages)
            AtomicFileWrite.writeTextAtomic(file, json.encodeToString(capped))
            true
        } catch (e: kotlinx.coroutines.CancellationException) {
            throw e
        } catch (e: Exception) {
            Log.w(tag, "outbox write failed; keeping previous file", e)
            // Best effort: keep the previous file rather than throwing into UI paths.
            false
        }
    }

    private fun quarantineCorrupt(target: File) {
        try {
            if (!target.exists()) return
            val quarantined = File(target.parentFile, target.name + ".corrupt." + System.currentTimeMillis())
            if (target.renameTo(quarantined)) {
                Log.w(tag, "quarantined corrupt outbox ${target.name} -> ${quarantined.name}")
            } else {
                // Best effort: remove the corrupt/oversized file so future loads/adds can recover.
                target.delete()
                Log.w(tag, "deleted corrupt outbox ${target.name} (quarantine rename failed)")
            }
            CorruptQuarantinePolicy.pruneCorruptSiblings(target)
        } catch (_: Exception) {
            // Best effort: never throw into UI/call paths.
        }
    }
}
