package com.sutliff.pocket.runtime

import com.sutliff.pocket.tools.isAtOrUnder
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
 *
 * Retention policy: finished processes' log files (active + ".1"
 * backup) are pruned best-effort on supervisor start/stop/reaper-exit,
 * keeping logs of currently-running processes plus the newest
 * [MAX_FINISHED_LOGS] finished log groups (by group mtime, newest file
 * in the group). Pruning is confined to direct children of the logs
 * directory (canonical containment) and non-log / nested files are
 * never touched, so restarted services cannot accumulate dead logs
 * without limit.
 *
 * Count policy: at most [MAX_MANAGED_PROCESSES] processes may be
 * managed at once. The supervisor checks [shouldRejectNewStart]
 * after same-name replacement and before launching, so an agent
 * looping distinct-name starts cannot spawn unbounded proot
 * processes, pump/reaper threads, or running log files (the
 * finished-log prune always keeps running groups).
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

    /**
     * Max finished-process log groups kept on disk. A group is one
     * process id's active log plus its ".1" backup (at most ~2 x
     * [MAX_LOG_BYTES]); running processes are always kept regardless.
     */
    const val MAX_FINISHED_LOGS: Int = 20

    /**
     * Max simultaneously managed processes. Generous for real use
     * (a handful of servers/daemons) while bounding process/thread/
     * log accumulation from a runaway serve-start loop.
     */
    const val MAX_MANAGED_PROCESSES: Int = 16

    /**
     * True when a new start must be rejected because [currentCount]
     * already reached [max] (negative [max] treated as 0, so a
     * non-positive cap rejects every start). Checked by the
     * supervisor after same-name replacement frees its slot.
     */
    fun shouldRejectNewStart(currentCount: Int, max: Int = MAX_MANAGED_PROCESSES): Boolean {
        val limit = if (max < 0) 0 else max
        return currentCount >= limit
    }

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

    /**
     * The process-id group for a log file name: `foo_123.log` and
     * `foo_123.log.1` both map to `foo_123`. Returns null for any other
     * name (including `.log`-only / empty-base names and other backups
     * such as `.log.2`), so non-log files are never pruned.
     */
    fun logBaseId(fileName: String): String? {
        val base = when {
            fileName.endsWith(".log.1") -> fileName.dropLast(".log.1".length)
            fileName.endsWith(".log") -> fileName.dropLast(".log".length)
            else -> return null
        }
        return base.ifEmpty { null }
    }

    /**
     * Pure retention decision: given candidate log files and the ids of
     * currently-running processes, return the files to delete. Groups
     * (active log + ".1" backup, see [logBaseId]) belonging to running
     * ids are always kept; finished groups are kept newest-first by
     * group recency (newest [File.lastModified] in the group) up to
     * [maxFinished] (negative treated as 0), and every file of older
     * finished groups is planned for deletion. Output is name-sorted
     * for determinism.
     */
    fun planLogPrune(
        files: Collection<File>,
        runningIds: Set<String>,
        maxFinished: Int = MAX_FINISHED_LOGS
    ): List<File> {
        val keepFinished = if (maxFinished < 0) 0 else maxFinished
        val byId = files.mapNotNull { f -> logBaseId(f.name)?.let { it to f } }
            .groupBy({ it.first }, { it.second })
        val finished = byId.entries
            .filter { it.key !in runningIds }
            .sortedByDescending { entry -> entry.value.maxOfOrNull { it.lastModified() } ?: 0L }
        return finished.drop(keepFinished)
            .flatMap { it.value }
            .sortedBy { it.name }
    }

    /**
     * Best-effort prune of finished-process logs directly inside
     * [logsDir]: plans via [planLogPrune], then deletes only regular
     * files whose canonical path is a direct child of the canonical
     * logs dir (re-checked immediately before each delete), so symlinks
     * or odd names cannot escape the logs directory. Returns the number
     * of files deleted; a missing/non-directory logs dir deletes 0.
     * Per-file delete failures are skipped.
     */
    fun pruneFinishedLogs(
        logsDir: File,
        runningIds: Set<String>,
        maxFinished: Int = MAX_FINISHED_LOGS
    ): Int {
        if (!logsDir.isDirectory) return 0
        val canonicalDir = logsDir.canonicalFile
        fun confined(f: File): Boolean {
            val c = f.canonicalFile
            return c.isAtOrUnder(canonicalDir) && c.parentFile?.path == canonicalDir.path
        }
        val candidates = logsDir.listFiles()
            ?.filter { it.isFile && logBaseId(it.name) != null && confined(it) }
            ?: return 0
        var deleted = 0
        for (f in planLogPrune(candidates, runningIds, maxFinished)) {
            if (!confined(f)) continue
            try {
                if (f.delete()) deleted++
            } catch (_: Exception) {
            }
        }
        return deleted
    }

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
