package com.sutliff.pocket.tools

import java.io.File

/**
 * Pure-JVM retention for orphaned `*.tmp.<nano>` temp files left behind by
 * [AtomicFileWrite].
 *
 * Why: `writeTextAtomic` cleans its temp file in a `finally` block, which
 * only runs while the process survives. A process death / SIGKILL mid-write
 * (exactly our proot first-launch OOM history) orphaned the temp forever,
 * and nothing ever pruned it -- session temps are up to `MAX_SESSION_BYTES`
 * (4 MiB) each, so repeated crash cycles silently eat storage in the store
 * directories. This is the retention twin of task 40 (finished-log prune)
 * and task 122 (`.corrupt.*` retention).
 *
 * Safety:
 * - Only files whose name has the AtomicFileWrite temp shape
 *   (`<anything>.tmp.<digits>`) are candidates; `*.corrupt.<ts>` quarantine
 *   siblings, plain `*.json` stores and everything else never match.
 * - Only temps older than [MAX_TEMP_AGE_MS] (1 hour) are deleted. Writes
 *   complete in milliseconds, so the margin safely covers in-flight temps
 *   of concurrent writers (two AgentSessionManager instances share the
 *   sessions dir; the store loads themselves run under @Synchronized, but
 *   other processes/instances do not).
 * - Confinement: only direct, regular children of the canonical directory
 *   are considered (canonical path re-checked before each delete), so odd
 *   names or symlink tricks cannot escape the store directory.
 * - [pruneStaleTemps] is best-effort and never throws.
 *
 * Accepted edge: a user-created file that coincidentally ends in
 * `.tmp.<digits>` and sits in a store directory for over an hour would be
 * pruned; that name shape is our temp signature, same tradeoff as the
 * `.corrupt.` retention in data/CorruptQuarantinePolicy.kt.
 *
 * Pure JVM (java.io only, no Android) so the retention decision is
 * unit-tested on the host JVM with TemporaryFolder fixtures.
 */
object StaleTempPolicy {

    /** Temps older than this (1 hour) are considered orphaned. */
    const val MAX_TEMP_AGE_MS: Long = 60L * 60L * 1000L

    /** AtomicFileWrite temp name shape: `<base>.tmp.<digits>`. */
    private val TEMP_NAME_PATTERN: Regex = Regex("^.+\\.tmp\\.\\d+$")

    /** True when [name] has the AtomicFileWrite temp shape (rejects `.corrupt.`, plain `.json`). */
    fun isStaleTempName(name: String): Boolean = TEMP_NAME_PATTERN.matches(name)

    /**
     * Pure staleness decision: [name] has the temp shape AND its age
     * (`nowMs - lastModified`) strictly exceeds [maxAgeMs].
     */
    fun isStaleTemp(
        name: String,
        lastModified: Long,
        nowMs: Long,
        maxAgeMs: Long = MAX_TEMP_AGE_MS
    ): Boolean {
        if (!isStaleTempName(name)) return false
        return nowMs - lastModified > maxAgeMs
    }

    /**
     * Pure plan: canonical-direct regular children of [dir] whose names have
     * the temp shape and are older than [maxAgeMs] at [nowMs]. Directories,
     * non-matching names and fresh temps are never listed. Missing/unreadable
     * dir yields an empty plan. Name-sorted for determinism.
     */
    fun planStaleTempDeletes(dir: File, nowMs: Long, maxAgeMs: Long = MAX_TEMP_AGE_MS): List<File> {
        if (!dir.isDirectory) return emptyList()
        val canonicalDir = try {
            dir.canonicalFile
        } catch (_: Exception) {
            return emptyList()
        }
        val children = dir.listFiles() ?: return emptyList()
        return children
            .filter { it.isFile && isCanonicalDirectChild(it, canonicalDir) && isStaleTemp(it.name, it.lastModified(), nowMs, maxAgeMs) }
            .sortedBy { it.name }
    }

    /**
     * Best-effort prune of orphaned AtomicFileWrite temps directly inside
     * [dir]. Never throws; returns the number of files deleted (0 on any
     * error). Callers on store load paths treat it as fire-and-forget GC.
     */
    fun pruneStaleTemps(dir: File?): Int {
        if (dir == null) return 0
        return try {
            val canonicalDir = try {
                dir.canonicalFile
            } catch (_: Exception) {
                return 0
            }
            var deleted = 0
            for (f in planStaleTempDeletes(dir, System.currentTimeMillis())) {
                // Re-check confinement right before deleting (dir contents can change).
                if (!f.isFile || !isCanonicalDirectChild(f, canonicalDir)) continue
                try {
                    if (f.delete()) deleted++
                } catch (_: Exception) {
                }
            }
            deleted
        } catch (_: Exception) {
            0
        }
    }

    private fun isCanonicalDirectChild(f: File, canonicalDir: File): Boolean {
        val c = try {
            f.canonicalFile
        } catch (_: Exception) {
            return false
        }
        return c.isAtOrUnder(canonicalDir) && c.parentFile?.path == canonicalDir.path
    }
}
