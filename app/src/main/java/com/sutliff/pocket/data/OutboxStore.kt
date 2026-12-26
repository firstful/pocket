package com.sutliff.pocket.data

import android.content.Context
import com.sutliff.pocket.tools.BoundedFileRead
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
 */
class OutboxStore(context: Context) {

    private val json = Json { ignoreUnknownKeys = true }
    private val file = File(context.filesDir, "outbox.json")

    @Synchronized
    fun load(): List<QueuedMessage> {
        if (!file.exists()) return emptyList()
        return try {
            json.decodeFromString<List<QueuedMessage>>(BoundedFileRead.readTextBounded(file))
        } catch (e: Exception) {
            // Quarantine the unreadable/oversized store so it is preserved for inspection and
            // cannot poison future loads; then start fresh. Do NOT just return empty while leaving
            // the bad file in place — that would let the next add() overwrite it silently.
            quarantineCorrupt(file)
            emptyList()
        }
    }

    @Synchronized
    fun entriesFor(sessionId: String): List<QueuedMessage> =
        load().filter { it.sessionId == sessionId }.sortedBy { it.timestamp }

    @Synchronized
    fun add(message: QueuedMessage) {
        write(load() + message)
    }

    @Synchronized
    fun remove(message: QueuedMessage) {
        write(
            load().filterNot {
                it.timestamp == message.timestamp && it.sessionId == message.sessionId && it.text == message.text
            }
        )
    }

    @Synchronized
    fun removeForSession(sessionId: String) {
        write(load().filterNot { it.sessionId == sessionId })
    }

    private fun write(messages: List<QueuedMessage>) {
        try {
            val capped = OutboxPolicy.trim(messages)
            val tmp = File(file.parentFile, file.name + ".tmp")
            tmp.writeText(json.encodeToString(capped))
            if (!tmp.renameTo(file)) {
                // POSIX rename replaces atomically; fall back to replace-on-delete.
                file.delete()
                tmp.renameTo(file)
            }
        } catch (e: Exception) {
            // Best effort: keep the previous file rather than throwing into UI paths.
        }
    }

    private fun quarantineCorrupt(target: File) {
        try {
            if (!target.exists()) return
            val quarantined = File(target.parentFile, target.name + ".corrupt." + System.currentTimeMillis())
            if (!target.renameTo(quarantined)) {
                // Best effort: remove the corrupt/oversized file so future loads/adds can recover.
                target.delete()
            }
        } catch (_: Exception) {
            // Best effort: never throw into UI/call paths.
        }
    }
}
