package com.sutliff.pocket.tools

import java.io.File

/**
 * Bounded recursive directory-size walks for `disk info` / `health`.
 *
 * Both tools used to sum file lengths by walking the whole workspace tree
 * with no bound, so a large `/workspace` (git clones, `node_modules`,
 * caches created by `exec`) made the tool thread traverse every entry
 * before returning a number -- the traversal twin of the unbounded
 * reads/other joins capped by [BoundedProcessOutput] / [FsListPolicy].
 * This pure-JVM policy caps the total visited entries (directories
 * included: every visited node is traversal work), sums file lengths
 * exactly when the walk completes within the cap, and otherwise stops
 * at the cap with a truncated flag so the formatted size is an explicit
 * lower bound rather than a silently partial exact-looking number.
 * A missing/null root reports zero bytes, matching the previous
 * `exists()`-gated health output and the walk over a nonexistent root.
 */
object DirectorySizePolicy {

    const val MAX_WALK_ENTRIES: Int = 10_000

    data class SizeResult(
        val bytes: Long,
        val entriesSeen: Int,
        val truncated: Boolean,
    )

    fun sizeOf(root: File?, maxEntries: Int = MAX_WALK_ENTRIES): SizeResult {
        if (root == null || !root.exists()) return SizeResult(0L, 0, false)
        val entryCap = maxEntries.coerceAtLeast(0)
        var bytes = 0L
        var seen = 0
        var truncated = false
        for (entry in root.walkTopDown()) {
            if (seen >= entryCap) {
                truncated = true
                break
            }
            seen++
            if (entry.isFile) {
                bytes += entry.length()
            }
        }
        return SizeResult(bytes, seen, truncated)
    }

    fun sizeText(root: File?, maxEntries: Int = MAX_WALK_ENTRIES): String =
        format(sizeOf(root, maxEntries))

    fun format(result: SizeResult): String =
        if (result.truncated) {
            ">=${result.bytes} (truncated after ${result.entriesSeen} entries)"
        } else {
            result.bytes.toString()
        }
}
