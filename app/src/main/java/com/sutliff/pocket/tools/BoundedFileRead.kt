package com.sutliff.pocket.tools

import java.io.ByteArrayOutputStream
import java.io.File
import java.io.FileInputStream

/**
 * Bounded whole-file text read for on-disk JSON stores (sessions, outbox,
 * trigger log, invocations).
 *
 * Why this exists: those stores used to load their JSON file with an
 * unbounded whole-file read. A long session (tool output accumulates in
 * the persisted messages) or a corrupted/hostile store file can be
 * arbitrarily large, and reading it whole can OOM the app on load.
 *
 * [readTextBounded] checks the file length against a caller-supplied cap
 * BEFORE reading, then reads in capped chunks and re-checks the total
 * against the cap (a file that grows past the cap mid-read is rejected
 * too). Oversized, missing, or non-regular files throw
 * [IllegalStateException] so callers' existing catch / null / empty-list
 * paths treat an oversized store exactly like a corrupt one.
 *
 * Pure JVM (java.io only, no Android) so the cap decision is unit-tested
 * on the host JVM with TemporaryFolder fixtures.
 */
object BoundedFileRead {

    /** Default cap for small on-disk JSON stores (outbox / trigger log / invocations). */
    const val DEFAULT_MAX_BYTES: Long = 1L * 1024L * 1024L

    /**
     * Read [file] as UTF-8 text, rejecting anything larger than [maxBytes].
     *
     * @throws IllegalStateException if the file is missing, is not a regular
     *   file, or exceeds [maxBytes] (checked up front via length and again
     *   after the capped read, so a file growing during the read is caught).
     * @throws java.io.IOException on underlying read failures.
     */
    fun readTextBounded(file: File, maxBytes: Long = DEFAULT_MAX_BYTES): String {
        if (!file.exists()) {
            throw IllegalStateException("file missing: ${file.path}")
        }
        if (!file.isFile) {
            throw IllegalStateException("not a regular file: ${file.path}")
        }
        val limit = maxBytes.coerceAtLeast(0L)
        if (file.length() > limit) {
            throw IllegalStateException("file too large: ${file.path} (${file.length()} > $limit bytes)")
        }
        val out = ByteArrayOutputStream(minOf(limit.coerceAtLeast(1L), 8192L).toInt())
        var total = 0L
        FileInputStream(file).use { input ->
            val buf = ByteArray(8192)
            while (true) {
                val remaining = limit - total
                val toRead = minOf(buf.size.toLong(), remaining + 1L).toInt()
                val n = input.read(buf, 0, toRead)
                if (n < 0) {
                    break
                }
                if (n == 0) {
                    continue
                }
                total += n
                if (total > limit) {
                    throw IllegalStateException("file too large: ${file.path} (grew past $limit bytes during read)")
                }
                out.write(buf, 0, n)
            }
        }
        return out.toByteArray().toString(Charsets.UTF_8)
    }
}
