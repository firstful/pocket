package com.sutliff.pocket.data

import kotlinx.serialization.encodeToString
import kotlinx.serialization.json.Json
import java.io.File

/**
 * Pure-JVM cap/trim decisions for [com.sutliff.pocket.agent.AgentSessionManager] session writes.
 *
 * Session JSON is read back via BoundedFileRead.readTextBounded (4 MiB cap).
 * A long conversation (tool output, big assistant replies) can grow the
 * serialized session past that cap; before this, saveSession() wrote it
 * uncapped and every read site silently treated the oversized file as
 * corrupt/unreadable (returning null/skip) with no quarantine - the session
 * became permanently inaccessible. [trimToFit] drops oldest messages
 * (keeping the latest turn, messages.size >= 1) until the serialized JSON
 * fits [maxBytes] so a saved session can always be read back. Pure JVM (no
 * Android) so the decisions are unit-tested on the host JVM.
 */
object SessionPolicy {

    /** Default session size cap (bytes). Matches AgentSessionManager.MAX_SESSION_BYTES. */
    const val MAX_SESSION_BYTES: Long = 4L * 1024L * 1024L

    /**
     * Max session files decoded per list call. List callers (session drawer,
     * resume-latest pick, auto-archive sweep) used to decode EVERY session
     * file (each up to [MAX_SESSION_BYTES]) on every call, and nothing prunes
     * old/archived sessions, so resume cost grew without bound.
     */
    const val MAX_SESSION_FILES_PER_LIST: Int = 50

    /**
     * Select the newest session files by last-modified time (name tie-break
     * for determinism), capped at [maxFiles]. Non-regular files and
     * non-`.json` files (including quarantined siblings) are ignored;
     * null/empty input yields an empty list. Selection only -- the caller
     * still decodes the returned files and filters archived/active itself,
     * so a window full of archived files can crowd out older active ones
     * from list output (they remain loadable by id; nothing is deleted).
     */
    fun selectNewestByMtime(
        files: Array<out File>?,
        maxFiles: Int = MAX_SESSION_FILES_PER_LIST,
    ): List<File> {
        if (files.isNullOrEmpty()) return emptyList()
        return files
            .filter { it.isFile && it.extension == "json" }
            .sortedWith(compareByDescending<File> { it.lastModified() }.thenBy { it.name })
            .take(maxFiles.coerceAtLeast(0))
    }

    /**
     * Return a copy of [session] whose serialized JSON (via [json]) is <= [maxBytes].
     * Drops the oldest messages first, preserving order of kept messages, and always
     * keeps at least the latest message when [session].messages is non-empty. If a
     * single-message (or metadata-only) session still exceeds [maxBytes], it is
     * returned as-is (best effort; the caller writes it and the read cap/quarantine
     * handles the extreme case).
     */
    fun trimToFit(
        session: ChatSession,
        json: Json,
        maxBytes: Long = MAX_SESSION_BYTES,
    ): ChatSession {
        val limit = if (maxBytes < 0) 0L else maxBytes
        if (session.messages.isEmpty()) return session
        var messages = session.messages
        // Fast path: already fits.
        if (json.encodeToString(session.copy(messages = messages)).toByteArray(Charsets.UTF_8).size.toLong() <= limit) {
            return session
        }
        // Drop oldest messages until it fits or only the latest remains.
        while (messages.size > 1) {
            messages = messages.drop(1)
            val candidate = session.copy(messages = messages)
            if (json.encodeToString(candidate).toByteArray(Charsets.UTF_8).size.toLong() <= limit) {
                return candidate
            }
        }
        // Only the latest message remains; return it even if still over (best effort).
        return session.copy(messages = messages)
    }
}
