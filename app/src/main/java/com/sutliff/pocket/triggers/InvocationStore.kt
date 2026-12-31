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
 * One agent invocation started by a trigger, kept so the user can see exactly
 * what fired and what the agent answered ("view invocations").
 *
 * Written once when the run starts (status RUNNING) and updated on completion or
 * failure, so a crashed run still leaves a visible record instead of vanishing.
 * Text fields are bounded: this is a diagnostic view, not a transcript.
 */
@Serializable
data class InvocationRecord(
    val id: String,
    val ts: Long,
    /** TriggerSource.key: notification | sms | call | manual */
    val source: String,
    /** Name of the matching rule at fire time (rules can be renamed later). */
    val ruleName: String,
    val ruleId: String = "",
    /** Sender: package name, phone number, ... */
    val sender: String = "",
    /** Short preview of the inbound event. */
    val eventPreview: String = "",
    /** The prompt handed to the agent. */
    val prompt: String = "",
    /** RUNNING | COMPLETED | FAILED */
    val status: String = STATUS_RUNNING,
    /** The agent's answer (or the error message when FAILED). */
    val result: String = "",
    val finishedTs: Long? = null
) {
    companion object {
        const val STATUS_RUNNING = "RUNNING"
        const val STATUS_COMPLETED = "COMPLETED"
        const val STATUS_FAILED = "FAILED"
    }
}

/**
 * Bounded on-device persistence for [InvocationRecord].
 *
 * Same shape as TriggerLog (JSON file in filesDir, synchronized), but keyed by
 * id so a record can be finished after its run returns. Newest last; read
 * returns oldest-first and callers reverse for display.
 */
object InvocationStore {
    private const val MAX = 50
    private const val FILE = "invocations.json"
    private const val MAX_PROMPT = 2000
    private const val MAX_RESULT = 4000
    private const val MAX_PREVIEW = 200
    private const val TAG = "InvocationStore"

    private val json = Json { ignoreUnknownKeys = true; encodeDefaults = true }
    private val lock = Any()

    fun start(
        context: Context,
        source: TriggerSource,
        rule: TriggerRule,
        sender: String,
        eventPreview: String,
        prompt: String
    ): String {
        val id = "${System.currentTimeMillis()}-${(1000..9999).random()}"
        append(context, InvocationRecord(
            id = id,
            ts = System.currentTimeMillis(),
            source = source.key,
            ruleName = rule.name,
            ruleId = rule.id,
            sender = sender.take(120),
            eventPreview = eventPreview.take(MAX_PREVIEW),
            prompt = prompt.take(MAX_PROMPT)
        ))
        return id
    }

    fun finish(context: Context, id: String, status: String, result: String) {
        try {
            synchronized(lock) {
                val f = file(context)
                val list = readUnlocked(f).map {
                    if (it.id == id) {
                        it.copy(status = status, result = result.take(MAX_RESULT), finishedTs = System.currentTimeMillis())
                    } else it
                }
                writeUnlocked(f, list)
            }
        } catch (e: kotlinx.coroutines.CancellationException) {
            throw e
        } catch (_: Exception) {
            // The trigger path must never crash because of bookkeeping.
        }
    }

    fun read(context: Context): List<InvocationRecord> = try {
        synchronized(lock) { readUnlocked(file(context)) }
    } catch (e: kotlinx.coroutines.CancellationException) {
        throw e
    } catch (_: Exception) {
        emptyList()
    }

    fun clear(context: Context) {
        try { synchronized(lock) { file(context).delete() } } catch (e: kotlinx.coroutines.CancellationException) {
            throw e
        } catch (_: Exception) {}
    }

    private fun append(context: Context, record: InvocationRecord) {
        try {
            synchronized(lock) {
                val f = file(context)
                val list = readUnlocked(f).toMutableList()
                list.add(record)
                writeUnlocked(f, if (list.size > MAX) list.takeLast(MAX) else list)
            }
        } catch (e: kotlinx.coroutines.CancellationException) {
            throw e
        } catch (_: Exception) {
        }
    }

    private fun writeUnlocked(f: File, list: List<InvocationRecord>) {
        AtomicFileWrite.writeTextAtomic(f, json.encodeToString(list))
    }

    private fun file(context: Context): File = File(context.filesDir, FILE)

    private fun readUnlocked(f: File): List<InvocationRecord> {
        // Best-effort GC of AtomicFileWrite temps orphaned by process death (task 131).
        StaleTempPolicy.pruneStaleTemps(f.parentFile)
        if (!f.exists()) return emptyList()
        return try {
            json.decodeFromString<List<InvocationRecord>>(BoundedFileRead.readTextBounded(f))
        } catch (e: kotlinx.coroutines.CancellationException) {
            throw e
        } catch (_: Exception) {
            // Quarantine the unreadable/oversized store so it is preserved for inspection and
            // cannot be silently overwritten by the next append()/finish().
            quarantineCorrupt(f)
            emptyList()
        }
    }

    private fun quarantineCorrupt(target: File) {
        try {
            if (!target.exists()) return
            val quarantined = File(target.parentFile, target.name + ".corrupt." + System.currentTimeMillis())
            if (target.renameTo(quarantined)) {
                Log.w(TAG, "quarantined corrupt invocation store ${target.name} -> ${quarantined.name}")
            } else {
                // Best effort: remove the corrupt/oversized file so future reads/writes can recover.
                target.delete()
                Log.w(TAG, "deleted corrupt invocation store ${target.name} (quarantine rename failed)")
            }
            CorruptQuarantinePolicy.pruneCorruptSiblings(target)
        } catch (e: kotlinx.coroutines.CancellationException) {
            throw e
        } catch (_: Exception) {
            // Best effort: never throw into trigger paths.
        }
    }
}
