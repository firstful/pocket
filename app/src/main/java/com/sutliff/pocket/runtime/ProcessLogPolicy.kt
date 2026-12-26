package com.sutliff.pocket.runtime

import java.io.File
import java.io.RandomAccessFile
import kotlin.math.min

/**
 * Pure-JVM cap/rotation/tail decisions for [ProcessSupervisor] managed
 * process logs.
 *
 * Why: the log pump used to append forever (filling app storage on a
 * chatty service) and logTail used to read the whole file into memory
 * (OOM risk). This helper owns the size-cap constants and the bounded
 * tail-read/cap decisions so they can be unit-tested on a plain JVM
 * without Android.
 *
 * Rotation policy: when a pump write would push the log past
 * [MAX_LOG_BYTES], the current log is rotated to a single ".1" backup
 * (replacing any previous backup) and a fresh log is started. This
 * bounds total on-disk use to roughly 2 * MAX_LOG_BYTES per managed
 * process.
 */
object ProcessLogPolicy {

    /** Max size of one log file before rotation (256 KiB). */
    const val MAX_LOG_BYTES: Long = 256L * 1024L

    /**
     * Max bytes of a single log line accepted from a managed process
     * pump. A newline-free flood beyond this is truncated (prefix kept
     * + [LINE_TRUNCATED_MARKER]) instead of buffering the whole line in
     * memory — the same OOM class as the SSE readline case (task 26).
     * The oversized line is still consumed to its newline so the pump
     * stays in sync with the stream.
     */
    const val MAX_LOG_LINE_BYTES: Int = 256 * 1024

    /** Default max chars returned by a log tail read. */
    const val DEFAULT_TAIL_CHARS: Int = 8000

    const val TRUNCATED_MARKER: String = "\n...[log truncated]"

    /** Marker appended when a single pumped log line exceeded [MAX_LOG_LINE_BYTES]. */
    const val LINE_TRUNCATED_MARKER: String = " ...[line truncated]"

    /** True when [bytesWritten] has reached or exceeded the cap. */
    fun shouldRotate(bytesWritten: Long, maxBytes: Long = MAX_LOG_BYTES): Boolean =
        maxBytes >= 0 && bytesWritten >= maxBytes

    /**
     * Pure tail cap: keep only the last [maxChars] chars of [text].
     * When the text was cut (or [wasTruncated] is true because the
     * caller skipped earlier bytes), prefix [TRUNCATED_MARKER].
     */
    fun capTail(text: String, maxChars: Int = DEFAULT_TAIL_CHARS, wasTruncated: Boolean = false): String {
        val limit = if (maxChars < 0) 0 else maxChars
        val needsCut = text.length > limit
        val body = if (needsCut) text.takeLast(limit) else text
        return if (needsCut || wasTruncated) TRUNCATED_MARKER + body else body
    }

    /**
     * Bounded tail read: reads at most the trailing [maxChars] bytes
     * from [file] using a RandomAccessFile seek (never the whole file).
     * Returns "" for a missing/empty file. Prefixes [TRUNCATED_MARKER]
     * when the file was larger than the read window.
     */
    fun readTail(file: File, maxChars: Int = DEFAULT_TAIL_CHARS): String {
        if (!file.exists() || !file.isFile) return ""
        val limit = if (maxChars < 0) 0 else maxChars
        val len = file.length()
        if (len <= 0L) return ""
        val toRead = minOf(len, limit.toLong()).toInt()
        val buf = ByteArray(toRead)
        RandomAccessFile(file, "r").use { raf ->
            raf.seek(len - toRead)
            var off = 0
            while (off < toRead) {
                val n = raf.read(buf, off, toRead - off)
                if (n <= 0) break
                off += n
            }
        }
        val text = String(buf, 0, toRead, Charsets.UTF_8)
        return capTail(text, limit, wasTruncated = len > toRead.toLong())
    }

    /** The single-backup name for [logFile] (e.g. foo.log -> foo.log.1). */
    fun rotatedName(logFile: File): File = File(logFile.parentFile, logFile.name + ".1")

    /** Any char NOT allowed in a managed-process name/id (allowed set: [a-zA-Z0-9._-]). */
    private val UNSAFE_NAME_CHAR = Regex("[^a-zA-Z0-9._-]")

    /** Fallback when a sanitized process name is empty or dot-only. */
    const val DEFAULT_PROCESS_NAME: String = "proc"

    /**
     * Sanitizes a caller-supplied process name for use in log filenames / ids.
     * Replaces chars outside [a-zA-Z0-9._-] with '_'; falls back to
     * [DEFAULT_PROCESS_NAME] when the result is empty or dot-only (e.g. ".", "..").
     */
    fun sanitizeName(name: String): String {
        val cleaned = UNSAFE_NAME_CHAR.replace(name, "_").trim('_')
        return if (cleaned.isEmpty() || cleaned.all { it == '.' }) DEFAULT_PROCESS_NAME else cleaned
    }

    /** Minimal identity for resolving a managed process by id/name/pid. Pure data, no Android deps. */
    data class ProcessHandle(val id: String, val name: String, val pid: Long, val startedAt: Long = 0L)

    /**
     * Resolve a managed process by query. Order: exact id, then exact name
     * (most recently started when multiple share a name), then pid string,
     * then unique id-prefix. Returns null when empty/not found/ambiguous prefix.
     */
    fun resolveProcess(entries: Collection<ProcessHandle>, query: String): ProcessHandle? {
        if (query.isEmpty()) return null
        entries.firstOrNull { it.id == query }?.let { return it }
        entries.filter { it.name == query }.maxByOrNull { it.startedAt }?.let { return it }
        entries.firstOrNull { it.pid.toString() == query }?.let { return it }
        val prefixMatches = entries.filter { it.id.startsWith(query) }
        return if (prefixMatches.size == 1) prefixMatches[0] else null
    }
}
