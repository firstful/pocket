package com.sutliff.pocket.data

import com.sutliff.pocket.tools.isAtOrUnder
import java.io.File

/**
 * Pure-JVM retention for `*.corrupt.<ts>` quarantine siblings created by
 * the JSON stores (OutboxStore, TriggerLog, InvocationStore,
 * AgentSessionManager) when a corrupt/oversized file is moved aside.
 *
 * Why: quarantine preserves evidence (the bad file is not silently
 * overwritten), but without a cap repeated corruptions accumulate
 * `.corrupt.*` files forever. This helper keeps the newest [MAX_CORRUPT_KEEP]
 * corrupt siblings per base name and prunes the rest, best-effort.
 *
 * Confinement: only direct children of the base file's canonical parent
 * directory whose name is exactly `baseName + ".corrupt." + <suffix>` are
 * considered; deletion is re-checked against the canonical parent before
 * each remove, so symlinks/odd paths cannot escape the store directory.
 *
 * No Android deps so the selection logic is unit-tested on a plain JVM.
 */
object CorruptQuarantinePolicy {

    /** Max corrupt quarantine siblings kept per base file name. */
    const val MAX_CORRUPT_KEEP: Int = 5

    /** The name prefix for corrupt siblings of [baseName]. */
    fun corruptPrefix(baseName: String): String = "$baseName.corrupt."

    /** True when [fileName] is a corrupt-quarantine sibling of [baseName]. */
    fun isCorruptQuarantine(fileName: String, baseName: String): Boolean {
        val prefix = corruptPrefix(baseName)
        if (!fileName.startsWith(prefix) || fileName.length <= prefix.length) return false
        val suffix = fileName.substring(prefix.length)
        return suffix.all { it.isDigit() }
    }

    /**
     * Pure retention decision: among [files], keep the newest [maxKeep]
     * corrupt siblings of [baseName] (by lastModified desc, then name desc)
     * and return the rest for deletion. Output is name-sorted for determinism.
     * Non-matching files are ignored. Negative [maxKeep] is treated as 0.
     */
    fun planPrune(files: Collection<File>, baseName: String, maxKeep: Int = MAX_CORRUPT_KEEP): List<File> {
        val keep = if (maxKeep < 0) 0 else maxKeep
        val matches = files.filter { isCorruptQuarantine(it.name, baseName) }
        val sorted = matches.sortedWith(
            compareByDescending<File> { it.lastModified() }.thenByDescending { it.name }
        )
        return sorted.drop(keep).sortedBy { it.name }
    }

    /**
     * Best-effort prune of corrupt-quarantine siblings of [target] in the
     * same directory. Confined to direct, regular children of the canonical
     * parent dir; per-file failures are skipped. Returns the number of files
     * deleted. Never throws.
     */
    fun pruneCorruptSiblings(target: File, maxKeep: Int = MAX_CORRUPT_KEEP): Int {
        return try {
            val parent = target.parentFile ?: return 0
            if (!parent.isDirectory) return 0
            val canonicalDir = parent.canonicalFile
            fun confined(f: File): Boolean {
                val c = f.canonicalFile
                return c.isAtOrUnder(canonicalDir) && c.parentFile?.path == canonicalDir.path
            }
            val candidates = parent.listFiles()
                ?.filter { it.isFile && isCorruptQuarantine(it.name, target.name) && confined(it) }
                ?: return 0
            var deleted = 0
            for (f in planPrune(candidates, target.name, maxKeep)) {
                if (!confined(f)) continue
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
}
